"""Round 2 organiser data intake and cutover integration rehearsal tests.

All fixtures constructed in this suite are synthetic (`SYNTHETIC_DEV_ONLY`) and
verify integration contracts, fail-closed validation, schema/taxonomy adaptation,
exposure provenance, leakage-free splits, dual annotation gating, official
evaluator immutability, and Day-1 cutover orchestration without making claims
about unreleased RT-05 organiser labels or real-world model accuracy.
"""

from __future__ import annotations

import copy
import csv
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from feedback_engine.anomaly import resolve_exposure_weights_with_provenance
from feedback_engine.annotation import (
    export_records_for_annotation,
    load_and_adjudicate_annotations,
    load_annotation_batch_with_report,
    prepare_evaluation_ready_annotations,
)
from feedback_engine.config import EngineConfig, load_configs
from feedback_engine.contracts import (
    PredictionOutput,
    RawRecord,
    SeverityLevel,
    SourceChannel,
    StoreMasterRecord,
)
from feedback_engine.evaluation import (
    audit_split_integrity,
    build_leakage_free_splits,
    compute_files_sha256,
    export_predictions_for_official_evaluator,
    inspect_official_evaluator_status,
    run_level1_pipeline,
    run_official_evaluator,
)
from feedback_engine.dedup import deduplicate_exact
from feedback_engine.ingestion.loader import read_tabular_file, validate_raw_records
from feedback_engine.ingestion.readiness import validate_round2_dataset
from feedback_engine.models import Level1ClassifierBundle
from feedback_engine.normalisation import normalize_batch
from feedback_engine.routing.dispatcher import validate_routing_configuration

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

import round2_preflight  # noqa: E402


def _make_taxonomy_cfg(categories: list[str], *, schema_status: str = "ORGANISER_SCHEMA_REHEARSAL") -> dict:
    return {
        "schema_status": schema_status,
        "taxonomy_version": f"rehearsal-{len(categories)}c",
        "severity_levels": ["LOW", "MEDIUM", "HIGH"],
        "severity_encoding": {"LOW": 1, "MEDIUM": 2, "HIGH": 3},
        "actionable_labels": {"0": "Not_Actionable", "1": "Actionable"},
        "issue_types": [
            {
                "id": cat,
                "description": f"Neutral rehearsal slot {cat}",
                "default_severity_prior": "MEDIUM",
            }
            for cat in categories
        ],
    }


def _make_routing_cfg(categories: list[str]) -> dict:
    owners = ["Store Ops", "Supply Chain", "Merchandising", "Digital", "HR"]
    return {
        "owning_functions": owners,
        "issue_to_owner": {
            cat: owners[idx % len(owners)] for idx, cat in enumerate(categories)
        },
        "policy_domain_routing": {
            "physical_safety": "Store Ops",
            "allergens": "Store Ops",
            "hygiene": "Store Ops",
            "staff_misconduct": "HR",
        },
        "sla_by_disposition": {
            "policy_critical": "Immediate human safety triage required",
            "statistical_escalation": "Weekly action owner review",
            "watchlist": "Monitor next cycle",
        },
    }


def _clone_cfg_with_taxonomy(
    base_cfg: EngineConfig,
    *,
    root_dir: Path,
    categories: list[str],
    exposure_override: dict | None = None,
    eval_override: dict | None = None,
    fixed_horizon_days: int | None = None,
) -> EngineConfig:
    tax = _make_taxonomy_cfg(categories)
    routing = _make_routing_cfg(categories)
    stats = copy.deepcopy(base_cfg.stats)
    if fixed_horizon_days is not None:
        stats["multiple_testing"]["fixed_horizon_days"] = fixed_horizon_days
    # Keep rehearsal runs fast by using a small Monte Carlo null count in tests
    stats["multiple_testing"]["monte_carlo_null_simulations"] = 40
    exposure = copy.deepcopy(base_cfg.exposure)
    if exposure_override:
        exposure.update(exposure_override)
    eval_cfg = copy.deepcopy(base_cfg.eval)
    if eval_override:
        eval_cfg.update(eval_override)
    return EngineConfig(
        root_dir=root_dir,
        taxonomy=tax,
        department_routing=routing,
        safety_lexicons=copy.deepcopy(base_cfg.safety_lexicons),
        exposure=exposure,
        model=copy.deepcopy(base_cfg.model),
        stats=stats,
        eval=eval_cfg,
    )


def _write_config_dir(cfg: EngineConfig, target_dir: Path) -> None:
    target_dir.mkdir(parents=True, exist_ok=True)
    mapping = {
        "taxonomy.yaml": cfg.taxonomy,
        "department_routing.yaml": cfg.department_routing,
        "safety_lexicons.yaml": cfg.safety_lexicons,
        "exposure.yaml": cfg.exposure,
        "model.yaml": cfg.model,
        "stats.yaml": cfg.stats,
        "eval.yaml": cfg.eval,
    }
    for fname, payload in mapping.items():
        (target_dir / fname).write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")


def _build_synthetic_stores(
    n_stores: int,
    *,
    exposure_mode: str = "store_size",
) -> list[StoreMasterRecord]:
    regions = ["North", "South", "East", "West"]
    stores: list[StoreMasterRecord] = []
    for idx in range(n_stores):
        kwargs: dict = {
            "store_id": f"STR_{idx + 1:03d}",
            "region": regions[idx % len(regions)],
        }
        scale = float(1000 + (idx % 5) * 400)
        if exposure_mode == "store_size":
            kwargs["store_size"] = scale
        elif exposure_mode == "transaction_count":
            kwargs["transaction_count"] = scale * 10.0
        elif exposure_mode == "footfall_count":
            kwargs["footfall_count"] = scale * 4.0
        elif exposure_mode == "exposure_weight":
            kwargs["store_size"] = scale
            kwargs["exposure_weight"] = 0.75 + 0.25 * (idx % 4)
        stores.append(StoreMasterRecord(**kwargs))
    return stores


