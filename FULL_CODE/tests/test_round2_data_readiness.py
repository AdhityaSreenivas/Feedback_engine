"""Comprehensive tests for Round 2 dataset validation, dual annotation workflows, and split integrity."""

from __future__ import annotations

import csv
import json
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import polars as pl
import pytest

from feedback_engine.annotation import (
    ANNOTATION_COLUMNS,
    IAA_INTERPRETATION_NOTE,
    export_records_for_annotation,
    load_annotation_batch_with_report,
    prepare_evaluation_ready_annotations,
    write_annotation_template,
)
from feedback_engine.config import load_configs
from feedback_engine.contracts import RawRecord, SourceChannel, StoreMasterRecord
from feedback_engine.dedup import deduplicate_exact
from feedback_engine.evaluation import audit_split_integrity, build_leakage_free_splits
from feedback_engine.ingestion import validate_provenance_separation, validate_round2_dataset
from feedback_engine.normalisation import normalize_batch


def _write_csv(path: Path, header: list[str], rows: list[list[object]]) -> Path:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)
    return path


def test_round2_validator_accepts_valid_data_and_reports_quality(tmp_path):
    cfg = load_configs("configs")
    st_path = _write_csv(
        tmp_path / "stores.csv",
        ["store_id", "region", "store_size", "store_format"],
        [
            ["S-01", "West", 2500, "flagship"],
            ["S-02", "West", 900, "express"],
            ["S-03", "South", 1400, "standard"],
        ],
    )
    fb_path = _write_csv(
        tmp_path / "feedback.csv",
        [
            "record_id",
            "source_channel",
            "store_id",
            "timestamp",
            "raw_text",
            "language",
            "issue_type",
            "provenance_tag",
        ],
        [
            [
                "R1",
                "WhatsApp",
                "S-01",
                "2026-11-10T09:00:00Z",
                "Freezer 1 warm +9C",
                "hinglish",
                "Cold_Chain_Failure",
                "ORGANISER_ROUND2",
            ],
            [
                "R2",
                "online_review",
                "S-02",
                "2026-11-11 10:30:00",
                "   ",
                "en",
                "General_Praise_Noise",
                "ORGANISER_ROUND2",
            ],
            [
                "",
                "call_centre",
                "S-01",
                "2026-11-12T14:00:00",
                "UPI down at counter 2",
                "hi",
                "Billing_POS_Failure",
                "ORGANISER_ROUND2",
            ],
        ],
    )

    res = validate_round2_dataset(feedback_path=fb_path, store_master_path=st_path, cfg=cfg, allow_synthetic=False)
    rep = res.report

    assert rep["readiness_status"] == "READY_FOR_PIPELINE"
    assert rep["schema_validation"]["accepted_feedback_rows"] == 3
    assert rep["schema_validation"]["rejected_feedback_rows"] == 0
    assert rep["schema_validation"]["recoverable_issues_count"] >= 3  # alias, Z/space ts, synthesized ID
    assert rep["schema_validation"]["warnings_count"] >= 1  # whitespace text + missing identity IDs
    assert res.valid_records[1].raw_text == "   "  # raw text preserved byte-for-byte
    assert rep["data_quality"]["zero_feedback_stores"] == ["S-03"]
    assert rep["data_quality"]["language_distribution"]["from_input_metadata"]["hinglish"] == 1
    assert rep["provenance"]["contains_synthetic"] is False


