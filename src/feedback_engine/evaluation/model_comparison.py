"""Reproducible Level 1 (TF-IDF) vs Level 2 (Frozen MuRIL) candidate evaluation harness.

Design principles:
- Strictly separates genuine RT-05 human-reviewed operational annotations from synthetic dev fixtures,
  sentiment datasets, language-ID datasets, and generic customer-support intent corpora.
- Evaluates both candidates on identical records, operational labels, chronological/leave-store-out splits,
  disjoint chronological calibration tails, and comparable hyperparameter tuning budgets.
- Never changes the production default (Level 1 Char/Word TF-IDF + Logistic Regression remains active).
"""

from __future__ import annotations

from collections.abc import Sequence
import csv
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import resource
import sys
import tempfile
import time
from typing import Any, Optional

import joblib
import numpy as np
from sklearn.calibration import CalibratedClassifierCV
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    precision_recall_fscore_support,
    roc_auc_score,
)
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from feedback_engine.annotation import (
    AnnotationRecord,
    load_and_adjudicate_annotations,
    validate_not_sentiment_label,
)
from feedback_engine.config import EngineConfig
from feedback_engine.contracts import NormalizedRecord, RawRecord, SeverityLevel, StoreMasterRecord
from feedback_engine.dedup import deduplicate_exact
from feedback_engine.evaluation.dev_fixtures import build_synthetic_dev_fixture
from feedback_engine.evaluation.metrics import SEVERITY_TO_INT, compute_ece
from feedback_engine.evaluation.splits import ValidationSplits, build_leakage_free_splits
from feedback_engine.features.muril_encoder import (
    DEFAULT_MURIL_CHECKPOINT,
    FrozenMuRILEncoder,
    MuRILDependencyError,
    MuRILLoadError,
)
from feedback_engine.features.tfidf_features import Level1FeaturePipeline
from feedback_engine.ingestion import read_tabular_file, validate_raw_records, validate_store_master
from feedback_engine.logging_utils import set_global_seed
from feedback_engine.normalisation import normalize_batch

EVAL_STATUS_NO_LABELS = "NOT EVALUATED — NO VALID RT-05 LABELS"
EVAL_STATUS_SYNTHETIC_ONLY = (
    "NOT EVALUATED — NO VALID RT-05 LABELS (SYNTHETIC_DEV_ONLY SOFTWARE VALIDATION)"
)
EVAL_STATUS_VALID_RT05 = "EVALUATED_ON_VALIDATED_RT05_ANNOTATIONS"

DISALLOWED_PROVENANCE_PREFIXES = (
    "SYNTHETIC",
    "SENTIMENT",
    "LANGUAGE_ID",
    "LID",
    "SUPPORT_INTENT",
    "GENERIC_INTENT",
)

ANNOTATION_SCHEMA_SPEC: dict[str, Any] = {
    "compatible_handbook": "data/annotations/README_ANNOTATION_HANDBOOK.md",
    "template_path": "data/annotations/annotation_template.csv",
    "required_columns": [
        "record_id",
        "source_channel",
        "store_id",
        "timestamp (in annotations CSV or joined by record_id from raw feedback CSV/Parquet)",
        "raw_text",
        "annotator_1_issue",
        "annotator_1_severity",
        "annotator_1_actionable",
        "annotator_2_issue",
        "annotator_2_severity",
        "annotator_2_actionable",
        "adjudicator_issue",
        "adjudicator_severity",
        "adjudicator_actionable",
        "adjudication_notes",
        "needs_adjudication",
        "provenance_tag",
    ],
    "resolved_flat_csv_alternative": [
        "record_id",
        "source_channel",
        "store_id",
        "timestamp",
        "raw_text",
        "issue_type",
        "severity",
        "actionable",
        "provenance_tag",
    ],
}


def _peak_rss_mb() -> float:
    rss = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    return rss / (1024.0 * 1024.0) if sys.platform == "darwin" else rss / 1024.0


@dataclass(frozen=True)
class ValidatedLabelledDataset:
    """Strictly checked labelled examples ready for leakage-free candidate comparison."""

    stores: list[StoreMasterRecord]
    raw_records: list[RawRecord]
    issue_labels: dict[str, str]
    severity_labels: dict[str, SeverityLevel]
    actionable_labels: dict[str, int]
    is_genuine_rt05: bool
    provenance_summary: dict[str, Any]