def _build_synthetic_records(
    stores: list[StoreMasterRecord],
    categories: list[str],
    *,
    total_days: int = 35,
    active_categories: list[str] | None = None,
    records_per_store: int = 6,
) -> list[RawRecord]:
    base_time = datetime(2026, 1, 1, 9, 0, tzinfo=timezone.utc)
    active = active_categories or categories
    channels = list(SourceChannel)
    records: list[RawRecord] = []
    seq = 1
    for s_idx, store in enumerate(stores):
        for r_idx in range(records_per_store):
            day_offset = (r_idx * (total_days - 1)) // max(1, records_per_store - 1)
            cat = active[(s_idx + r_idx) % len(active)]
            ch = channels[(s_idx + r_idx) % len(channels)]
            rating = float(1 + ((s_idx + r_idx) % 5)) if ch in (SourceChannel.ONLINE_REVIEW, SourceChannel.APP_RATING) else None
            records.append(
                RawRecord(
                    record_id=f"SYN_{seq:05d}",
                    source_record_id=f"EXT_{seq:05d}",
                    source_channel=ch,
                    store_id=store.store_id,
                    timestamp=base_time + timedelta(days=day_offset, hours=r_idx),
                    raw_text=f"Synthetic feedback item {seq} regarding {cat} at {store.store_id}.",
                    rating=rating,
                    provenance_tag="SYNTHETIC_DEV_ONLY",
                )
            )
            seq += 1
    return records


def _train_dummy_bundle(
    records: list[RawRecord],
    categories: list[str],
    cfg: EngineConfig,
) -> Level1ClassifierBundle:
    ordered_pairs = sorted(
        zip(records, normalize_batch(records)),
        key=lambda pair: (pair[0].timestamp, pair[0].record_id),
    )
    ord_records = [p[0] for p in ordered_pairs]
    ord_norms = [p[1] for p in ordered_pairs]
    bundle = Level1ClassifierBundle(cfg.model["level1_baseline"])
    # Cycle all configured categories in chronological order so every class appears in base_train
    issue_labels = [categories[idx % len(categories)] for idx in range(len(ord_records))]
    severities = [["LOW", "MEDIUM", "HIGH"][idx % 3] for idx in range(len(ord_records))]
    actionable = [idx % 2 for idx in range(len(ord_records))]
    bundle.fit(ord_norms, ord_records, issue_labels, severities, actionable)
    return bundle


def test_intake_template_tracks_all_required_artefacts_and_statuses() -> None:
    manifest_path = REPO_ROOT / "data" / "round2" / "ROUND2_INTAKE_TEMPLATE.yaml"
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))

    assert manifest["manifest_version"] == "round2-intake-template-v1"
    assert manifest["allowed_statuses"] == [
        "Missing",
        "Received",
        "Validated",
        "Integrated",
        "Evaluated",
    ]

    expected_artefacts = {
        "feedback_dataset",
        "store_master",
        "issue_taxonomy",
        "department_ownership_mapping",
        "exposure_footfall_or_transactions",
        "human_reviewed_annotations",
        "official_evaluation_script",
        "data_dictionary",
    }
    assert set(manifest["artifacts"].keys()) == expected_artefacts
    for entry in manifest["artifacts"].values():
        assert entry["status"] == "Missing"

    release_meta = manifest["release_metadata"]
    for key in (
        "dataset_release_version",
        "licensing_and_usage_instructions",
        "received_date_utc",
        "source_checksum_sha256",
    ):
        assert key in release_meta


def test_store_master_schema_accepts_alternative_exposure_and_rejects_empty() -> None:
    tx_store = StoreMasterRecord(
        store_id="ST_001",
        region="South",
        transaction_count=12500.0,
    )
    assert tx_store.store_size is None
    assert tx_store.transaction_count == 12500.0

    footfall_store = StoreMasterRecord(
        store_id="ST_002",
        region="North",
        store_size="",
        footfall_count="8400",
    )
    assert footfall_store.store_size is None
    assert footfall_store.footfall_count == 8400.0

    with pytest.raises(ValidationError):
        StoreMasterRecord(store_id="ST_003", region="West")

    with pytest.raises(ValidationError):
        StoreMasterRecord(store_id="ST_004", region="East", transaction_count=0.0)


@pytest.mark.parametrize(
    "field_name,attr,is_proxy,values",
    [
        ("store_size", "store_size", True, [1000.0, 2000.0, 3000.0]),
        ("transaction_count", "transaction_count", False, [5000.0, 10000.0, 15000.0]),
        ("footfall_count", "footfall_count", False, [1200.0, 2400.0, 3600.0]),
        ("exposure_weight", "exposure_weight", False, [0.5, 1.0, 1.5]),
    ],
)
def test_exposure_weights_with_provenance_tracks_configured_measure(
    field_name: str,
    attr: str,
    is_proxy: bool,
    values: list[float],
) -> None:
    stores = [
        StoreMasterRecord(
            store_id=f"S{idx + 1:03d}",
            region="South",
            **{attr: val},
        )
        for idx, val in enumerate(values)
    ]
    weights, provenance = resolve_exposure_weights_with_provenance(
        stores,
        {"exposure_field": field_name, "is_proxy": is_proxy},
    )

    assert len(weights) == 3
    assert sum(weights.values()) == pytest.approx(3.0, rel=1e-6)
    assert provenance["exposure_variable_used"] == field_name
    assert provenance["configured_exposure_field"] == field_name
    assert provenance["is_proxy"] is is_proxy
    assert provenance["store_count"] == 3