def test_round2_validator_handles_missing_columns_bad_timestamps_unknown_stores_unexpected_cats_and_dups(tmp_path):
    cfg = load_configs("configs")
    st_good = _write_csv(tmp_path / "st_good.csv", ["store_id", "region", "store_size"], [["S-01", "West", 1200]])

    # 1. Missing required columns
    fb_missing_col = _write_csv(tmp_path / "missing_col.csv", ["store_id", "raw_text"], [["S-01", "hello"]])
    r_miss = validate_round2_dataset(feedback_path=fb_missing_col, store_master_path=st_good, cfg=cfg)
    assert r_miss.report["readiness_status"] == "FAILED_VALIDATION"
    assert set(r_miss.report["schema_validation"]["feedback_missing_required_columns"]) == {
        "source_channel",
        "timestamp",
    }

    # 2. Row-level failures accumulated cleanly without crashing or hiding errors
    fb_bad = _write_csv(
        tmp_path / "bad_rows.csv",
        ["record_id", "source_channel", "store_id", "timestamp", "raw_text", "issue_type", "provenance_tag"],
        [
            [
                "OK-1",
                "app_rating",
                "S-01",
                "2026-11-10T10:00:00",
                "Valid record",
                "Billing_POS_Failure",
                "ORGANISER_ROUND2",
            ],
            ["BAD-TS", "app_rating", "S-01", "not-a-timestamp", "Bad date", "Billing_POS_Failure", "ORGANISER_ROUND2"],
            [
                "BAD-ST",
                "app_rating",
                "S-UNKNOWN",
                "2026-11-10T11:00:00",
                "Unknown store",
                "Billing_POS_Failure",
                "ORGANISER_ROUND2",
            ],
            [
                "BAD-CAT",
                "app_rating",
                "S-01",
                "2026-11-10T12:00:00",
                "Unexpected label",
                "Made_Up_Issue",
                "ORGANISER_ROUND2",
            ],
            [
                "OK-1",
                "app_rating",
                "S-01",
                "2026-11-10T13:00:00",
                "Duplicate ID",
                "Billing_POS_Failure",
                "ORGANISER_ROUND2",
            ],
            ["   ", "app_rating", "S-01", "2026-11-10T14:00:00", "   ", "General_Praise_Noise", "ORGANISER_ROUND2"],
        ],
    )
    r_bad = validate_round2_dataset(feedback_path=fb_bad, store_master_path=st_good, cfg=cfg)
    assert r_bad.report["readiness_status"] == "FAILED_VALIDATION"
    codes = {f["code"] for f in r_bad.report["findings_sample"]}
    assert {
        "INVALID_TIMESTAMP",
        "UNKNOWN_STORE_ID",
        "UNEXPECTED_TAXONOMY_CATEGORY",
        "DUPLICATE_RECORD_ID",
        "INVALID_IDENTIFIER",
        "EMPTY_RAW_TEXT",
    } <= codes
    assert len(r_bad.valid_records) == 1  # Only OK-1 passed cleanly


def test_synthetic_and_real_provenance_separation():
    assert validate_provenance_separation(["ORGANISER_ROUND2", "HUMAN_REVIEWED"])["contains_synthetic"] is False
    assert (
        validate_provenance_separation(["SYNTHETIC_DEMO_ONLY"], allow_synthetic_only=True)["contains_synthetic"] is True
    )

    with pytest.raises(ValueError, match="Synthetic provenance rejected"):
        validate_provenance_separation(["SYNTHETIC_DEV_ONLY"], allow_synthetic_only=False)

    with pytest.raises(ValueError, match="Mixed provenance violation"):
        validate_provenance_separation(["SYNTHETIC_DEMO_ONLY", "ORGANISER_ROUND2"], allow_synthetic_only=True)


