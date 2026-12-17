"""Backend workspace loader for Demo Mode and Uploaded/Local Data Mode.

Reuses frozen Level 1 ingestion, validation, pipeline execution, and PDF generation
without bypassing guardrails or transmitting data externally.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
import re
import tempfile
from typing import Any, Optional

from feedback_engine.anomaly import compute_store_exposure_weights
from feedback_engine.config import EngineConfig, load_configs
from feedback_engine.contracts import (
    AnomalySignal,
    DeduplicationResult,
    EscalationItem,
    NormalizedRecord,
    PolicyAlert,
    PredictionOutput,
    RawRecord,
    SourceChannel,
    StoreMasterRecord,
)
from feedback_engine.dedup import deduplicate_exact
from feedback_engine.evaluation import build_leakage_free_splits, run_level1_pipeline
from feedback_engine.evaluation.dev_fixtures import build_synthetic_dev_fixture
from feedback_engine.ingestion import (
    is_synthetic_provenance,
    read_tabular_file,
    validate_raw_records,
    validate_store_master,
)
from feedback_engine.logging_utils import get_logger
from feedback_engine.models import Level1ClassifierBundle, ModelNotTrainedError, train_level1_baseline
from feedback_engine.normalisation import normalize_batch
from feedback_engine.reporting import build_regional_summary, export_regional_brief_pdf
from feedback_engine.security import (
    DEFAULT_MAX_ROWS,
    DEFAULT_MAX_UPLOAD_BYTES,
    reject_remote_uri,
    resolve_trusted_config_dir,
    resolve_trusted_model_artifact,
    safe_child_path,
    safe_filename_token,
    validate_upload_bytes_and_name,
)

logger = get_logger(__name__)
_OPTIONAL_FEEDBACK_COLS = (
    "source_record_id",
    "rating",
    "reporter_id",
    "message_id",
    "ingestion_provenance",
    "copy_provenance_id",
)
_REQUIRED_FEEDBACK_COLS = ("source_channel", "store_id", "timestamp", "raw_text")
_REQUIRED_STORE_COLS = ("store_id", "region", "store_size")


@dataclass(frozen=True)
class DashboardWorkspace:
    """Complete immutable snapshot of validated inputs and Level 1 pipeline outputs."""

    mode: str  # "demo" | "local"
    is_synthetic_demo: bool
    raw_records: list[RawRecord]
    norm_records: list[NormalizedRecord]
    stores: list[StoreMasterRecord]
    stores_by_id: dict[str, StoreMasterRecord]
    exposure_weights: dict[str, float]
    dedup_results: list[DeduplicationResult]
    policy_alerts: list[PolicyAlert]
    predictions: list[PredictionOutput]
    anomaly_signals: list[AnomalySignal]
    escalations: list[EscalationItem]
    regional_summaries: dict[str, dict[str, Any]]
    baseline_validation: dict[str, Any]
    inference_telemetry: dict[str, Any]
    total_runtime_seconds: float
    min_timestamp: Optional[datetime]
    max_timestamp: Optional[datetime]
    cfg: EngineConfig
    validation_warnings: list[str] = field(default_factory=list)
    data_source_label: str = ""


def _reject_remote_uri(path_or_uri: str | Path) -> Path:
    return reject_remote_uri(path_or_uri)


def _inspect_missing_columns(
    rows: list[dict[str, Any]],
    required_cols: tuple[str, ...],
    optional_cols: tuple[str, ...] = (),
    entity_label: str = "dataset",
) -> list[str]:
    if not rows:
        raise ValueError(f"Uploaded or local {entity_label} contains 0 rows.")
    present = set(rows[0].keys())
    for row in rows[:20]:
        present.update(k for k, v in row.items() if v is not None)
    missing_req = [c for c in required_cols if c not in present]
    if missing_req:
        raise ValueError(f"{entity_label} missing required column(s): {missing_req}")
    warnings: list[str] = []
    missing_opt = [c for c in optional_cols if c not in present]
    if missing_opt:
        warnings.append(
            f"{entity_label}: optional provenance/metadata column(s) absent ({', '.join(missing_opt)}); conservative defaults applied."
        )
    return warnings


def _enrich_demo_records_for_all_views(
    stores: list[StoreMasterRecord],
    base_raw: list[RawRecord],
    base_labels: list[dict[str, Any]],
) -> tuple[list[RawRecord], list[dict[str, Any]]]:
    """Deterministically augment SYNTHETIC_DEV_ONLY fixtures to showcase all safety/team/dedup states."""
    raw = list(base_raw)
    labels = list(base_labels)
    max_ts = max(r.timestamp for r in raw)
    idx = len(raw) + 100

    # Extra synthetic records exercising physical_safety, hygiene, staff_misconduct, HR, dedup candidates & copies
    extras = [
        (
            "S-03",
            SourceChannel.STAFF_WHATSAPP,
            max_ts - timedelta(hours=18),
            "exposed wire near freezer 3 panel causing electric shock hazard",
            None,
            "REP-STAFF-03",
            "MSG-DEMO-PS",
            None,
            "Cold_Chain_Failure",
            "HIGH",
            1,
        ),
        (
            "S-02",
            SourceChannel.CALL_TRANSCRIPT,
            max_ts - timedelta(hours=12),
            "Thank you for calling. Caller: cockroach seen in dairy aisle and rotten smell",
            None,
            "REP-CUST-202",
            "MSG-DEMO-HYG",
            None,
            "Store_Hygiene_Pest",
            "HIGH",
            1,
        ),
        (
            "S-05",
            SourceChannel.ONLINE_REVIEW,
            max_ts - timedelta(hours=9),
            "cashier staff shouted abuse and asked bribe at billing desk",
            1.0,
            "REP-CUST-501",
            "MSG-DEMO-HR",
            None,
            "Staff_Misconduct",
            "HIGH",
            1,
        ),
        # Training + horizon samples so HR/Hygiene appear in ML predictions cleanly
        (
            "S-01",
            SourceChannel.ONLINE_REVIEW,
            max_ts - timedelta(days=15),
            "dirty washroom floor foul odor near bakery",
            1.0,
            "REP-CUST-101",
            "MSG-DEMO-H1",
            None,
            "Store_Hygiene_Pest",
            "HIGH",
            1,
        ),
        (
            "S-02",
            SourceChannel.ONLINE_REVIEW,
            max_ts - timedelta(days=14),
            "rude cashier staff misbehaved during checkout",
            1.0,
            "REP-CUST-102",
            "MSG-DEMO-S1",
            None,
            "Staff_Misconduct",
            "HIGH",
            1,
        ),
        # Cross-channel copy referencing the S-04 spike's first message & an ambiguous candidate without identity
        (
            "S-04",
            SourceChannel.CALL_TRANSCRIPT,
            max_ts - timedelta(hours=6),
            "Fwd from WhatsApp note: frzr #2 garam ho raha h temp +9C",
            None,
            None,
            None,
            raw[-5].record_id if len(raw) >= 5 else None,
            "Cold_Chain_Failure",
            "HIGH",
            1,
        ),
        # Ambiguous unverified same-channel repeat within 72h (no reporter_id/message_id -> DUPLICATE_CANDIDATE)
        (
            "S-01",
            SourceChannel.ONLINE_REVIEW,
            max_ts - timedelta(hours=8),
            "UPI scanner failed twice at billing counter 2",
            2.0,
            None,
            None,
            None,
            "Billing_POS_Failure",
            "MEDIUM",
            1,
        ),
        (
            "S-01",
            SourceChannel.ONLINE_REVIEW,
            max_ts - timedelta(hours=5),
            "UPI scanner failed twice at billing counter 2",
            2.0,
            None,
            None,
            None,
            "Billing_POS_Failure",
            "MEDIUM",
            1,
        ),
        # Confirmed duplicate via matching message_id on S-05
        (
            "S-05",
            SourceChannel.ONLINE_REVIEW,
            max_ts - timedelta(hours=8),
            "cashier staff shouted abuse and asked bribe at billing desk",
            1.0,
            "REP-CUST-501",
            "MSG-DEMO-HR",
            None,
            "Staff_Misconduct",
            "HIGH",
            1,
        ),
    ]

    for off, (st_id, ch, ts, txt, rating, rep_id, msg_id, copy_id, iss, sev, act) in enumerate(extras):
        idx += 1
        rid = f"DEV-X-{idx:04d}"
        raw.append(
            RawRecord(
                record_id=rid,
                source_record_id=f"SRC-X-{idx:04d}" if rep_id or msg_id else None,
                source_channel=ch,
                store_id=st_id,
                timestamp=ts,
                raw_text=txt,
                rating=rating,
                reporter_id=rep_id,
                message_id=msg_id,
                copy_provenance_id=copy_id,
                provenance_tag="SYNTHETIC_DEV_ONLY",
            )
        )
        labels.append(
            {
                "record_id": rid,
                "issue_type": iss,
                "severity": sev,
                "actionable": act,
            }
        )
    return raw, labels


def _workspace_from_pipeline_result(
    mode: str,
    is_synthetic_demo: bool,
    raw_records: list[RawRecord],
    norm_records: list[NormalizedRecord],
    stores: list[StoreMasterRecord],
    exposure_weights: dict[str, float],
    res: dict[str, Any],
    cfg: EngineConfig,
    validation_warnings: list[str],
    data_source_label: str,
) -> DashboardWorkspace:
    ts_list = [r.timestamp for r in raw_records]
    merged_warnings = list(validation_warnings)
    bval = res.get("baseline_validation") or {}
    if bval.get("dispersion_status") in {"FAILED_OVERDISPERSION_ASSUMPTION", "WARNING_ELEVATED_DISPERSION"}:
        warn_msg = str(bval.get("dispersion_warning", "")).strip()
        if warn_msg and warn_msg not in merged_warnings:
            merged_warnings.append(warn_msg)
    return DashboardWorkspace(
        mode=mode,
        is_synthetic_demo=is_synthetic_demo,
        raw_records=raw_records,
        norm_records=norm_records,
        stores=stores,
        stores_by_id={s.store_id: s for s in stores},
        exposure_weights=exposure_weights,
        dedup_results=res["dedup_results"],
        policy_alerts=res["policy_alerts"],
        predictions=res["predictions"],
        anomaly_signals=res["anomaly_signals"],
        escalations=res["escalations"],
        regional_summaries=res["regional_summaries"],
        baseline_validation=res["baseline_validation"],
        inference_telemetry=res["inference_telemetry"],
        total_runtime_seconds=res["total_runtime_seconds"],
        min_timestamp=min(ts_list) if ts_list else None,
        max_timestamp=max(ts_list) if ts_list else None,
        cfg=cfg,
        validation_warnings=merged_warnings,
        data_source_label=data_source_label,
    )


def load_demo_workspace(
    config_dir: str | Path = "configs",
    enrich_demo: bool = True,
) -> DashboardWorkspace:
    """Build deterministic SYNTHETIC_DEV_ONLY workspace executing the complete Level 1 pipeline."""
    cfg = load_configs(config_dir)
    stores, raw_base, labels_base = build_synthetic_dev_fixture(seed=int(cfg.eval.get("random_seed", 42)))
    if enrich_demo:
        raw_records, labels = _enrich_demo_records_for_all_views(stores, raw_base, labels_base)
    else:
        raw_records, labels = raw_base, labels_base

    norm_records = normalize_batch(raw_records)
    dedup_res = deduplicate_exact(raw_records, norm_records)
    splits = build_leakage_free_splits(
        raw_records,
        dedup_res,
        stores,
        chrono_train_frac=float(cfg.eval["splits"]["chronological_train_fraction"]),
        chrono_val_frac=float(cfg.eval["splits"]["chronological_val_fraction"]),
        leave_store_out_frac=float(cfg.eval["splits"]["leave_store_out_fraction"]),
        seed=int(cfg.eval.get("random_seed", 42)),
    )

    train_id_set = set(splits.chrono_train_ids)
    lbl_by_id = {x["record_id"]: x for x in labels}
    norm_by_id = {n.record_id: n for n in norm_records}
    train_raw = [r for r in raw_records if r.record_id in train_id_set]
    bundle = train_level1_baseline(
        norm_records=[norm_by_id[r.record_id] for r in train_raw],
        raw_records=train_raw,
        issue_labels=[lbl_by_id[r.record_id]["issue_type"] for r in train_raw],
        severity_labels=[lbl_by_id[r.record_id]["severity"] for r in train_raw],
        actionable_labels=[lbl_by_id[r.record_id]["actionable"] for r in train_raw],
        taxonomy_cfg=cfg.taxonomy,
        model_cfg=cfg.model,
        heldout_store_ids=splits.heldout_store_ids,
    )

    with tempfile.TemporaryDirectory() as tmp_dir:
        res = run_level1_pipeline(
            raw_records=raw_records,
            stores=stores,
            cfg=cfg,
            model_bundle=bundle,
            heldout_store_ids=splits.heldout_store_ids,
            output_dir=Path(tmp_dir),
        )

    exposure_weights = compute_store_exposure_weights(stores, cfg.exposure)
    logger.info(
        "Loaded SYNTHETIC_DEV_ONLY demo workspace (%d records, %d stores, %d escalations).",
        len(raw_records),
        len(stores),
        len(res["escalations"]),
    )
    return _workspace_from_pipeline_result(
        mode="demo",
        is_synthetic_demo=True,
        raw_records=raw_records,
        norm_records=norm_records,
        stores=stores,
        exposure_weights=exposure_weights,
        res=res,
        cfg=cfg,
        validation_warnings=[],
        data_source_label="SYNTHETIC_DEV_ONLY demonstration fixture (seed=42)",
    )


def _read_uploaded_bytes(
    raw_bytes: bytes,
    filename: str,
    tmp_dir: Path,
    *,
    max_bytes: int = DEFAULT_MAX_UPLOAD_BYTES,
    max_rows: int = DEFAULT_MAX_ROWS,
) -> list[dict[str, Any]]:
    safe_name = validate_upload_bytes_and_name(raw_bytes, filename, max_bytes=max_bytes)
    target = safe_child_path(tmp_dir, safe_name)
    try:
        target.write_bytes(raw_bytes)
        return read_tabular_file(target, max_bytes=max_bytes, max_rows=max_rows)
    finally:
        if target.exists():
            target.unlink(missing_ok=True)


def load_local_or_uploaded_workspace(
    config_dir: str | Path = "configs",
    model_artifact_path: str | Path = "data/processed/level1_baseline.joblib",
    feedback_path: Optional[str | Path] = None,
    store_master_path: Optional[str | Path] = None,
    feedback_bytes: Optional[bytes] = None,
    feedback_filename: Optional[str] = None,
    store_bytes: Optional[bytes] = None,
    store_filename: Optional[str] = None,
    *,
    model_artifact_bytes: Optional[bytes] = None,
    enforce_trusted_model_root: bool = False,
    enforce_trusted_config_root: bool = False,
    max_upload_bytes: int = DEFAULT_MAX_UPLOAD_BYTES,
    max_rows: int = DEFAULT_MAX_ROWS,
) -> DashboardWorkspace:
    """Validate and process local or uploaded files using frozen Level 1 modules."""
    if model_artifact_bytes is not None:
        raise ValueError(
            "Uploaded model artifacts are strictly rejected for security. "
            "Models must be trusted local `.joblib` assets built and stored outside untrusted uploads."
        )

    cfg_path = resolve_trusted_config_dir(
        config_dir,
        enforce_trusted_root=enforce_trusted_config_root,
    )
    cfg = load_configs(cfg_path)

    artifact_p = resolve_trusted_model_artifact(
        model_artifact_path,
        enforce_trusted_root=enforce_trusted_model_root,
    )
    if not artifact_p.exists():
        raise ModelNotTrainedError(
            f"Required trained Level 1 model artifact was not found at {artifact_p}. "
            "Train a model bundle using labelled data or place a trusted `.joblib` bundle in `data/processed/`."
        )
    bundle = Level1ClassifierBundle.load(artifact_p)

    with tempfile.TemporaryDirectory() as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        if feedback_bytes is not None and feedback_filename:
            fb_rows = _read_uploaded_bytes(
                feedback_bytes,
                feedback_filename,
                tmp_dir,
                max_bytes=max_upload_bytes,
                max_rows=max_rows,
            )
            fb_label = f"Uploaded: {Path(feedback_filename).name}"
        elif feedback_path:
            fb_p = reject_remote_uri(feedback_path)
            fb_rows = read_tabular_file(fb_p, max_bytes=max_upload_bytes, max_rows=max_rows)
            fb_label = f"Local file: {fb_p.name}"
        else:
            raise ValueError("Provide either an uploaded feedback file or a local feedback file path.")

        if store_bytes is not None and store_filename:
            st_rows = _read_uploaded_bytes(
                store_bytes,
                store_filename,
                tmp_dir,
                max_bytes=max_upload_bytes,
                max_rows=max_rows,
            )
            st_label = Path(store_filename).name
        elif store_master_path:
            st_p = reject_remote_uri(store_master_path)
            st_rows = read_tabular_file(st_p, max_bytes=max_upload_bytes, max_rows=max_rows)
            st_label = st_p.name
        else:
            raise ValueError("Provide either an uploaded store master file or a local store master path.")

        warnings: list[str] = []
        warnings.extend(_inspect_missing_columns(fb_rows, _REQUIRED_FEEDBACK_COLS, _OPTIONAL_FEEDBACK_COLS, "feedback"))
        warnings.extend(_inspect_missing_columns(st_rows, _REQUIRED_STORE_COLS, (), "store_master"))

        raw_records = validate_raw_records(fb_rows)
        stores = validate_store_master(st_rows)
        norm_records = normalize_batch(raw_records)

        res = run_level1_pipeline(
            raw_records=raw_records,
            stores=stores,
            cfg=cfg,
            model_bundle=bundle,
            heldout_store_ids=set(),
            output_dir=tmp_dir / "pdf_out",
        )

    exposure_weights = compute_store_exposure_weights(stores, cfg.exposure)
    is_synth = any(is_synthetic_provenance(r.provenance_tag) for r in raw_records)
    logger.info(
        "Processed %s workspace (%d records, %d stores, %d escalations).",
        "SYNTHETIC_DEV_ONLY" if is_synth else "LOCAL",
        len(raw_records),
        len(stores),
        len(res["escalations"]),
    )
    return _workspace_from_pipeline_result(
        mode="local",
        is_synthetic_demo=is_synth,
        raw_records=raw_records,
        norm_records=norm_records,
        stores=stores,
        exposure_weights=exposure_weights,
        res=res,
        cfg=cfg,
        validation_warnings=warnings,
        data_source_label=f"{fb_label} | Store Master: {st_label}",
    )


def generate_region_pdf_bytes(
    workspace: DashboardWorkspace,
    region: str,
    period_end: Optional[datetime] = None,
) -> tuple[bytes, dict[str, Any]]:
    """Reuse frozen regional summary + ReportLab PDF export logic for download."""
    if region not in {s.region for s in workspace.stores}:
        raise ValueError(f"Unknown region {region!r} in active store master.")

    end_ts = period_end or workspace.max_timestamp or datetime(2026, 1, 1)
    # Reuse full summary directly when matching pipeline horizon_end; otherwise recompute with existing helper
    if period_end is None or (workspace.max_timestamp is not None and period_end == workspace.max_timestamp):
        if region in workspace.regional_summaries:
            summary = workspace.regional_summaries[region]
        else:
            summary = build_regional_summary(
                region=region,
                raw_records=workspace.raw_records,
                stores_by_id=workspace.stores_by_id,
                predictions=workspace.predictions,
                dedup_results=workspace.dedup_results,
                escalations=workspace.escalations,
                anomaly_signals=workspace.anomaly_signals,
                horizon_end=end_ts,
                exposure_weights=workspace.exposure_weights,
            )
    else:
        filtered_raw = [r for r in workspace.raw_records if r.timestamp <= end_ts]
        filtered_ids = {r.record_id for r in filtered_raw}
        filtered_preds = [p for p in workspace.predictions if p.record_id in filtered_ids]
        filtered_dedup = [d for d in workspace.dedup_results if d.record_id in filtered_ids]
        filtered_esc = [
            e for e in workspace.escalations
            if any(rid in filtered_ids for rid in e.supporting_record_ids)
        ]
        summary = build_regional_summary(
            region=region,
            raw_records=filtered_raw,
            stores_by_id=workspace.stores_by_id,
            predictions=filtered_preds,
            dedup_results=filtered_dedup,
            escalations=filtered_esc,
            anomaly_signals=workspace.anomaly_signals,
            horizon_end=end_ts,
            exposure_weights=workspace.exposure_weights,
            baseline_validation=workspace.baseline_validation,
        )

    with tempfile.TemporaryDirectory() as tmp_dir:
        safe_reg_slug = safe_filename_token(region, fallback="region")
        pdf_path = safe_child_path(tmp_dir, f"regional_brief_{safe_reg_slug}.pdf")
        export_regional_brief_pdf(summary, pdf_path)
        return pdf_path.read_bytes(), summary