def test_exposure_weights_reject_partial_weights_and_missing_configured_field() -> None:
    partial_stores = [
        StoreMasterRecord(store_id="S001", region="South", store_size=1000.0, exposure_weight=1.2),
        StoreMasterRecord(store_id="S002", region="South", store_size=2000.0),
    ]
    with pytest.raises(ValueError):
        resolve_exposure_weights_with_provenance(
            partial_stores,
            {"exposure_field": "exposure_weight", "is_proxy": False},
        )

    mixed_stores = [
        StoreMasterRecord(store_id="S001", region="South", transaction_count=1000.0),
        StoreMasterRecord(store_id="S002", region="South", store_size=2000.0),
    ]
    with pytest.raises(ValueError):
        resolve_exposure_weights_with_provenance(
            mixed_stores,
            {"exposure_field": "transaction_count", "is_proxy": False},
        )


def test_routing_validation_catches_missing_and_invalid_taxonomy_owners() -> None:
    cats_15 = [f"Org_Slot_{idx:02d}" for idx in range(1, 16)]
    taxonomy_15 = _make_taxonomy_cfg(cats_15)
    routing_15 = _make_routing_cfg(cats_15)
    assert validate_routing_configuration(routing_15, taxonomy_cfg=taxonomy_15) == []

    cats_32 = [f"Org_Slot_{idx:02d}" for idx in range(1, 33)]
    taxonomy_32 = _make_taxonomy_cfg(cats_32)
    incomplete_routing = _make_routing_cfg(cats_32[:-1])
    errors = validate_routing_configuration(incomplete_routing, taxonomy_cfg=taxonomy_32)
    assert any("Org_Slot_32" in err for err in errors)

    bad_owner_routing = _make_routing_cfg(cats_15)
    bad_owner_routing["issue_to_owner"]["Org_Slot_01"] = "Unregistered_Dept"
    owner_errors = validate_routing_configuration(bad_owner_routing, taxonomy_cfg=taxonomy_15)
    assert any("Org_Slot_01" in err for err in owner_errors)