def test_annotation_export_import_disagreement_adjudication_and_eval_ready(tmp_path):
    cfg = load_configs("configs")
    valid_issues = {x["id"] for x in cfg.taxonomy["issue_types"]}

    tpl_path = write_annotation_template(tmp_path / "blank_template.csv")
    assert tpl_path.exists()
    assert tpl_path.read_text(encoding="utf-8").strip().split(",") == ANNOTATION_COLUMNS
    with pytest.raises(FileExistsError):
        write_annotation_template(tpl_path, overwrite=False)

    t0 = datetime(2026, 11, 1, 9, 0)
    recs = [
        RawRecord(
            record_id="REC-A",
            source_channel=SourceChannel.STAFF_WHATSAPP,
            store_id="S-01",
            timestamp=t0,
            raw_text="Freezer 2 warm +9C milk spoiled",
            reporter_id="PII-STAFF-PHONE-99",
            message_id="MSG-SECRET-1",
            provenance_tag="ORGANISER_ROUND2",
        ),
        RawRecord(
            record_id="REC-B",
            source_channel=SourceChannel.ONLINE_REVIEW,
            store_id="S-02",
            timestamp=t0 + timedelta(days=1),
            raw_text="Biscuit claimed nut free but contained peanuts",
            reporter_id="PII-USER-44",
            provenance_tag="ORGANISER_ROUND2",
        ),
        RawRecord(
            record_id="REC-C",
            source_channel=SourceChannel.ONLINE_REVIEW,
            store_id="S-02",
            timestamp=t0 + timedelta(days=2),
            raw_text="App crashed twice during checkout",
            provenance_tag="ORGANISER_ROUND2",
        ),
    ]

    # Export to CSV without exposing PII and verify no-overwrite protection
    exp_csv = export_records_for_annotation(recs, tmp_path / "batch1.csv", annotation_version="rt05-v2")
    raw_csv_text = exp_csv.read_text(encoding="utf-8")
    assert "PII-STAFF-PHONE-99" not in raw_csv_text
    assert "MSG-SECRET-1" not in raw_csv_text
    with pytest.raises(FileExistsError):
        export_records_for_annotation(recs, exp_csv)

    # Parquet export works cleanly too
    exp_pq = export_records_for_annotation(recs, tmp_path / "batch1.parquet")
    assert pl.read_parquet(exp_pq).height == 3

    # Populate dual annotations with one unresolved disagreement (REC-B) and one resolved disagreement (REC-C)
    with exp_csv.open("r", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))

    # REC-A: full agreement
    rows[0].update(
        {
            "annotator_1_id": "ANN-01",
            "annotator_1_timestamp": "2026-11-05T10:00:00",
            "annotator_1_issue": "Cold_Chain_Failure",
            "annotator_1_severity": "HIGH",
            "annotator_1_actionable": "1",
            "annotator_1_policy_sensitive": "false",
            "annotator_2_id": "ANN-02",
            "annotator_2_timestamp": "2026-11-05T11:00:00",
            "annotator_2_issue": "Cold_Chain_Failure",
            "annotator_2_severity": "HIGH",
            "annotator_2_actionable": "1",
            "annotator_2_policy_sensitive": "false",
        }
    )
    # REC-B: unresolved disagreement on issue_type & policy_sensitive
    rows[1].update(
        {
            "annotator_1_id": "ANN-01",
            "annotator_1_timestamp": "2026-11-05T10:05:00",
            "annotator_1_issue": "Food_Safety_Allergen",
            "annotator_1_severity": "HIGH",
            "annotator_1_actionable": "1",
            "annotator_1_policy_sensitive": "true",
            "annotator_2_id": "ANN-02",
            "annotator_2_timestamp": "2026-11-05T11:05:00",
            "annotator_2_issue": "Delivery_Packaging_Damage",
            "annotator_2_severity": "HIGH",
            "annotator_2_actionable": "1",
            "annotator_2_policy_sensitive": "false",
        }
    )
    # REC-C: disagreed then adjudicated
    rows[2].update(
        {
            "annotator_1_id": "ANN-01",
            "annotator_1_timestamp": "2026-11-05T10:10:00",
            "annotator_1_issue": "App_Digital_Ordering",
            "annotator_1_severity": "MEDIUM",
            "annotator_1_actionable": "1",
            "annotator_1_policy_sensitive": "false",
            "annotator_2_id": "ANN-02",
            "annotator_2_timestamp": "2026-11-05T11:10:00",
            "annotator_2_issue": "Billing_POS_Failure",
            "annotator_2_severity": "MEDIUM",
            "annotator_2_actionable": "1",
            "annotator_2_policy_sensitive": "false",
            "adjudicator_id": "LEAD-01",
            "adjudication_timestamp": "2026-11-06T09:00:00",
            "adjudicator_issue": "App_Digital_Ordering",
            "adjudicator_severity": "MEDIUM",
            "adjudicator_actionable": "1",
            "adjudicator_policy_sensitive": "false",
            "adjudication_notes": "Mobile app checkout screen crash",
        }
    )

    ann_pending = tmp_path / "ann_pending.csv"
    with ann_pending.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=ANNOTATION_COLUMNS)
        w.writeheader()
        w.writerows(rows)

    parsed, _, rep = load_annotation_batch_with_report(ann_pending, valid_issues=valid_issues)
    assert parsed[0].adjudication_status == "AGREED"
    assert parsed[1].adjudication_status == "PENDING_ADJUDICATION"
    assert parsed[1].resolved_issue is None
    assert set(parsed[1].disagreement_fields) == {"issue_type", "policy_sensitive"}
    assert parsed[2].adjudication_status == "ADJUDICATED"
    assert rep["unresolved_disagreement_count"] == 1
    assert rep["adjudicated_count"] == 1
    assert rep["inter_annotator_agreement"]["iaa_interpretation_note"] == IAA_INTERPRETATION_NOTE
    assert len(rep["class_balance"]["missing_taxonomy_classes"]) == len(valid_issues) - 2

    # Unresolved disagreement must block producing evaluation-ready output
    with pytest.raises(ValueError, match="unresolved disagreements"):
        prepare_evaluation_ready_annotations(
            annotation_path=ann_pending, output_path=tmp_path / "eval_ready.parquet", valid_issues=valid_issues
        )

    # Complete adjudication on REC-B -> succeeds cleanly
    rows[1].update(
        {
            "adjudicator_id": "LEAD-01",
            "adjudication_timestamp": "2026-11-06T09:05:00",
            "adjudicator_issue": "Food_Safety_Allergen",
            "adjudicator_severity": "HIGH",
            "adjudicator_actionable": "1",
            "adjudicator_policy_sensitive": "true",
            "adjudication_notes": "Confirmed nut allergen presence",
        }
    )
    ann_done = tmp_path / "ann_done.csv"
    with ann_done.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=ANNOTATION_COLUMNS)
        w.writeheader()
        w.writerows(rows)

    ready = prepare_evaluation_ready_annotations(
        annotation_path=ann_done, output_path=tmp_path / "eval_ready.parquet", valid_issues=valid_issues
    )
    assert ready["n_evaluation_ready_rows"] == 3
    assert pl.read_parquet(tmp_path / "eval_ready.parquet").height == 3

    # Reject duplicate annotation IDs and invalid taxonomy labels
    dup_csv = tmp_path / "ann_dup.csv"
    with dup_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=ANNOTATION_COLUMNS)
        w.writeheader()
        w.writerows([rows[0], rows[0]])
    with pytest.raises(ValueError, match="Duplicate annotation submission"):
        load_annotation_batch_with_report(dup_csv, valid_issues=valid_issues)

    bad_lbl_rows = [dict(rows[0])]
    bad_lbl_rows[0]["annotator_1_issue"] = "Not_A_Taxonomy_Issue"
    bad_lbl_csv = tmp_path / "ann_bad_lbl.csv"
    with bad_lbl_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=ANNOTATION_COLUMNS)
        w.writeheader()
        w.writerows(bad_lbl_rows)
    with pytest.raises(ValueError, match="Unknown taxonomy issue_type"):
        load_annotation_batch_with_report(bad_lbl_csv, valid_issues=valid_issues)