def inspect_annotation_readiness(
    cfg: EngineConfig,
    annotations_path: Optional[str | Path] = None,
) -> dict[str, Any]:
    """Inspect repository annotations/manifest to determine whether valid RT-05 ground truth exists."""
    candidate_paths: list[Path] = []
    if annotations_path is not None:
        candidate_paths.append(Path(annotations_path))
    else:
        ann_dir = cfg.root_dir / cfg.eval.get("paths", {}).get("annotations_dir", "data/annotations")
        candidate_paths.extend(sorted(ann_dir.glob("*.csv")))

    valid_issues = {str(x["id"]) for x in cfg.taxonomy.get("issue_types", [])}
    valid_sevs = set(cfg.taxonomy.get("severity_levels", ["LOW", "MEDIUM", "HIGH"]))

    inspected: list[dict[str, Any]] = []
    total_valid_rt05 = 0
    for cpath in candidate_paths:
        if not cpath.exists():
            inspected.append({"path": str(cpath), "exists": False, "valid_rt05_rows": 0})
            continue
        with cpath.open("r", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            cols = set(reader.fieldnames or [])
            rows_raw = list(reader)

        if not rows_raw:
            inspected.append(
                {
                    "path": str(cpath),
                    "exists": True,
                    "columns": sorted(cols),
                    "total_rows": 0,
                    "valid_rt05_rows": 0,
                    "reason": "header_only_or_empty",
                }
            )
            continue

        resolved_count = 0
        rejected_synthetic = 0
        if {"annotator_1_issue", "annotator_2_issue"}.issubset(cols):
            try:
                parsed, _ = load_and_adjudicate_annotations(cpath, valid_issues, valid_sevs)
            except Exception as exc:
                inspected.append(
                    {
                        "path": str(cpath),
                        "exists": True,
                        "total_rows": len(rows_raw),
                        "valid_rt05_rows": 0,
                        "reason": f"validation_error: {exc}",
                    }
                )
                continue
            for rec in parsed:
                ptag = (rec.provenance_tag or "").strip().upper()
                if any(ptag.startswith(pfx) for pfx in DISALLOWED_PROVENANCE_PREFIXES):
                    rejected_synthetic += 1
                    continue
                if rec.resolved_issue and rec.resolved_severity and rec.resolved_actionable in (0, 1) and not rec.needs_adjudication:
                    resolved_count += 1
        elif {"issue_type", "severity", "actionable"}.issubset(cols):
            for row in rows_raw:
                ptag = (row.get("provenance_tag") or "").strip().upper()
                if any(ptag.startswith(pfx) for pfx in DISALLOWED_PROVENANCE_PREFIXES) or not ptag:
                    rejected_synthetic += 1
                    continue
                iss = (row.get("issue_type") or "").strip()
                sev = (row.get("severity") or "").strip().upper()
                act = (row.get("actionable") or "").strip()
                if iss in valid_issues and sev in valid_sevs and act in {"0", "1"}:
                    validate_not_sentiment_label(iss, "issue_type")
                    validate_not_sentiment_label(sev, "severity")
                    resolved_count += 1
        else:
            inspected.append(
                {
                    "path": str(cpath),
                    "exists": True,
                    "total_rows": len(rows_raw),
                    "valid_rt05_rows": 0,
                    "reason": "missing_rt05_operational_label_columns",
                }
            )
            continue

        total_valid_rt05 += resolved_count
        inspected.append(
            {
                "path": str(cpath),
                "exists": True,
                "total_rows": len(rows_raw),
                "valid_rt05_rows": resolved_count,
                "rejected_non_rt05_rows": rejected_synthetic,
            }
        )

    return {
        "has_valid_rt05_labels": total_valid_rt05 > 0,
        "total_valid_rt05_rows": total_valid_rt05,
        "taxonomy_version": str(cfg.taxonomy.get("taxonomy_version", "unknown")),
        "taxonomy_schema_status": str(cfg.taxonomy.get("schema_status", "unknown")),
        "inspected_files": inspected,
        "required_annotation_schema": ANNOTATION_SCHEMA_SPEC,
    }


def load_validated_evaluation_dataset(
    *,
    cfg: EngineConfig,
    annotations_path: str | Path,
    store_master_path: str | Path,
    feedback_path: Optional[str | Path] = None,
    allow_synthetic_for_software_test: bool = False,
) -> ValidatedLabelledDataset:
    """Load real RT-05 dual-annotated or flat resolved CSV with strict metadata & provenance checks."""
    ann_file = Path(annotations_path)
    if not ann_file.exists():
        raise FileNotFoundError(f"Annotation file not found: {ann_file}")
    store_file = Path(store_master_path)
    if not store_file.exists():
        raise FileNotFoundError(f"Store master file not found: {store_file}")

    stores = validate_store_master(read_tabular_file(store_file))
    store_ids = {s.store_id for s in stores}
    valid_issues = {str(x["id"]) for x in cfg.taxonomy.get("issue_types", [])}
    valid_sevs = set(cfg.taxonomy.get("severity_levels", ["LOW", "MEDIUM", "HIGH"]))
    sev_enc = cfg.taxonomy.get("severity_encoding", {})

    raw_by_id: dict[str, RawRecord] = {}
    if feedback_path is not None:
        raw_recs = validate_raw_records(read_tabular_file(feedback_path))
        raw_by_id = {r.record_id: r for r in raw_recs}

    with ann_file.open("r", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        cols = set(reader.fieldnames or [])
        csv_rows = list(reader)

    if not csv_rows:
        raise ValueError(f"{EVAL_STATUS_NO_LABELS}: Annotation file {ann_file} contains 0 labelled rows.")

    parsed_rows: list[tuple[str, str, str, str, str, str, int, str, dict[str, Any]]] = []
    if {"annotator_1_issue", "annotator_2_issue"}.issubset(cols):
        ann_recs, _ = load_and_adjudicate_annotations(ann_file, valid_issues, valid_sevs)
        for rec, orig in zip(ann_recs, csv_rows):
            if rec.needs_adjudication or not rec.resolved_issue or not rec.resolved_severity or rec.resolved_actionable is None:
                continue
            parsed_rows.append(
                (
                    rec.record_id,
                    rec.source_channel,
                    rec.store_id,
                    rec.raw_text,
                    rec.resolved_issue,
                    rec.resolved_severity,
                    int(rec.resolved_actionable),
                    rec.provenance_tag,
                    orig,
                )
            )
    elif {"issue_type", "severity", "actionable"}.issubset(cols):
        for orig in csv_rows:
            iss = (orig.get("issue_type") or "").strip()
            sev_raw = (orig.get("severity") or "").strip()
            act_raw = (orig.get("actionable") or "").strip()
            validate_not_sentiment_label(iss, "issue_type")
            validate_not_sentiment_label(sev_raw, "severity")
            if iss not in valid_issues:
                raise ValueError(f"Unknown taxonomy issue_type {iss!r} in {ann_file}.")
            sev_norm = sev_enc.get(sev_raw.lower(), sev_raw.upper())
            if sev_norm not in valid_sevs:
                raise ValueError(f"Invalid severity {sev_raw!r} in {ann_file}.")
            if act_raw not in {"0", "1"}:
                raise ValueError(f"Invalid actionable label {act_raw!r}; expected 0 or 1.")
            parsed_rows.append(
                (
                    str(orig["record_id"]),
                    str(orig["source_channel"]),
                    str(orig["store_id"]),
                    str(orig["raw_text"]),
                    iss,
                    sev_norm,
                    int(act_raw),
                    str(orig.get("provenance_tag") or "").strip(),
                    orig,
                )
            )
    else:
        raise ValueError(
            f"{EVAL_STATUS_NO_LABELS}: {ann_file} lacks valid dual-review (`annotator_1_*`) or "
            "resolved operational (`issue_type`, `severity`, `actionable`) columns."
        )

    if not parsed_rows:
        raise ValueError(
            f"{EVAL_STATUS_NO_LABELS}: No adjudicated/resolved RT-05 annotations available in {ann_file}."
        )

    records_out: list[RawRecord] = []
    issue_map: dict[str, str] = {}
    sev_map: dict[str, SeverityLevel] = {}
    act_map: dict[str, int] = {}
    provenance_tags: set[str] = set()

    for rid, ch, sid, text, iss, sev, act, ptag, orig in parsed_rows:
        ptag_upper = ptag.upper()
        if not ptag_upper:
            raise ValueError(f"Record {rid!r} missing required provenance_tag.")
        is_disallowed = any(ptag_upper.startswith(pfx) for pfx in DISALLOWED_PROVENANCE_PREFIXES)
        if is_disallowed and not allow_synthetic_for_software_test:
            raise ValueError(
                f"{EVAL_STATUS_NO_LABELS}: Record {rid!r} carries non-RT05/synthetic provenance "
                f"{ptag!r}. Sentiment/LID/synthetic records cannot be treated as real RT-05 ground truth."
            )
        if sid not in store_ids:
            raise ValueError(f"Annotated record {rid!r} references store_id={sid!r} missing from store_master.")

        if rid in raw_by_id:
            raw_rec = raw_by_id[rid]
        else:
            ts_str = (orig.get("timestamp") or "").strip()
            if not ts_str:
                raise ValueError(
                    f"Annotated record {rid!r} lacks `timestamp` and no matching record was provided via --feedback-file. "
                    "Timestamps are required for leakage-free chronological splitting."
                )
            raw_rec = RawRecord(
                record_id=rid,
                source_channel=ch,
                store_id=sid,
                timestamp=datetime.fromisoformat(ts_str.replace("Z", "+00:00")),
                raw_text=text,
                provenance_tag=ptag,
            )

        records_out.append(raw_rec)
        issue_map[rid] = iss
        sev_map[rid] = SeverityLevel(sev)
        act_map[rid] = int(act)
        provenance_tags.add(ptag)

    return ValidatedLabelledDataset(
        stores=stores,
        raw_records=records_out,
        issue_labels=issue_map,
        severity_labels=sev_map,
        actionable_labels=act_map,
        is_genuine_rt05=not any(any(t.upper().startswith(p) for p in DISALLOWED_PROVENANCE_PREFIXES) for t in provenance_tags),
        provenance_summary={
            "n_records": len(records_out),
            "n_stores": len(stores),
            "distinct_stores_in_labels": len({r.store_id for r in records_out}),
            "provenance_tags": sorted(provenance_tags),
            "annotations_path": str(ann_file),
            "feedback_path": str(feedback_path) if feedback_path else None,
        },
    )


def build_synthetic_software_test_dataset() -> ValidatedLabelledDataset:
    """Build deterministic SYNTHETIC_DEV_ONLY dataset strictly for functional pipeline testing."""
    stores, raw_records, labels = build_synthetic_dev_fixture(seed=42)
    issue_map = {x["record_id"]: str(x["issue_type"]) for x in labels}
    sev_map = {x["record_id"]: SeverityLevel(str(x["severity"]).upper()) for x in labels}
    act_map = {x["record_id"]: int(x["actionable"]) for x in labels}
    return ValidatedLabelledDataset(
        stores=stores,
        raw_records=raw_records,
        issue_labels=issue_map,
        severity_labels=sev_map,
        actionable_labels=act_map,
        is_genuine_rt05=False,
        provenance_summary={
            "n_records": len(raw_records),
            "n_stores": len(stores),
            "distinct_stores_in_labels": len({r.store_id for r in raw_records}),
            "provenance_tags": ["SYNTHETIC_DEV_ONLY"],
            "warning": "SYNTHETIC_DEV_ONLY fixture for software validation only — NOT real RT-05 ground truth.",
        },
    )


class FrozenMuRILClassifierBundle:
    """Experimental Level 2 three-head Logistic Regression stack over frozen MuRIL + metadata."""

    def __init__(
        self,
        model_cfg: dict[str, Any],
        *,
        encoder: Optional[FrozenMuRILEncoder] = None,
        local_files_only: bool = False,
        C_value: float = 2.0,
        model_version: str = "level2-muril-logreg-v1",
    ) -> None:
        self.model_cfg = dict(model_cfg)
        self.model_cfg.setdefault("level1_baseline", {})
        self.seed = int(model_cfg.get("random_seed", 42))
        self.C_value = float(C_value)
        self.model_version = model_version
        self.encoder = encoder or FrozenMuRILEncoder.from_config(
            model_cfg, require_enabled=False, local_files_only=local_files_only
        )
        self.channel_enc = OneHotEncoder(handle_unknown="ignore", sparse_output=False)
        self.scaler = StandardScaler()
        self.issue_head: Any = None
        self.severity_head: Any = None
        self.action_head: Any = None
        self.calibration_notes: dict[str, str] = {}
        self.chronological_split_info: dict[str, Any] = {}
        self.feature_provenance = self.encoder.feature_provenance
        self._is_fitted = False

    def _build_features(
        self,
        norm_records: list[NormalizedRecord],
        raw_records: list[RawRecord],
        *,
        fit_transforms: bool,
        precomputed_embeddings: Optional[dict[str, np.ndarray]] = None,
    ) -> np.ndarray:
        raw_by_id = {r.record_id: r for r in raw_records}
        if precomputed_embeddings is not None:
            emb = np.vstack(
                [precomputed_embeddings[r.record_id] for r in raw_records]
            ).astype(np.float64)
        else:
            texts = [r.raw_text for r in raw_records]
            emb = self.encoder.encode(texts).astype(np.float64)

        channels = [[r.source_channel.value] for r in raw_records]
        if fit_transforms:
            x_chan = self.channel_enc.fit_transform(channels)
        else:
            x_chan = self.channel_enc.transform(channels)

        meta_rows = []
        for n in norm_records:
            raw = raw_by_id[n.record_id]
            has_rating = 1.0 if raw.rating is not None else 0.0
            rating_val = float(raw.rating) / 5.0 if raw.rating is not None else 0.0
            meta_rows.append(
                [
                    rating_val,
                    has_rating,
                    min(n.char_length, 500) / 500.0,
                    min(n.token_length, 100) / 100.0,
                    1.0 if n.has_numeric_unit else 0.0,
                    1.0 if n.is_truncated else 0.0,
                    min(len(n.asset_entities), 5) / 5.0,
                ]
            )
        x_num = np.asarray(meta_rows, dtype=np.float64)
        x_combined = np.hstack([emb, x_chan, x_num])
        return self.scaler.fit_transform(x_combined) if fit_transforms else self.scaler.transform(x_combined)

    def fit(
        self,
        norm_records: list[NormalizedRecord],
        raw_records: list[RawRecord],
        issue_labels: list[str],
        severity_labels: list[str],
        actionable_labels: list[int],
        *,
        precomputed_embeddings: Optional[dict[str, np.ndarray]] = None,
    ) -> None:
        n = len(raw_records)
        order = sorted(range(n), key=lambda i: (raw_records[i].timestamp, raw_records[i].record_id))
        ord_norm = [norm_records[i] for i in order]
        ord_raw = [raw_records[i] for i in order]
        ord_iss = [str(issue_labels[i]) for i in order]
        ord_sev = [str(severity_labels[i]).upper() for i in order]
        ord_act = [int(actionable_labels[i]) for i in order]

        cal_frac = float(
            self.model_cfg.get("level1_baseline", {}).get("calibration", {}).get("calibration_fraction", 0.20)
        )
        cal_frac = min(max(cal_frac, 0.10), 0.40)

        # Extract MuRIL features BEFORE importing classifier.py (which imports lightgbm / Homebrew libomp).
        x_base = self._build_features(
            ord_norm[: max(1, int(round(n * (1.0 - cal_frac))))] if n >= 4 else ord_norm,
            ord_raw[: max(1, int(round(n * (1.0 - cal_frac))))] if n >= 4 else ord_raw,
            fit_transforms=True,
            precomputed_embeddings=precomputed_embeddings,
        )
        from feedback_engine.models.classifier import _choose_chronological_cut, _fit_calibrated_head

        cut = _choose_chronological_cut(n, cal_frac, [ord_iss, ord_sev, ord_act]) if n >= 4 else n
        if cut != len(x_base):
            x_base = self._build_features(
                ord_norm[:cut],
                ord_raw[:cut],
                fit_transforms=True,
                precomputed_embeddings=precomputed_embeddings,
            )
        if cut < n:
            x_cal = self._build_features(
                ord_norm[cut:],
                ord_raw[cut:],
                fit_transforms=False,
                precomputed_embeddings=precomputed_embeddings,
            )
            x_stack = np.vstack([x_base, x_cal])
        else:
            x_stack = x_base

        tuned_cfg = {
            **self.model_cfg,
            "level1_baseline": {
                **self.model_cfg.get("level1_baseline", {}),
                "classifier_type": "logistic_regression",
                "logistic_regression": {
                    **self.model_cfg.get("level1_baseline", {}).get("logistic_regression", {}),
                    "C": self.C_value,
                },
            },
        }
        self.issue_head, c_iss = _fit_calibrated_head(x_stack, np.asarray(ord_iss), cut, tuned_cfg, self.seed)
        self.severity_head, c_sev = _fit_calibrated_head(x_stack, np.asarray(ord_sev), cut, tuned_cfg, self.seed)
        self.action_head, c_act = _fit_calibrated_head(
            x_stack, np.asarray(ord_act, dtype=np.int64), cut, tuned_cfg, self.seed
        )
        self.calibration_notes = {"issue_head": c_iss, "severity_head": c_sev, "action_head": c_act}
        self.chronological_split_info = {"n_total": n, "n_base": cut, "n_cal": n - cut}
        self._is_fitted = True

    def predict_proba_bundle(
        self,
        norm_records: list[NormalizedRecord],
        raw_records: list[RawRecord],
        *,
        precomputed_embeddings: Optional[dict[str, np.ndarray]] = None,
    ) -> tuple[np.ndarray, list[str], np.ndarray, list[str], np.ndarray, list[int]]:
        if not self._is_fitted:
            raise RuntimeError("FrozenMuRILClassifierBundle must be fitted before prediction.")
        x_mat = self._build_features(
            norm_records,
            raw_records,
            fit_transforms=False,
            precomputed_embeddings=precomputed_embeddings,
        )
        return (
            self.issue_head.predict_proba(x_mat),
            [str(c) for c in self.issue_head.classes_],
            self.severity_head.predict_proba(x_mat),
            [str(c) for c in self.severity_head.classes_],
            self.action_head.predict_proba(x_mat),
            [int(c) for c in self.action_head.classes_],
        )


def _compute_bootstrap_ci(
    y_true: Sequence[Any],
    y_pred_or_prob: Sequence[Any],
    metric_fn: Any,
    *,
    n_bootstrap: int = 400,
    seed: int = 42,
) -> Optional[list[float]]:
    n = len(y_true)
    if n < 20:
        return None
    rng = np.random.default_rng(seed)
    vals: list[float] = []
    yt_arr = np.asarray(y_true)
    yp_arr = np.asarray(y_pred_or_prob)
    for _ in range(n_bootstrap):
        idx = rng.integers(0, n, size=n)
        try:
            v = float(metric_fn(yt_arr[idx], yp_arr[idx]))
            if np.isfinite(v):
                vals.append(v)
        except Exception:
            continue
    if len(vals) < max(20, n_bootstrap // 4):
        return None
    return [round(float(np.percentile(vals, 2.5)), 4), round(float(np.percentile(vals, 97.5)), 4)]


def compute_detailed_candidate_metrics(
    *,
    true_issues: list[str],
    pred_issues: list[str],
    true_severities: list[SeverityLevel],
    pred_severities: list[SeverityLevel],
    true_actionable: list[int],
    actionability_probs: list[float],
    actionability_threshold: float,
    all_issue_labels: list[str],
    n_bootstrap: int = 400,
    seed: int = 42,
) -> dict[str, Any]:
    """Compute complete RT-05 metrics (per-category PR/F1, severity recall, calibration, CIs)."""
    n = len(true_issues)
    if n == 0:
        return {"n_samples": 0, "status": "EMPTY_SPLIT"}

    issue_labels_present = sorted(set(true_issues) | set(pred_issues))
    all_labels = sorted(set(all_issue_labels) | set(issue_labels_present))
    issue_macro = float(f1_score(true_issues, pred_issues, average="macro", zero_division=0))
    issue_weighted = float(f1_score(true_issues, pred_issues, average="weighted", zero_division=0))
    p_arr, r_arr, f1_arr, sup_arr = precision_recall_fscore_support(
        true_issues, pred_issues, labels=all_labels, zero_division=0
    )
    per_category = {
        lbl: {
            "precision": round(float(p_arr[idx]), 4),
            "recall": round(float(r_arr[idx]), 4),
            "f1": round(float(f1_arr[idx]), 4),
            "support": int(sup_arr[idx]),
        }
        for idx, lbl in enumerate(all_labels)
    }
    cm = confusion_matrix(true_issues, pred_issues, labels=all_labels).tolist()

    true_sevs_str = [s.value for s in true_severities]
    pred_sevs_str = [s.value for s in pred_severities]
    sev_labels = ["LOW", "MEDIUM", "HIGH"]
    sev_macro = float(f1_score(true_sevs_str, pred_sevs_str, average="macro", zero_division=0))
    sev_mae = float(
        np.mean(
            np.abs(
                np.asarray([SEVERITY_TO_INT[s] for s in true_severities])
                - np.asarray([SEVERITY_TO_INT[s] for s in pred_severities])
            )
        )
    )
    sp, sr, sf1, ssup = precision_recall_fscore_support(
        true_sevs_str, pred_sevs_str, labels=sev_labels, zero_division=0
    )
    sev_per_class = {
        lbl: {
            "precision": round(float(sp[idx]), 4),
            "recall": round(float(sr[idx]), 4),
            "f1": round(float(sf1[idx]), 4),
            "support": int(ssup[idx]),
        }
        for idx, lbl in enumerate(sev_labels)
    }
    high_sev_recall = sev_per_class["HIGH"]["recall"]

    yt_act = np.asarray(true_actionable, dtype=np.int64)
    yp_prob = np.clip(np.asarray(actionability_probs, dtype=np.float64), 0.0, 1.0)
    yp_bin = (yp_prob >= actionability_threshold).astype(np.int64)
    has_both_classes = len(set(true_actionable)) > 1
    pr_auc = float(average_precision_score(yt_act, yp_prob)) if has_both_classes else None
    roc_auc = float(roc_auc_score(yt_act, yp_prob)) if has_both_classes else None
    brier = float(brier_score_loss(yt_act, yp_prob))
    ece = compute_ece(true_actionable, yp_prob.tolist(), n_bins=10)
    act_p, act_r, act_f1, _ = precision_recall_fscore_support(
        yt_act, yp_bin, average="binary", zero_division=0
    )

    ci_issue = _compute_bootstrap_ci(
        true_issues,
        pred_issues,
        lambda yt, yp: f1_score(yt, yp, average="macro", zero_division=0),
        n_bootstrap=n_bootstrap,
        seed=seed,
    )
    ci_sev = _compute_bootstrap_ci(
        true_sevs_str,
        pred_sevs_str,
        lambda yt, yp: f1_score(yt, yp, average="macro", zero_division=0),
        n_bootstrap=n_bootstrap,
        seed=seed,
    )
    ci_high_sev = _compute_bootstrap_ci(
        [1 if s == "HIGH" else 0 for s in true_sevs_str],
        [1 if s == "HIGH" else 0 for s in pred_sevs_str],
        lambda yt, yp: precision_recall_fscore_support(yt, yp, labels=[1], zero_division=0)[1][0]
        if np.any(yt == 1)
        else float("nan"),
        n_bootstrap=n_bootstrap,
        seed=seed,
    )
    ci_pr_auc = (
        _compute_bootstrap_ci(
            yt_act,
            yp_prob,
            lambda yt, yp: average_precision_score(yt, yp) if len(set(yt.tolist())) > 1 else float("nan"),
            n_bootstrap=n_bootstrap,
            seed=seed,
        )
        if has_both_classes
        else None
    )

    return {
        "n_samples": n,
        "issue_classification": {
            "macro_f1": round(issue_macro, 4),
            "macro_f1_ci95": ci_issue,
            "weighted_f1": round(issue_weighted, 4),
            "per_category": per_category,
            "confusion_matrix": {"labels": all_labels, "matrix": cm},
        },
        "severity": {
            "macro_f1": round(sev_macro, 4),
            "macro_f1_ci95": ci_sev,
            "ordinal_mae": round(sev_mae, 4),
            "high_severity_recall": high_sev_recall,
            "high_severity_recall_ci95": ci_high_sev,
            "per_class": sev_per_class,
        },
        "actionability": {
            "operating_threshold": float(actionability_threshold),
            "pr_auc": round(pr_auc, 4) if pr_auc is not None else None,
            "pr_auc_ci95": ci_pr_auc,
            "roc_auc": round(roc_auc, 4) if roc_auc is not None else None,
            "brier_score": round(brier, 4),
            "ece": round(ece, 4),
            "precision_at_threshold": round(float(act_p), 4),
            "recall_at_threshold": round(float(act_r), 4),
            "f1_at_threshold": round(float(act_f1), 4),
            "support_positive": int(yt_act.sum()),
            "support_total": n,
        },
    }


def _evaluate_predictions_split(
    *,
    raw_split: list[RawRecord],
    norm_split: list[NormalizedRecord],
    issue_labels: dict[str, str],
    severity_labels: dict[str, SeverityLevel],
    actionable_labels: dict[str, int],
    predict_fn: Any,
    actionability_threshold: float,
    all_issue_labels: list[str],
) -> tuple[dict[str, Any], dict[str, Any]]:
    t0 = time.perf_counter()
    issue_probs, issue_cls, sev_probs, sev_cls, act_probs, act_cls = predict_fn(norm_split, raw_split)
    elapsed = max(time.perf_counter() - t0, 1e-6)

    pos_col = act_cls.index(1) if 1 in act_cls else -1
    pred_issues = [str(issue_cls[int(np.argmax(issue_probs[i]))]) for i in range(len(raw_split))]
    pred_sevs = [SeverityLevel(str(sev_cls[int(np.argmax(sev_probs[i]))]).upper()) for i in range(len(raw_split))]
    pred_act_probs = [
        float(np.clip(act_probs[i, pos_col], 0.0, 1.0)) if pos_col >= 0 else 0.0
        for i in range(len(raw_split))
    ]

    metrics = compute_detailed_candidate_metrics(
        true_issues=[issue_labels[r.record_id] for r in raw_split],
        pred_issues=pred_issues,
        true_severities=[severity_labels[r.record_id] for r in raw_split],
        pred_severities=pred_sevs,
        true_actionable=[actionable_labels[r.record_id] for r in raw_split],
        actionability_probs=pred_act_probs,
        actionability_threshold=actionability_threshold,
        all_issue_labels=all_issue_labels,
    )
    eff = {
        "n_records": len(raw_split),
        "inference_seconds": round(float(elapsed), 4),
        "ms_per_record": round(float((elapsed / max(len(raw_split), 1)) * 1000.0), 3),
        "records_per_second": round(float(len(raw_split) / elapsed), 2),
        "peak_rss_mb": round(_peak_rss_mb(), 2),
    }
    return metrics, eff


def _select_best_c(
    fit_fn: Any,
    predict_fn_builder: Any,
    val_raw: list[RawRecord],
    val_norm: list[NormalizedRecord],
    issue_labels: dict[str, str],
    c_grid: Sequence[float],
) -> tuple[float, list[dict[str, Any]]]:
    if len(val_raw) < 4:
        return float(c_grid[0]), [{"C": float(c_grid[0]), "status": "default_insufficient_val_split"}]

    trace: list[dict[str, Any]] = []
    best_c = float(c_grid[0])
    best_score = -1.0
    val_true = [issue_labels[r.record_id] for r in val_raw]
    for cand_c in c_grid:
        model_obj = fit_fn(float(cand_c))
        issue_probs, issue_cls, _, _, _, _ = predict_fn_builder(model_obj, val_norm, val_raw)
        val_pred = [str(issue_cls[int(np.argmax(issue_probs[i]))]) for i in range(len(val_raw))]
        score = float(f1_score(val_true, val_pred, average="macro", zero_division=0))
        trace.append({"C": float(cand_c), "val_issue_macro_f1": round(score, 4)})
        if score > best_score:
            best_score = score
            best_c = float(cand_c)
    return best_c, trace


def recommend_model_decision(
    *,
    is_genuine_rt05: bool,
    tfidf_report: dict[str, Any],
    muril_report: dict[str, Any],
    min_practical_rps: float = 250.0,
) -> dict[str, Any]:
    """Evidence-based candidate promotion gate (never claims quality on synthetic/missing labels)."""
    if not is_genuine_rt05:
        return {
            "recommendation": "RETAIN_TFIDF_BASELINE",
            "evaluation_status": EVAL_STATUS_NO_LABELS,
            "production_default_changed": False,
            "muril_status": "EXPERIMENTAL_CANDIDATE_ONLY",
            "rationale": [
                "No genuine human-reviewed RT-05 operational labels are available yet.",
                "TF-IDF + Logistic Regression remains the production default.",
                "Do not promote or deprecate classifiers based on SYNTHETIC_DEV_ONLY fixtures or throughput benchmarks alone.",
            ],
        }

    if muril_report.get("status") != "COMPLETED":
        return {
            "recommendation": "RETAIN_TFIDF_BASELINE",
            "evaluation_status": EVAL_STATUS_VALID_RT05,
            "production_default_changed": False,
            "muril_status": f"UNAVAILABLE ({muril_report.get('status')})",
            "rationale": [
                f"MuRIL evaluation did not complete cleanly: {muril_report.get('reason')}.",
                "TF-IDF baseline remains default.",
            ],
        }

    t_chrono = tfidf_report["splits"]["chronological_test"]
    m_chrono = muril_report["splits"]["chronological_test"]

    t_f1 = t_chrono["issue_classification"]["macro_f1"]
    m_f1 = m_chrono["issue_classification"]["macro_f1"]
    t_sev = t_chrono["severity"]["high_severity_recall"]
    m_sev = m_chrono["severity"]["high_severity_recall"]
    t_brier = t_chrono["actionability"]["brier_score"]
    m_brier = m_chrono["actionability"]["brier_score"]
    m_ece = m_chrono["actionability"]["ece"]
    m_rps = float(muril_report["efficiency"]["chronological_test"]["records_per_second"])

    improves_issue = m_f1 >= t_f1 + 0.02
    preserves_high_sev = m_sev >= t_sev - 1e-6
    cal_ok = (m_brier <= t_brier + 0.02) and (m_ece <= 0.15)
    throughput_ok = m_rps >= min_practical_rps

    checks = {
        "improves_issue_macro_f1": improves_issue,
        "preserves_high_severity_recall": preserves_high_sev,
        "calibration_acceptable": cal_ok,
        "practical_cpu_throughput": throughput_ok,
        "issue_macro_f1_delta": round(m_f1 - t_f1, 4),
        "high_severity_recall_delta": round(m_sev - t_sev, 4),
        "actionability_brier_delta": round(m_brier - t_brier, 4),
        "muril_test_rps": m_rps,
    }

    if improves_issue and preserves_high_sev and cal_ok and throughput_ok:
        rec = "ELIGIBLE_FOR_CONTROLLED_MURIL_INTEGRATION"
        notes = ["All RT-05 quality, safety-recall, calibration, and CPU throughput criteria passed on chronological test."]
    elif improves_issue and preserves_high_sev and cal_ok and not throughput_ok:
        rec = "CONTINUE_MURIL_EXPERIMENTATION"
        notes = [
            f"MuRIL shows quality gains (+{m_f1 - t_f1:.3f} macro-F1) with preserved high-severity recall, "
            f"but measured inference throughput ({m_rps:.1f} rec/s) is below {min_practical_rps:.1f} rec/s for bulk scoring.",
        ]
    else:
        rec = "RETAIN_TFIDF_BASELINE"
        notes = [
            "MuRIL did not simultaneously improve issue macro-F1, preserve high-severity recall, and maintain acceptable calibration."
        ]

    return {
        "recommendation": rec,
        "evaluation_status": EVAL_STATUS_VALID_RT05,
        "production_default_changed": False,
        "checks": checks,
        "rationale": notes,
    }


def run_candidate_comparison(
    dataset: ValidatedLabelledDataset,
    cfg: EngineConfig,
    *,
    c_grid: Sequence[float] = (0.5, 2.0, 8.0),
    muril_encoder: Optional[FrozenMuRILEncoder] = None,
    run_muril: bool = True,
    local_files_only: bool = True,
) -> dict[str, Any]:
    """Compare TF-IDF baseline vs frozen MuRIL cleanly on identical leakage-free splits."""
    set_global_seed(int(cfg.model.get("random_seed", 42)))
    raw_records = dataset.raw_records
    stores = dataset.stores
    all_issue_labels = sorted({str(x["id"]) for x in cfg.taxonomy.get("issue_types", [])})
    tau_act = float(cfg.stats.get("escalation_gates", {}).get("actionability_threshold_tau", 0.65))

    norm_records = normalize_batch(raw_records)
    dedup_results = deduplicate_exact(raw_records, norm_records)
    splits: ValidationSplits = build_leakage_free_splits(
        raw_records=raw_records,
        dedup_results=dedup_results,
        stores=stores,
        chrono_train_frac=float(cfg.eval.get("splits", {}).get("chronological_train_fraction", 0.70)),
        chrono_val_frac=float(cfg.eval.get("splits", {}).get("chronological_val_fraction", 0.15)),
        leave_store_out_frac=float(cfg.eval.get("splits", {}).get("leave_store_out_fraction", 0.20)),
        seed=int(cfg.eval.get("random_seed", 42)),
    )

    raw_by_id = {r.record_id: r for r in raw_records}
    norm_by_id = {n.record_id: n for n in norm_records}

    def _slice(ids: list[str]) -> tuple[list[RawRecord], list[NormalizedRecord]]:
        return [raw_by_id[i] for i in ids], [norm_by_id[i] for i in ids]

    tr_raw, tr_norm = _slice(splits.chrono_train_ids)
    val_raw, val_norm = _slice(splits.chrono_val_ids)
    te_raw, te_norm = _slice(splits.chrono_test_ids)
    ho_raw, ho_norm = _slice(splits.heldout_test_ids)

    if not tr_raw or not te_raw:
        raise ValueError("Dataset must yield non-empty chronological train and test partitions.")

    tr_id_set = {r.record_id for r in tr_raw}
    val_id_set = {r.record_id for r in val_raw}
    te_id_set = {r.record_id for r in te_raw}
    ho_id_set = {r.record_id for r in ho_raw}
    seen_stores_in_splits = {r.store_id for r in (tr_raw + val_raw + te_raw)}
    split_leakage_checks = {
        "train_val_disjoint": tr_id_set.isdisjoint(val_id_set),
        "train_test_disjoint": tr_id_set.isdisjoint(te_id_set),
        "val_test_disjoint": val_id_set.isdisjoint(te_id_set),
        "heldout_store_disjoint_from_seen_splits": splits.heldout_store_ids.isdisjoint(seen_stores_in_splits),
        "heldout_test_disjoint_from_train_val": ho_id_set.isdisjoint(tr_id_set | val_id_set),
    }
    if not all(split_leakage_checks.values()):
        raise AssertionError(f"Split leakage check failed: {split_leakage_checks}")

    tr_iss = [dataset.issue_labels[r.record_id] for r in tr_raw]
    tr_sev = [dataset.severity_labels[r.record_id].value for r in tr_raw]
    tr_act = [dataset.actionable_labels[r.record_id] for r in tr_raw]

    # --- Initialize and run Candidate 2 (Frozen MuRIL) FIRST if enabled so torch initializes
    # its OpenMP runtime before classifier.py loads lightgbm on macOS arm64. ---
    muril_report: dict[str, Any]
    if not run_muril:
        muril_report = {
            "model_id": "level2_frozen_muril_logreg",
            "is_production_default": False,
            "status": "SKIPPED_BY_FLAG",
            "reason": "--skip-muril specified",
        }
    else:
        try:
            active_enc = muril_encoder or FrozenMuRILEncoder.from_config(
                cfg.model, require_enabled=False, local_files_only=local_files_only
            )
            active_enc.load()

            # Precompute frozen embeddings for train+val once for fair fast C-grid tuning;
            # final test evaluation calls predict_proba_bundle end-to-end without precomputed cache.
            t_tr_emb0 = time.perf_counter()
            tr_embs_arr = active_enc.encode([r.raw_text for r in tr_raw])
            tr_emb_sec = time.perf_counter() - t_tr_emb0
            val_embs_arr = (
                active_enc.encode([r.raw_text for r in val_raw])
                if val_raw
                else np.empty((0, active_enc.embedding_dim), dtype=np.float32)
            )
            precomp_train_val = {
                **{r.record_id: tr_embs_arr[i] for i, r in enumerate(tr_raw)},
                **{r.record_id: val_embs_arr[i] for i, r in enumerate(val_raw)},
            }

            def _fit_muril(c_val: float) -> FrozenMuRILClassifierBundle:
                mdl = FrozenMuRILClassifierBundle(cfg.model, encoder=active_enc, C_value=c_val)
                mdl.fit(tr_norm, tr_raw, tr_iss, tr_sev, tr_act, precomputed_embeddings=precomp_train_val)
                return mdl

            def _pred_muril_tune(mdl: FrozenMuRILClassifierBundle, n_sub: list[NormalizedRecord], r_sub: list[RawRecord]):
                return mdl.predict_proba_bundle(n_sub, r_sub, precomputed_embeddings=precomp_train_val)

            def _pred_muril_e2e(mdl: FrozenMuRILClassifierBundle, n_sub: list[NormalizedRecord], r_sub: list[RawRecord]):
                return mdl.predict_proba_bundle(n_sub, r_sub)

            best_c_muril, trace_muril = _select_best_c(
                _fit_muril, _pred_muril_tune, val_raw, val_norm, dataset.issue_labels, c_grid
            )
            t_m_tr0 = time.perf_counter()
            muril_bundle = _fit_muril(best_c_muril)
            muril_heads_train_sec = time.perf_counter() - t_m_tr0
            muril_train_sec = tr_emb_sec + muril_heads_train_sec

            with tempfile.TemporaryDirectory() as tmpd:
                m_path = Path(tmpd) / "muril_heads_only.joblib"
                joblib.dump(
                    {
                        "issue_head": muril_bundle.issue_head,
                        "severity_head": muril_bundle.severity_head,
                        "action_head": muril_bundle.action_head,
                        "scaler": muril_bundle.scaler,
                        "channel_enc": muril_bundle.channel_enc,
                    },
                    m_path,
                )
                muril_heads_bytes = m_path.stat().st_size

            muril_chrono_m, muril_chrono_eff = _evaluate_predictions_split(
                raw_split=te_raw,
                norm_split=te_norm,
                issue_labels=dataset.issue_labels,
                severity_labels=dataset.severity_labels,
                actionable_labels=dataset.actionable_labels,
                predict_fn=lambda n_s, r_s: _pred_muril_e2e(muril_bundle, n_s, r_s),
                actionability_threshold=tau_act,
                all_issue_labels=all_issue_labels,
            )
            muril_ho_m, muril_ho_eff = (
                _evaluate_predictions_split(
                    raw_split=ho_raw,
                    norm_split=ho_norm,
                    issue_labels=dataset.issue_labels,
                    severity_labels=dataset.severity_labels,
                    actionable_labels=dataset.actionable_labels,
                    predict_fn=lambda n_s, r_s: _pred_muril_e2e(muril_bundle, n_s, r_s),
                    actionability_threshold=tau_act,
                    all_issue_labels=all_issue_labels,
                )
                if ho_raw
                else ({"n_samples": 0, "status": "INSUFFICIENT_STORES_OR_EMPTY"}, None)
            )

            muril_report = {
                "model_id": "level2_frozen_muril_logreg",
                "is_production_default": False,
                "checkpoint": active_enc.checkpoint,
                "feature_provenance": active_enc.feature_provenance,
                "status": "COMPLETED",
                "best_C": best_c_muril,
                "tuning_trace": trace_muril,
                "calibration_notes": muril_bundle.calibration_notes,
                "chronological_calibration_split": muril_bundle.chronological_split_info,
                "efficiency": {
                    "train_seconds": round(float(muril_train_sec), 4),
                    "serialized_classifier_heads_bytes": int(muril_heads_bytes),
                    "external_backbone_cache_note": f"Excludes pretrained HF cache weights for {active_enc.checkpoint}",
                    "chronological_test": muril_chrono_eff,
                    "leave_store_out_test": muril_ho_eff,
                },
                "splits": {
                    "chronological_test": muril_chrono_m,
                    "leave_store_out_test": muril_ho_m,
                },
            }
            if muril_encoder is None:
                active_enc.unload()
        except (MuRILDependencyError, MuRILLoadError, RuntimeError) as exc:
            muril_report = {
                "model_id": "level2_frozen_muril_logreg",
                "is_production_default": False,
                "checkpoint": DEFAULT_MURIL_CHECKPOINT,
                "status": "UNAVAILABLE",
                "reason": f"{type(exc).__name__}: {exc}",
            }

    # --- Candidate 1: TF-IDF + Logistic Regression (Level 1 Production Default) ---
    from feedback_engine.models.classifier import Level1ClassifierBundle

    def _fit_tfidf(c_val: float) -> Level1ClassifierBundle:
        tuned_cfg = {
            **cfg.model,
            "level1_baseline": {
                **cfg.model.get("level1_baseline", {}),
                "classifier_type": "logistic_regression",
                "logistic_regression": {
                    **cfg.model.get("level1_baseline", {}).get("logistic_regression", {}),
                    "C": c_val,
                },
            },
        }
        bundle = Level1ClassifierBundle(tuned_cfg, model_version="level1-char-tfidf-v1")
        bundle.fit(tr_norm, tr_raw, tr_iss, tr_sev, tr_act, heldout_store_ids=splits.heldout_store_ids)
        return bundle

    def _pred_tfidf(bundle: Level1ClassifierBundle, n_sub: list[NormalizedRecord], r_sub: list[RawRecord]):
        x_mat = bundle.feature_pipeline.transform(n_sub, r_sub)
        return (
            bundle.issue_head.predict_proba(x_mat),
            [str(c) for c in bundle.issue_head.classes_],
            bundle.severity_head.predict_proba(x_mat),
            [str(c) for c in bundle.severity_head.classes_],
            bundle.action_head.predict_proba(x_mat),
            [int(c) for c in bundle.action_head.classes_],
        )

    best_c_tfidf, trace_tfidf = _select_best_c(_fit_tfidf, _pred_tfidf, val_raw, val_norm, dataset.issue_labels, c_grid)
    t_tr0 = time.perf_counter()
    tfidf_bundle = _fit_tfidf(best_c_tfidf)
    tfidf_train_sec = time.perf_counter() - t_tr0

    with tempfile.TemporaryDirectory() as tmpd:
        tmp_path = Path(tmpd) / "tfidf_cand.joblib"
        tfidf_bundle.save(tmp_path)
        tfidf_bytes = tmp_path.stat().st_size

    tfidf_chrono_m, tfidf_chrono_eff = _evaluate_predictions_split(
        raw_split=te_raw,
        norm_split=te_norm,
        issue_labels=dataset.issue_labels,
        severity_labels=dataset.severity_labels,
        actionable_labels=dataset.actionable_labels,
        predict_fn=lambda n_s, r_s: _pred_tfidf(tfidf_bundle, n_s, r_s),
        actionability_threshold=tau_act,
        all_issue_labels=all_issue_labels,
    )
    tfidf_ho_m, tfidf_ho_eff = (
        _evaluate_predictions_split(
            raw_split=ho_raw,
            norm_split=ho_norm,
            issue_labels=dataset.issue_labels,
            severity_labels=dataset.severity_labels,
            actionable_labels=dataset.actionable_labels,
            predict_fn=lambda n_s, r_s: _pred_tfidf(tfidf_bundle, n_s, r_s),
            actionability_threshold=tau_act,
            all_issue_labels=all_issue_labels,
        )
        if ho_raw
        else ({"n_samples": 0, "status": "INSUFFICIENT_STORES_OR_EMPTY"}, None)
    )

    tfidf_report: dict[str, Any] = {
        "model_id": "level1_tfidf_logreg",
        "is_production_default": True,
        "feature_provenance": "char_word_tfidf_metadata_logistic_regression",
        "status": "COMPLETED",
        "best_C": best_c_tfidf,
        "tuning_trace": trace_tfidf,
        "calibration_notes": tfidf_bundle.calibration_notes,
        "chronological_calibration_split": tfidf_bundle.chronological_split_info,
        "efficiency": {
            "train_seconds": round(float(tfidf_train_sec), 4),
            "serialized_disk_bytes": int(tfidf_bytes),
            "chronological_test": tfidf_chrono_eff,
            "leave_store_out_test": tfidf_ho_eff,
        },
        "splits": {
            "chronological_test": tfidf_chrono_m,
            "leave_store_out_test": tfidf_ho_m,
        },
    }

    decision = recommend_model_decision(
        is_genuine_rt05=dataset.is_genuine_rt05,
        tfidf_report=tfidf_report,
        muril_report=muril_report,
    )

    return {
        "evaluation_status": (
            EVAL_STATUS_VALID_RT05 if dataset.is_genuine_rt05 else EVAL_STATUS_SYNTHETIC_ONLY
        ),
        "is_genuine_rt05_ground_truth": dataset.is_genuine_rt05,
        "dataset_provenance": dataset.provenance_summary,
        "split_leakage_checks": split_leakage_checks,
        "split_sizes": {
            "chrono_train": len(tr_raw),
            "chrono_val": len(val_raw),
            "chrono_test": len(te_raw),
            "heldout_stores": sorted(splits.heldout_store_ids),
            "heldout_warmup": len(splits.heldout_warmup_ids),
            "heldout_test": len(ho_raw),
        },
        "candidates": {
            "tfidf_baseline": tfidf_report,
            "muril_experimental": muril_report,
        },
        "decision": decision,
    }