@pytest.mark.parametrize(
    "n_categories,n_stores,exposure_mode,horizon_days",
    [
        (15, 5, "store_size", 14),
        (15, 12, "transaction_count", 7),
        (32, 25, "footfall_count", 28),
    ],
)
def test_taxonomy_store_and_horizon_adaptation_retains_full_hypothesis_family(
    tmp_path: Path,
    n_categories: int,
    n_stores: int,
    exposure_mode: str,
    horizon_days: int,
) -> None:
    base_cfg = load_configs(REPO_ROOT / "configs")
    categories = [f"Org_Slot_{idx:02d}" for idx in range(1, n_categories + 1)]
    cfg = _clone_cfg_with_taxonomy(
        base_cfg,
        root_dir=tmp_path,
        categories=categories,
        exposure_override={
            "exposure_field": exposure_mode,
            "is_proxy": (exposure_mode == "store_size"),
        },
        fixed_horizon_days=horizon_days,
    )

    stores = _build_synthetic_stores(n_stores, exposure_mode=exposure_mode)
    # Intentionally populate only half the categories in feedback records so
    # zero-count hypotheses must still remain in the closed S x K family.
    active_cats = categories[: max(4, n_categories // 2)]
    total_days = max(35, horizon_days + 21)
    records = _build_synthetic_records(
        stores,
        categories,
        total_days=total_days,
        active_categories=active_cats,
        records_per_store=5,
    )
    bundle = _train_dummy_bundle(records, categories, cfg)

    out = run_level1_pipeline(
        raw_records=records,
        stores=stores,
        cfg=cfg,
        model_bundle=bundle,
        output_dir=tmp_path / f"out_{n_categories}_{n_stores}",
    )

    assert out["n_raw_records"] == len(records)
    assert out["n_anomaly_hypotheses"] == n_stores * n_categories
    assert out["exposure_provenance"]["exposure_variable_used"] == exposure_mode
    assert out["exposure_provenance"]["store_count"] == n_stores


def test_loader_infers_late_types_preserves_raw_text_and_validates_schema_variants(
    tmp_path: Path,
) -> None:
    base_cfg = load_configs(REPO_ROOT / "configs")
    csv_path = tmp_path / "organiser_feedback.csv"
    store_path = tmp_path / "organiser_stores.csv"

    # Put 150+ leading rows with empty rating/extra col before non-empty decimal float + unicode text
    # to confirm Polars infer_schema_length=None prevents mid-file schema parsing errors.
    fieldnames = [
        "ext_id",
        "channel_name",
        "outlet_code",
        "created_ts",
        "comment_body",
        "stars",
        "extra_organiser_col",
        "provenance_tag",
    ]
    rows: list[dict[str, str]] = []
    for idx in range(160):
        rows.append(
            {
                "ext_id": f"EXT_{idx + 1:04d}",
                "channel_name": "google_maps_review" if idx % 2 == 0 else "ivr_transcript",
                "outlet_code": "ST_01" if idx % 2 == 0 else "ST_02",
                "created_ts": "2026-02-01T10:00:00Z" if idx % 3 == 0 else (
                    "2026-02-02 14:30:00+05:30" if idx % 3 == 1 else "2026/02/03 08:15:00"
                ),
                "comment_body": f"  Row {idx} raw whitespace & unicode: तार खुला है / மின்சாரம்  ",
                "stars": "",
                "extra_organiser_col": "",
                "provenance_tag": "SYNTHETIC_DEV_ONLY",
            }
        )
    # Row 160 switches stars from empty string to fractional float and fills extra column
    rows[-1]["stars"] = "4.5"
    rows[-1]["extra_organiser_col"] = "POS_BATCH_99"

    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    store_path.write_text(
        (
            "outlet_code,zone,tx_vol\n"
            "ST_01,South,12000\n"
            "ST_02,North,9500\n"
        ),
        encoding="utf-8",
    )

    loaded_rows = read_tabular_file(csv_path)
    assert len(loaded_rows) == 160
    assert loaded_rows[-1]["stars"] == 4.5
    assert loaded_rows[0]["comment_body"] == "  Row 0 raw whitespace & unicode: तार खुला है / மின்சாரம்  "

    col_map = {
        "feedback": {
            "ext_id": "source_record_id",
            "channel_name": "source_channel",
            "outlet_code": "store_id",
            "created_ts": "timestamp",
            "comment_body": "raw_text",
            "stars": "rating",
        },
        "store_master": {
            "outlet_code": "store_id",
            "zone": "region",
            "tx_vol": "transaction_count",
        },
    }
    channel_map = {
        "google_maps_review": "online_review",
        "ivr_transcript": "call_transcript",
    }
    cfg_tx = _clone_cfg_with_taxonomy(
        base_cfg,
        root_dir=tmp_path,
        categories=[item["id"] for item in base_cfg.taxonomy["issue_types"]],
        exposure_override={"exposure_field": "transaction_count", "is_proxy": False},
    )

    res = validate_round2_dataset(
        feedback_path=csv_path,
        store_master_path=store_path,
        cfg=cfg_tx,
        allow_synthetic=True,
        column_mapping=col_map,
        channel_mapping=channel_map,
    )
    assert res.report["readiness_status"] == "READY_FOR_PIPELINE"
    assert len(res.valid_records) == 160
    assert res.valid_records[0].raw_text == "  Row 0 raw whitespace & unicode: तार खुला है / மின்சாரம்  "
    assert res.valid_records[-1].rating == pytest.approx(4.5)
    assert res.report["data_quality"]["exposure_provenance"]["exposure_variable_used"] == "transaction_count"
    finding_codes = {f["code"] for f in res.report["findings_sample"]}
    assert "UNMAPPED_EXTRA_COLUMNS" in finding_codes

    # Verify validate_raw_records honors custom_channel_aliases independently
    recs = validate_raw_records(
        [
            {
                "record_id": "R1",
                "source_channel": "custom_wa",
                "store_id": "ST_01",
                "timestamp": "2026-02-01T10:00:00Z",
                "raw_text": "Custom channel sample",
            }
        ],
        custom_channel_aliases={"custom_wa": "staff_whatsapp"},
    )
    assert recs[0].source_channel == SourceChannel.STAFF_WHATSAPP


def test_leakage_free_splits_exclude_cross_store_bridges_and_isolate_dedup_groups() -> None:
    stores = _build_synthetic_stores(10, exposure_mode="store_size")
    categories = [f"Org_Slot_{idx:02d}" for idx in range(1, 16)]
    records = _build_synthetic_records(stores, categories, total_days=28, records_per_store=4)

    # Inject linked cross-store bridge copies across all stores AND a same-store
    # duplicate spanning different timestamps so both dedup group isolation and
    # cross-store bridge exclusion are exercised cleanly.
    shared_text = "Identical syndicated message across stores for bridge exclusion check."
    for idx, store in enumerate(stores):
        records.append(
            RawRecord(
                record_id=f"BRIDGE_{idx:03d}",
                source_channel=SourceChannel.ONLINE_REVIEW,
                store_id=store.store_id,
                timestamp=datetime(2026, 1, 15, 12, idx, tzinfo=timezone.utc),
                raw_text=shared_text,
                copy_provenance_id=None if idx == 0 else "BRIDGE_000",
                rating=2.0,
                provenance_tag="SYNTHETIC_DEV_ONLY",
            )
        )
    same_store_dup_text = "Repeated exact review inside STR_001 within window."
    for j in range(2):
        records.append(
            RawRecord(
                record_id=f"LOCAL_DUP_{j}",
                source_channel=SourceChannel.ONLINE_REVIEW,
                store_id=stores[0].store_id,
                timestamp=datetime(2026, 1, 20, 10 + j, 0, tzinfo=timezone.utc),
                raw_text=same_store_dup_text,
                rating=3.0,
                provenance_tag="SYNTHETIC_DEV_ONLY",
            )
        )

    norms = normalize_batch(records)
    dedups = deduplicate_exact(records, norms)
    splits = build_leakage_free_splits(
        records,
        dedups,
        stores,
        chrono_train_frac=0.70,
        chrono_val_frac=0.15,
        leave_store_out_frac=0.20,
        seed=42,
    )
    audit = audit_split_integrity(splits, records, dedups, calibration_fraction=0.20)

    assert len(splits.excluded_cross_store_bridge_ids) > 0
    assert audit["group_overlap"]["zero_group_leakage"] is True
    assert audit["store_overlap"]["zero_store_leakage"] is True
    assert audit["calibration_separation"]["disjoint_from_base_train"] is True
    assert audit["calibration_separation"]["disjoint_from_val_and_test"] is True


def test_annotation_rehearsal_gates_disagreements_and_rejects_sentiment_or_unknown_labels(
    tmp_path: Path,
) -> None:
    stores = _build_synthetic_stores(4)
    cats = ["Org_Slot_01", "Org_Slot_02", "Org_Slot_03"]
    records = _build_synthetic_records(stores, cats, total_days=10, records_per_store=2)
    norms = normalize_batch(records)
    dedups = deduplicate_exact(records, norms)

    template_path = tmp_path / "ann_export.csv"
    export_records_for_annotation(records, template_path, dedup_results=dedups, eligible_only=True)

    with template_path.open("r", encoding="utf-8", newline="") as fh:
        exported_rows = list(csv.DictReader(fh))
    assert len(exported_rows) > 0

    # Populate dual annotations with one unresolved disagreement and check gating
    for idx, row in enumerate(exported_rows):
        row["annotator_1_id"] = "ANN_A"
        row["annotator_2_id"] = "ANN_B"
        row["annotator_1_issue"] = cats[idx % len(cats)]
        row["annotator_2_issue"] = cats[(idx + 1) % len(cats)] if idx == 0 else cats[idx % len(cats)]
        row["annotator_1_severity"] = "MEDIUM"
        row["annotator_2_severity"] = "MEDIUM"
        row["annotator_1_actionable"] = "1"
        row["annotator_2_actionable"] = "1"
        row["adjudicator_id"] = ""
        row["adjudicator_issue"] = ""
        row["adjudicator_severity"] = ""
        row["adjudicator_actionable"] = ""

    unresolved_path = tmp_path / "ann_unresolved.csv"
    with unresolved_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(exported_rows[0].keys()))
        writer.writeheader()
        writer.writerows(exported_rows)

    _, iaa, report = load_annotation_batch_with_report(
        unresolved_path,
        valid_issues=set(cats),
        valid_severities={"LOW", "MEDIUM", "HIGH"},
    )
    assert report["unresolved_disagreement_count"] == 1
    assert iaa["total_rows"] == float(len(exported_rows))
    assert report["total_rows"] == len(exported_rows)

    # Disagreements block eval-ready export when require_zero_unresolved=True
    with pytest.raises(ValueError):
        prepare_evaluation_ready_annotations(
            annotation_path=unresolved_path,
            output_path=tmp_path / "eval_ready.csv",
            valid_issues=set(cats),
            valid_severities={"LOW", "MEDIUM", "HIGH"},
            require_zero_unresolved=True,
            allow_synthetic=True,
        )

    # Resolve disagreement -> allow_synthetic=False still blocks SYNTHETIC_DEV_ONLY, True succeeds
    exported_rows[0]["adjudicator_id"] = "ADJ_1"
    exported_rows[0]["adjudication_timestamp"] = "2026-02-05T10:00:00Z"
    exported_rows[0]["adjudicator_issue"] = cats[0]
    exported_rows[0]["adjudicator_severity"] = "MEDIUM"
    exported_rows[0]["adjudicator_actionable"] = "1"
    resolved_path = tmp_path / "ann_resolved.csv"
    with resolved_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(exported_rows[0].keys()))
        writer.writeheader()
        writer.writerows(exported_rows)

    with pytest.raises(ValueError):
        prepare_evaluation_ready_annotations(
            annotation_path=resolved_path,
            output_path=tmp_path / "eval_ready_blocked.csv",
            valid_issues=set(cats),
            valid_severities={"LOW", "MEDIUM", "HIGH"},
            require_zero_unresolved=True,
            allow_synthetic=False,
        )

    eval_summary = prepare_evaluation_ready_annotations(
        annotation_path=resolved_path,
        output_path=tmp_path / "eval_ready.csv",
        valid_issues=set(cats),
        valid_severities={"LOW", "MEDIUM", "HIGH"},
        require_zero_unresolved=True,
        allow_synthetic=True,
    )
    assert eval_summary["n_evaluation_ready_rows"] == len(exported_rows)

    # Reject sentiment labels and unknown taxonomy labels
    bad_sentiment_rows = copy.deepcopy(exported_rows)
    bad_sentiment_rows[0]["annotator_1_issue"] = "Negative"
    bad_sent_path = tmp_path / "ann_sentiment.csv"
    with bad_sent_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(bad_sentiment_rows[0].keys()))
        writer.writeheader()
        writer.writerows(bad_sentiment_rows)
    with pytest.raises(ValueError):
        load_and_adjudicate_annotations(bad_sent_path, valid_issues=set(cats))

    bad_cat_rows = copy.deepcopy(exported_rows)
    bad_cat_rows[0]["annotator_1_issue"] = "Unmapped_Category"
    bad_cat_path = tmp_path / "ann_bad_cat.csv"
    with bad_cat_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(bad_cat_rows[0].keys()))
        writer.writeheader()
        writer.writerows(bad_cat_rows)
    with pytest.raises(ValueError):
        load_and_adjudicate_annotations(bad_cat_path, valid_issues=set(cats))