def test_cross_store_group_isolation_and_split_integrity_audit():
    stores = [
        StoreMasterRecord(store_id="S-01", region="West", store_size=1000.0),
        StoreMasterRecord(store_id="S-02", region="West", store_size=1200.0),
        StoreMasterRecord(store_id="S-03", region="South", store_size=1500.0),
        StoreMasterRecord(store_id="S-04", region="South", store_size=900.0),
    ]
    t0 = datetime(2026, 10, 1, 9, 0)
    recs: list[RawRecord] = []
    issue_labels: dict[str, str] = {}
    sev_labels: dict[str, str] = {}
    act_labels: dict[str, int] = {}

    for i in range(40):
        rid = f"R-{i:02d}"
        sid = stores[i % len(stores)].store_id
        recs.append(
            RawRecord(
                record_id=rid,
                source_record_id=f"SRC-{i}",
                source_channel=SourceChannel.ONLINE_REVIEW,
                store_id=sid,
                timestamp=t0 + timedelta(days=i),
                raw_text=f"Store feedback message {i}",
                provenance_tag="ORGANISER_ROUND2",
            )
        )
        issue_labels[rid] = "Billing_POS_Failure" if i % 2 == 0 else "Cold_Chain_Failure"
        sev_labels[rid] = "MEDIUM" if i % 2 == 0 else "HIGH"
        act_labels[rid] = 1

    # Add a late cross-store forwarded copy referencing early SRC-0 -> MUST stay grouped cleanly
    recs.append(
        RawRecord(
            record_id="FWD-COPY",
            source_channel=SourceChannel.STAFF_WHATSAPP,
            store_id="S-03",
            timestamp=t0 + timedelta(days=60),
            raw_text="Forwarded copy of Store feedback message 0",
            copy_provenance_id="SRC-0",
            provenance_tag="ORGANISER_ROUND2",
        )
    )
    issue_labels["FWD-COPY"] = "Billing_POS_Failure"
    sev_labels["FWD-COPY"] = "MEDIUM"
    act_labels["FWD-COPY"] = 1

    norms = normalize_batch(recs)
    dedups = deduplicate_exact(recs, norms)
    splits = build_leakage_free_splits(recs, dedups, stores, leave_store_out_frac=0.25, seed=42)
    audit = audit_split_integrity(
        splits,
        recs,
        dedups,
        issue_labels=issue_labels,
        severity_labels=sev_labels,
        actionable_labels=act_labels,
        calibration_fraction=0.20,
    )

    assert audit["group_overlap"]["zero_group_leakage"] is True
    assert audit["store_overlap"]["zero_store_leakage"] is True
    assert audit["calibration_separation"]["disjoint_from_base_train"] is True
    assert audit["calibration_separation"]["disjoint_from_val_and_test"] is True
    assert audit["calibration_separation"]["strictly_post_base_chronology"] is True
    assert "chrono_calibration" in audit["split_dates"]
    assert "chrono_test" in audit["class_support"]