def test_official_evaluator_status_export_and_readonly_execution(tmp_path: Path) -> None:
    base_cfg = load_configs(REPO_ROOT / "configs")
    awaiting = inspect_official_evaluator_status(
        {"official_evaluator": {"evaluate_py_path": None, "hidden_labels_accessible": False}}
    )
    assert awaiting["status"] == "AWAITING_OFFICIAL_EVALUATOR"

    missing_eval = tmp_path / "missing_evaluate.py"
    awaiting_missing = inspect_official_evaluator_status(
        {"official_evaluator": {"evaluate_py_path": str(missing_eval)}}
    )
    assert awaiting_missing["status"] == "AWAITING_OFFICIAL_EVALUATOR"

    eval_script = tmp_path / "evaluate.py"
    eval_script.write_text(
        (
            "import csv, json, pathlib, sys\n"
            "pred_path = pathlib.Path(sys.argv[1])\n"
            "with pred_path.open('r', encoding='utf-8') as fh:\n"
            "    rows = list(csv.DictReader(fh))\n"
            "print(json.dumps({'evaluated_rows': len(rows), 'status': 'OK'}))\n"
        ),
        encoding="utf-8",
    )

    cats = [f"Org_Slot_{idx:02d}" for idx in range(1, 16)]
    cfg = _clone_cfg_with_taxonomy(base_cfg, root_dir=tmp_path, categories=cats)
    ts = datetime(2026, 2, 1, 9, 0, tzinfo=timezone.utc)
    raw_records = [
        RawRecord(
            record_id=f"REC_{idx:03d}",
            source_record_id=f"SRC_{idx:03d}",
            source_channel=SourceChannel.ONLINE_REVIEW,
            store_id="ST_001",
            timestamp=ts,
            raw_text=f"Sample protected record {idx}",
            provenance_tag="SYNTHETIC_DEV_ONLY",
            metadata={"ext_id": f"EXT_{idx:03d}"},
        )
        for idx in range(1, 4)
    ]
    preds = [
        PredictionOutput(
            record_id=f"REC_{idx:03d}",
            pred_issue=cats[idx - 1],
            issue_confidence=0.91,
            pred_severity=SeverityLevel.MEDIUM,
            severity_confidence=0.85,
            actionability_prob=0.88,
            pred_actionable=True,
            model_version="rehearsal-v1",
        )
        for idx in range(1, 4)
    ]

    input_file = tmp_path / "protected_feedback.csv"
    input_file.write_text("record_id,text\nREC_001,sample\n", encoding="utf-8")

    pred_out = tmp_path / "predictions.csv"
    export_summary = export_predictions_for_official_evaluator(
        raw_records=raw_records,
        predictions=preds,
        cfg=cfg,
        output_path=pred_out,
        extra_id_field="ext_id",
        protected_input_paths=[input_file],
    )
    assert export_summary["n_predictions"] == 3
    assert export_summary["identifiers_preserved"] is True
    assert export_summary["categories_validated"] is True
    assert Path(export_summary["predictions_path"]).exists()

    # Invalid predicted category outside active taxonomy must fail fast
    bad_preds = copy.deepcopy(preds)
    bad_preds[0] = PredictionOutput(
        record_id="REC_001",
        pred_issue="Invented_Category",
        issue_confidence=0.90,
        pred_severity=SeverityLevel.MEDIUM,
        severity_confidence=0.80,
        actionability_prob=0.80,
        pred_actionable=True,
        model_version="rehearsal-v1",
    )
    with pytest.raises(ValueError):
        export_predictions_for_official_evaluator(
            raw_records=raw_records,
            predictions=bad_preds,
            cfg=cfg,
            output_path=tmp_path / "bad_predictions.csv",
        )

    log_path = tmp_path / "official_eval.log"
    run_res = run_official_evaluator(
        eval_cfg={"official_evaluator": {"evaluate_py_path": str(eval_script)}},
        evaluator_args=[str(pred_out)],
        log_path=log_path,
        protected_input_paths=[input_file],
    )
    assert run_res["returncode"] == 0
    assert run_res["inputs_unchanged"] is True
    assert "evaluated_rows" in log_path.read_text(encoding="utf-8")

    # Tampering with protected inputs during evaluation must raise RuntimeError
    tamper_script = tmp_path / "tamper_evaluate.py"
    tamper_script.write_text(
        (
            "import pathlib\n"
            f"pathlib.Path({str(input_file)!r}).write_text('MUTATED', encoding='utf-8')\n"
        ),
        encoding="utf-8",
    )
    before_hashes = compute_files_sha256([input_file])
    assert str(input_file.resolve()) in before_hashes
    with pytest.raises(RuntimeError):
        run_official_evaluator(
            eval_cfg={"official_evaluator": {"evaluate_py_path": str(tamper_script)}},
            evaluator_args=[],
            log_path=tmp_path / "tamper.log",
            protected_input_paths=[input_file],
        )


def test_preflight_incomplete_validation_failures_and_full_rehearsal_cutover(
    tmp_path: Path,
) -> None:
    # 1. Default template -> clean incomplete exit code 2 without synthetic fabrication
    report_missing, code_missing = round2_preflight.run_preflight(
        manifest_path=REPO_ROOT / "data" / "round2" / "ROUND2_INTAKE_TEMPLATE.yaml",
        config_dir=REPO_ROOT / "configs",
    )
    assert code_missing == 2
    assert report_missing["preflight_status"] == "INCOMPLETE_AWAITING_ORGANISER_ARTIFACTS"
    assert set(report_missing["missing_required_artifacts"]) == {"feedback_dataset", "store_master"}

    cli_missing = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "round2_preflight.py")],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    assert cli_missing.returncode == 2
    assert json.loads(cli_missing.stdout)["preflight_status"] == "INCOMPLETE_AWAITING_ORGANISER_ARTIFACTS"

    # 2. Simulated external drop in tmp_path with replaced 15-class taxonomy + tx exposure
    base_cfg = load_configs(REPO_ROOT / "configs")
    cats = [f"Org_Slot_{idx:02d}" for idx in range(1, 16)]
    schema_mapping = {
        "feedback": {
            "ext_id": "source_record_id",
            "chan": "source_channel",
            "shop": "store_id",
            "ts": "timestamp",
            "txt": "raw_text",
            "score": "rating",
        },
        "store_master": {
            "shop": "store_id",
            "area": "region",
            "tx_cnt": "transaction_count",
        },
    }
    channel_aliases = {"g_review": "online_review", "call_ctr": "call_transcript"}
    cfg = _clone_cfg_with_taxonomy(
        base_cfg,
        root_dir=tmp_path,
        categories=cats,
        exposure_override={"exposure_field": "transaction_count", "is_proxy": False},
        eval_override={
            "schema_mapping": schema_mapping,
            "channel_aliases": channel_aliases,
        },
    )
    cfg_dir = tmp_path / "rehearsal_configs"
    _write_config_dir(cfg, cfg_dir)

    stores = _build_synthetic_stores(6, exposure_mode="transaction_count")
    records = _build_synthetic_records(stores, cats, total_days=28, records_per_store=10)

    fb_csv = tmp_path / "ext_feedback.csv"
    with fb_csv.open("w", newline="", encoding="utf-8") as fh:
        fieldnames = ["ext_id", "chan", "shop", "ts", "txt", "score", "provenance_tag"]
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for idx, rec in enumerate(records):
            writer.writerow(
                {
                    "ext_id": rec.source_record_id or rec.record_id,
                    "chan": "g_review" if idx % 2 == 0 else "call_ctr",
                    "shop": rec.store_id,
                    "ts": rec.timestamp.isoformat(),
                    "txt": rec.raw_text,
                    "score": "" if rec.rating is None else str(rec.rating),
                    "provenance_tag": "SYNTHETIC_DEV_ONLY",
                }
            )

    st_csv = tmp_path / "ext_stores.csv"
    with st_csv.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=["shop", "area", "tx_cnt"])
        writer.writeheader()
        for st in stores:
            writer.writerow(
                {"shop": st.store_id, "area": st.region, "tx_cnt": str(st.transaction_count)}
            )

    bundle = _train_dummy_bundle(records, cats, cfg)
    model_path = tmp_path / "model_15c.joblib"
    bundle.save(model_path)

    pre_hashes = compute_files_sha256([fb_csv, st_csv])

    # 2a. Ingestion + baseline scoring ready (no official evaluate.py yet) -> exit 0
    rep_ingest, code_ingest = round2_preflight.run_preflight(
        manifest_path=REPO_ROOT / "data" / "round2" / "ROUND2_INTAKE_TEMPLATE.yaml",
        config_dir=cfg_dir,
        feedback_file=fb_csv,
        store_master=st_csv,
        model_artifact=model_path,
        allow_synthetic=True,
    )
    assert code_ingest == 0
    assert rep_ingest["preflight_status"] == "READY_FOR_INGESTION_AND_BASELINE_SCORING"
    assert rep_ingest["inputs_preserved_read_only"] is True
    assert rep_ingest["protected_inputs_sha256"] == pre_hashes
    assert rep_ingest["taxonomy_and_routing"]["valid_routing"] is True
    assert rep_ingest["model_compatibility"]["compatible"] is True
    assert rep_ingest["split_audit"]["group_overlap"]["zero_group_leakage"] is True
    assert rep_ingest["split_audit"]["store_overlap"]["zero_store_leakage"] is True

    # 2b. Full evaluation ready (with validated annotation batch + official evaluate.py)
    ann_csv = tmp_path / "ext_annotations.csv"
    ann_rows = [
        {
            "record_id": rec.record_id,
            "source_channel": rec.source_channel.value,
            "store_id": rec.store_id,
            "raw_text": rec.raw_text,
            "timestamp": rec.timestamp.isoformat(),
            "annotator_1_id": "A1",
            "annotator_1_issue": cats[idx % len(cats)],
            "annotator_1_severity": "MEDIUM",
            "annotator_1_actionable": "1",
            "annotator_2_id": "A2",
            "annotator_2_issue": cats[idx % len(cats)],
            "annotator_2_severity": "MEDIUM",
            "annotator_2_actionable": "1",
            "adjudicator_id": "",
            "adjudicator_issue": "",
            "adjudicator_severity": "",
            "adjudicator_actionable": "",
            "provenance_tag": "SYNTHETIC_DEV_ONLY",
        }
        for idx, rec in enumerate(records[:10])
    ]
    with ann_csv.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(ann_rows[0].keys()))
        writer.writeheader()
        writer.writerows(ann_rows)

    eval_py = tmp_path / "evaluate.py"
    eval_py.write_text("print('OFFICIAL_EVAL_STUB')\n", encoding="utf-8")

    json_out = tmp_path / "preflight_report.json"
    cli_full = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts" / "round2_preflight.py"),
            "--config-dir",
            str(cfg_dir),
            "--feedback-file",
            str(fb_csv),
            "--store-master",
            str(st_csv),
            "--annotations-file",
            str(ann_csv),
            "--evaluate-py",
            str(eval_py),
            "--model-artifact",
            str(model_path),
            "--allow-synthetic",
            "--json-out",
            str(json_out),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    assert cli_full.returncode == 0
    full_rep = json.loads(json_out.read_text(encoding="utf-8"))
    assert full_rep["preflight_status"] == "READY_FOR_FULL_EVALUATION"
    assert full_rep["inputs_preserved_read_only"] is True
    assert compute_files_sha256([fb_csv, st_csv, ann_csv]) == full_rep["protected_inputs_sha256"]

    # 2c. Mismatched old 10-class model vs 15-class taxonomy -> fail closed exit 2
    old_bundle = _train_dummy_bundle(records, [item["id"] for item in base_cfg.taxonomy["issue_types"]], base_cfg)
    old_model_path = tmp_path / "stale_10c_model.joblib"
    old_bundle.save(old_model_path)

    rep_mismatch, code_mismatch = round2_preflight.run_preflight(
        manifest_path=REPO_ROOT / "data" / "round2" / "ROUND2_INTAKE_TEMPLATE.yaml",
        config_dir=cfg_dir,
        feedback_file=fb_csv,
        store_master=st_csv,
        model_artifact=old_model_path,
        allow_synthetic=True,
    )
    assert code_mismatch == 2
    assert rep_mismatch["preflight_status"] == "FAILED_VALIDATION"
    assert rep_mismatch["model_compatibility"]["compatible"] is False