def test_validate_round2_data_cli_smoke(tmp_path):
    root = Path(__file__).resolve().parents[1]
    script = root / "scripts" / "validate_round2_data.py"

    # Without files -> clean awaiting message exit 2
    res_empty = subprocess.run([sys.executable, str(script)], capture_output=True, text=True)
    assert res_empty.returncode == 2
    assert json.loads(res_empty.stdout)["readiness_status"] == "AWAITING_ORGANISER_DATA"

    # With valid local test files -> exit 0 + split audit
    st = _write_csv(
        tmp_path / "st.csv", ["store_id", "region", "store_size"], [["S-01", "West", 1000], ["S-02", "West", 800]]
    )
    fb = _write_csv(
        tmp_path / "fb.csv",
        ["record_id", "source_channel", "store_id", "timestamp", "raw_text", "provenance_tag"],
        [
            [
                f"R{i}",
                "online_review",
                f"S-0{(i % 2) + 1}",
                (datetime(2026, 11, 1) + timedelta(days=i)).isoformat(),
                f"Feedback {i}",
                "ORGANISER_ROUND2",
            ]
            for i in range(12)
        ],
    )
    res_ok = subprocess.run(
        [sys.executable, str(script), "--feedback-file", str(fb), "--store-master", str(st), "--audit-splits"],
        capture_output=True,
        text=True,
        check=True,
    )
    payload = json.loads(res_ok.stdout)
    assert payload["dataset_validation"]["readiness_status"] == "READY_FOR_PIPELINE"
    assert payload["split_audit"]["group_overlap"]["zero_group_leakage"] is True
    assert payload["split_audit"]["store_overlap"]["zero_store_leakage"] is True


def test_round2_compatibility_sparse_csv_mixed_timestamps_aliases_and_scaling(tmp_path):
    from feedback_engine.anomaly import compute_store_exposure_weights
    from feedback_engine.config import EngineConfig

    cfg = load_configs("configs")
    # Build custom 32-category taxonomy + matching routing config dynamically (no hardcoded 10-class assumption)
    custom_cats = [
        {"id": f"Org_Tax_Cat_{i:02d}", "description": f"Synthetic org slot {i:02d}", "default_severity_prior": "MEDIUM"}
        for i in range(1, 33)
    ]
    owners = list(cfg.department_routing["owning_functions"])
    custom_routing = {
        **cfg.department_routing,
        "issue_to_owner": {c["id"]: owners[i % len(owners)] for i, c in enumerate(custom_cats)},
    }
    custom_cfg = EngineConfig(
        root_dir=cfg.root_dir,
        taxonomy={**cfg.taxonomy, "taxonomy_version": "org-32-test", "issue_types": custom_cats},
        department_routing=custom_routing,
        safety_lexicons=cfg.safety_lexicons,
        exposure=cfg.exposure,
        model=cfg.model,
        stats=cfg.stats,
        eval=cfg.eval,
    )

    # Store master with blank optional store_format/city_tier, explicit exposure_weight override, and 18 stores
    st_rows = [
        [f"ORG-ST-{i:02d}", "North" if i % 2 else "East", 800 + i * 250, "", "", round(0.5 + 0.1 * i, 2), f"extra-{i}"]
        for i in range(1, 19)
    ]
    st_path = _write_csv(
        tmp_path / "org_stores.csv",
        [
            "store_code",
            "region",
            "daily_transactions",
            "store_format",
            "city_tier",
            "exposure_weight",
            "extra_store_meta",
        ],
        st_rows,
    )

    # 1,100 rows where `rating` and `copy_provenance_id` are empty across the first 1,050 rows (past infer_schema_length=1000)
    # and include mixed ISO Z / +05:30 / -05:00 / YYYY/MM/DD timestamps + custom column aliases + extra columns
    ts_samples = [
        "2026-11-10T09:00:00Z",
        "2026-11-10T14:30:00+05:30",
        "2026-11-10T04:00:00-05:00",
        "2026/11/10 09:00:00",
        "2026/11/11",
    ]
    fb_rows = []
    for i in range(1100):
        late = i >= 1050
        fb_rows.append(
            [
                f"ORG-R-{i:04d}",
                ["online_review", "mobile_app", "WhatsApp", "phone_transcript"][i % 4],
                f"ORG-ST-{(i % 18) + 1:02d}",
                ts_samples[i % len(ts_samples)],
                f"Test feedback body item {i} {'truncated...' if late else ''}",
                f"Org_Tax_Cat_{(i % 32) + 1:02d}",
                3.5 if late else "",
                "ORG-R-0001" if late else "",
                f"CAMP-{i % 5}",
                "SYNTHETIC_DEV_ONLY",
            ]
        )
    fb_path = _write_csv(
        tmp_path / "org_feedback.csv",
        [
            "record_id",
            "channel",
            "store_code",
            "created_at",
            "review_text",
            "issue_type",
            "rating",
            "copy_provenance_id",
            "campaign_id",
            "provenance_tag",
        ],
        fb_rows,
    )

    res = validate_round2_dataset(
        feedback_path=fb_path,
        store_master_path=st_path,
        cfg=custom_cfg,
        allow_synthetic=True,
        column_mapping={
            "store_master": {"store_code": "store_id", "daily_transactions": "store_size"},
            "feedback": {
                "channel": "source_channel",
                "store_code": "store_id",
                "created_at": "timestamp",
                "review_text": "raw_text",
            },
        },
    )
    rep = res.report
    assert rep["readiness_status"] == "READY_FOR_PIPELINE"
    assert rep["schema_validation"]["accepted_feedback_rows"] == 1100
    assert rep["schema_validation"]["accepted_store_rows"] == 18
    assert rep["schema_validation"]["rejected_feedback_rows"] == 0
    assert "campaign_id" in rep["schema_validation"]["feedback_extra_columns"]
    assert "extra_store_meta" in rep["schema_validation"]["store_extra_columns"]
    assert rep["schema_validation"]["feedback_applied_column_aliases"]["review_text"] == "raw_text"
    assert res.valid_stores[0].store_format == "standard"
    assert res.valid_stores[0].city_tier == "tier_2"
    # First three timestamps all convert cleanly to 2026-11-10T09:00:00 naive UTC
    assert (
        res.valid_records[0].timestamp
        == res.valid_records[1].timestamp
        == res.valid_records[2].timestamp
        == datetime(2026, 11, 10, 9, 0)
    )
    # Explicit exposure_weight from store_master overrides store_size proxy when provided
    exp_weights = compute_store_exposure_weights(res.valid_stores, custom_cfg.exposure)
    assert exp_weights["ORG-ST-01"] == 0.6


def test_store_master_duplicate_and_invalid_size_rejected(tmp_path):
    cfg = load_configs("configs")
    st_bad = _write_csv(
        tmp_path / "st_bad.csv",
        ["store_id", "region", "store_size"],
        [["S-01", "West", 1000], ["S-01", "West", 1200], ["S-02", "South", -50]],
    )
    fb = _write_csv(
        tmp_path / "fb.csv",
        ["record_id", "source_channel", "store_id", "timestamp", "raw_text", "provenance_tag"],
        [["R1", "online_review", "S-01", "2026-11-10T10:00:00", "Valid message", "ORGANISER_ROUND2"]],
    )
    res = validate_round2_dataset(feedback_path=fb, store_master_path=st_bad, cfg=cfg)
    assert res.report["readiness_status"] == "FAILED_VALIDATION"
    codes = {f["code"] for f in res.report["findings_sample"]}
    assert {"DUPLICATE_STORE_ID", "INVALID_STORE_ROW"} <= codes