def test_fail_closed_synthetic_guard_unknown_store_and_broken_routing(tmp_path: Path) -> None:
    base_cfg = load_configs(REPO_ROOT / "configs")
    cats = [f"Org_Slot_{idx:02d}" for idx in range(1, 16)]
    cfg = _clone_cfg_with_taxonomy(base_cfg, root_dir=tmp_path, categories=cats)

    stores = _build_synthetic_stores(2, exposure_mode="store_size")
    st_csv = tmp_path / "stores.csv"
    with st_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["store_id", "region", "store_size"])
        w.writeheader()
        for s in stores:
            w.writerow({"store_id": s.store_id, "region": s.region, "store_size": s.store_size})

    fb_csv = tmp_path / "fb.csv"
    with fb_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(
            fh,
            fieldnames=[
                "record_id",
                "source_channel",
                "store_id",
                "timestamp",
                "raw_text",
                "provenance_tag",
            ],
        )
        w.writeheader()
        w.writerow(
            {
                "record_id": "R1",
                "source_channel": "online_review",
                "store_id": "UNKNOWN_STORE_999",
                "timestamp": "2026-02-01T10:00:00Z",
                "raw_text": "Unknown store test record",
                "provenance_tag": "SYNTHETIC_DEV_ONLY",
            }
        )

    # 1. allow_synthetic=False must block SYNTHETIC_DEV_ONLY and UNKNOWN_STORE_ID must fail readiness
    res_blocked = validate_round2_dataset(
        feedback_path=fb_csv,
        store_master_path=st_csv,
        cfg=cfg,
        allow_synthetic=False,
    )
    assert res_blocked.report["readiness_status"] != "READY_FOR_PIPELINE"

    res_unk_store = validate_round2_dataset(
        feedback_path=fb_csv,
        store_master_path=st_csv,
        cfg=cfg,
        allow_synthetic=True,
    )
    assert res_unk_store.report["readiness_status"] != "READY_FOR_PIPELINE"
    assert any(f["code"] == "UNKNOWN_STORE_ID" for f in res_unk_store.report["findings_sample"])

    # 2. Broken department routing fails round2_preflight
    bad_cfg = copy.deepcopy(cfg)
    bad_cfg.department_routing["issue_to_owner"].pop("Org_Slot_15")
    bad_cfg_dir = tmp_path / "bad_routing_cfg"
    _write_config_dir(bad_cfg, bad_cfg_dir)

    rep_bad, code_bad = round2_preflight.run_preflight(
        manifest_path=REPO_ROOT / "data" / "round2" / "ROUND2_INTAKE_TEMPLATE.yaml",
        config_dir=bad_cfg_dir,
        feedback_file=fb_csv,
        store_master=st_csv,
        allow_synthetic=True,
    )
    assert code_bad == 2
    assert rep_bad["preflight_status"] == "FAILED_VALIDATION"
    assert rep_bad["taxonomy_and_routing"]["valid_routing"] is False


def test_rehearse_round2_cutover_script_config_swap_and_fail_closed_probes(tmp_path: Path) -> None:
    import rehearse_round2_cutover

    payload = rehearse_round2_cutover.run_cutover_rehearsal(REPO_ROOT / "configs")
    assert payload["rehearsal_provenance_tag"] == "SYNTHETIC_DEV_ONLY_MOCK_ORGANISER_SCHEMA"
    co = payload["config_only_cutover"]
    assert co["preflight_exit_code"] == 0
    assert co["preflight_status"] == "READY_FOR_INGESTION_AND_BASELINE_SCORING"
    assert co["inputs_preserved_read_only"] is True
    assert co["taxonomy_categories"] == 28
    assert co["valid_routing"] is True
    assert co["model_compatible"] is True
    assert co["exposure_variable_used"] == "transaction_count"
    assert co["exposure_is_proxy"] is False
    assert co["zero_group_leakage"] is True
    assert co["zero_store_leakage"] is True
    assert co["pipeline_hypotheses_tested"] == co["pipeline_expected_hypotheses"]

    probes = payload["fail_closed_probes"]
    assert probes["incomplete_routing_exit_code"] == 2
    assert probes["incomplete_routing_status"] == "FAILED_VALIDATION"
    assert probes["missing_column_status"] == "FAILED_VALIDATION"
    assert "timestamp" in probes["missing_columns"]
    assert probes["unknown_store_and_bad_ts_status"] == "FAILED_VALIDATION"
    assert "UNKNOWN_STORE_ID" in probes["unknown_store_and_bad_ts_codes"]
    assert "INVALID_TIMESTAMP" in probes["unknown_store_and_bad_ts_codes"]
    assert probes["mixed_exposure_status"] == "FAILED_VALIDATION"
    assert "INCONSISTENT_EXPOSURE_MEASURE" in probes["mixed_exposure_codes"]
    assert probes["mixed_provenance_status"] == "FAILED_VALIDATION"
    assert "Mixed provenance violation" in probes["mixed_provenance_error"]
    assert probes["synthetic_blocked_on_real_cutover_status"] == "FAILED_VALIDATION"
    assert "Synthetic provenance rejected" in probes["synthetic_blocked_error"]


def test_readiness_warns_on_partial_alternative_exposure_and_routing_priority_errors(tmp_path: Path) -> None:
    base_cfg = load_configs(REPO_ROOT / "configs")
    bad_routing = copy.deepcopy(base_cfg.department_routing)
    bad_routing["policy_domain_priority"] = ["physical_safety", "nonexistent_domain"]
    errs = validate_routing_configuration(bad_routing, base_cfg.safety_lexicons, base_cfg.taxonomy)
    assert any("nonexistent_domain" in e for e in errs)

    st_csv = tmp_path / "partial_alt_stores.csv"
    with st_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["store_id", "region", "store_size", "transaction_count"])
        w.writeheader()
        w.writerow({"store_id": "S1", "region": "West", "store_size": "1000", "transaction_count": "4500"})
        w.writerow({"store_id": "S2", "region": "South", "store_size": "2000", "transaction_count": ""})

    fb_csv = tmp_path / "fb.csv"
    fb_csv.write_text(
        "record_id,source_channel,store_id,timestamp,raw_text,provenance_tag\n"
        "R1,online_review,S1,2026-03-01T10:00:00Z,Item 1 ok,SYNTHETIC_DEV_ONLY\n"
        "R2,online_review,S2,2026-03-02T10:00:00Z,Item 2 ok,SYNTHETIC_DEV_ONLY\n",
        encoding="utf-8",
    )
    res = validate_round2_dataset(feedback_path=fb_csv, store_master_path=st_csv, cfg=base_cfg, allow_synthetic=True)
    assert res.report["readiness_status"] == "READY_FOR_PIPELINE"
    assert any(f["code"] == "PARTIAL_ALTERNATIVE_EXPOSURE_COLUMN" for f in res.report["findings_sample"])
