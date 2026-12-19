"""Official Round 2 organiser evaluation script boundary (`evaluate.py` adapter).

Design invariants:
- Never fabricates or imitates organiser evaluation metrics while `evaluate.py` is unreleased.
- Strictly validates output identifiers (`record_id`, `source_record_id`) and active taxonomy categories.
- Computes pre/post SHA-256 digests on protected source inputs and test labels to guarantee immutability.
- Captures official evaluator stdout/stderr logs and exit status verbatim without altering outputs.
"""

from __future__ import annotations

import csv
import hashlib
import json
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import polars as pl

from feedback_engine.config import EngineConfig
from feedback_engine.contracts import PredictionOutput, RawRecord
from feedback_engine.security import reject_remote_uri, sanitize_rows_for_csv

OFFICIAL_EVAL_STATUS_AWAITING = "AWAITING_OFFICIAL_EVALUATOR"
OFFICIAL_EVAL_STATUS_READY = "READY_TO_INVOKE_OFFICIAL_EVALUATOR"


def inspect_official_evaluator_status(eval_cfg: Mapping[str, Any]) -> dict[str, Any]:
    """Report non-destructive status of `official_evaluator` configuration."""
    block = dict(eval_cfg.get("official_evaluator") or {})
    raw_path = block.get("evaluate_py_path")
    hidden_accessible = bool(block.get("hidden_labels_accessible", False))

    if not raw_path:
        return {
            "status": OFFICIAL_EVAL_STATUS_AWAITING,
            "evaluate_py_path": None,
            "exists": False,
            "hidden_labels_accessible": hidden_accessible,
            "action_required": (
                "Set `eval.yaml: official_evaluator.evaluate_py_path` once the organiser "
                "releases `evaluate.py` and confirm CLI arguments in docs/ROUND2_DAY_ONE_RUNBOOK.md."
            ),
        }

    p = reject_remote_uri(raw_path)
    exists = p.exists() and p.is_file() and p.suffix.lower() == ".py"
    return {
        "status": OFFICIAL_EVAL_STATUS_READY if exists else OFFICIAL_EVAL_STATUS_AWAITING,
        "evaluate_py_path": str(p),
        "exists": exists,
        "hidden_labels_accessible": hidden_accessible,
        "action_required": (None if exists else f"Configured official evaluator not found or not a `.py` file: {p}"),
    }


def compute_files_sha256(paths: Sequence[str | Path]) -> dict[str, str]:
    """Compute SHA-256 digests for protected read-only input/label files."""
    digests: dict[str, str] = {}
    for raw_p in paths:
        p = reject_remote_uri(raw_p)
        if not p.exists() or not p.is_file():
            raise FileNotFoundError(f"Protected input file not found for checksum: {p}")
        h = hashlib.sha256()
        with p.open("rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        digests[str(p.resolve())] = h.hexdigest()
    return digests


def export_predictions_for_official_evaluator(
    *,
    raw_records: Sequence[RawRecord],
    predictions: Sequence[PredictionOutput],
    cfg: EngineConfig,
    output_path: str | Path,
    extra_id_field: str | None = None,
    protected_input_paths: Sequence[str | Path] = (),
) -> dict[str, Any]:
    """Validate prediction alignment and active taxonomy categories before writing submission file."""
    if len(raw_records) != len(predictions):
        raise ValueError(
            f"Prediction count ({len(predictions)}) does not match input raw_records ({len(raw_records)})."
        )

    valid_issues = {str(item["id"]) for item in cfg.taxonomy.get("issue_types", [])}
    valid_sevs = {str(s) for s in cfg.taxonomy.get("severity_levels", ["LOW", "MEDIUM", "HIGH"])}
    if not valid_issues:
        raise ValueError("Active taxonomy configuration defines no issue_types.")

    pre_hashes = compute_files_sha256(protected_input_paths) if protected_input_paths else {}

    pred_by_id = {p.record_id: p for p in predictions}
    if len(pred_by_id) != len(predictions):
        raise ValueError("Duplicate record_id entries found in predictions.")

    rows: list[dict[str, Any]] = []
    for rec in raw_records:
        if rec.record_id not in pred_by_id:
            raise ValueError(f"Missing prediction for required record_id={rec.record_id!r}.")
        p = pred_by_id[rec.record_id]
        if p.pred_issue not in valid_issues:
            raise ValueError(
                f"Predicted issue_type {p.pred_issue!r} for record_id={rec.record_id!r} "
                "is outside the active configured taxonomy."
            )
        sev_val = p.pred_severity.value
        if sev_val not in valid_sevs:
            raise ValueError(
                f"Predicted severity {sev_val!r} for record_id={rec.record_id!r} is outside configured severity_levels."
            )
        row: dict[str, Any] = {
            "record_id": rec.record_id,
            "source_record_id": rec.source_record_id or "",
            "store_id": rec.store_id,
            "source_channel": rec.source_channel.value,
            "pred_issue": p.pred_issue,
            "issue_confidence": float(p.issue_confidence),
            "pred_severity": sev_val,
            "severity_confidence": float(p.severity_confidence),
            "actionability_prob": float(p.actionability_prob),
            "pred_actionable": int(p.pred_actionable),
            "model_version": p.model_version,
        }
        if extra_id_field:
            row[extra_id_field] = rec.metadata.get(extra_id_field, "")
        rows.append(row)

    out = reject_remote_uri(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    suffix = out.suffix.lower()
    if suffix == ".csv":
        fieldnames = (
            list(rows[0].keys())
            if rows
            else [
                "record_id",
                "source_record_id",
                "store_id",
                "source_channel",
                "pred_issue",
                "issue_confidence",
                "pred_severity",
                "severity_confidence",
                "actionability_prob",
                "pred_actionable",
                "model_version",
            ]
        )
        with out.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(sanitize_rows_for_csv(rows))
    elif suffix == ".parquet":
        pl.DataFrame(rows).write_parquet(out)
    else:
        raise ValueError(f"Unsupported prediction output format {suffix!r}; expected .csv or .parquet.")

    post_hashes = compute_files_sha256(protected_input_paths) if protected_input_paths else {}
    if pre_hashes != post_hashes:
        raise RuntimeError("Protected input/label file checksum changed during prediction export.")

    return {
        "predictions_path": str(out),
        "n_predictions": len(rows),
        "taxonomy_version": str(cfg.taxonomy.get("taxonomy_version", "unknown")),
        "protected_inputs_sha256": pre_hashes,
        "identifiers_preserved": True,
        "categories_validated": True,
    }


def run_official_evaluator(
    *,
    eval_cfg: Mapping[str, Any],
    evaluator_args: Sequence[str],
    log_path: str | Path,
    protected_input_paths: Sequence[str | Path] = (),
    python_executable: str | None = None,
) -> dict[str, Any]:
    """Execute official `evaluate.py` untouched, verify input immutability, and archive logs verbatim."""
    status_info = inspect_official_evaluator_status(eval_cfg)
    if status_info["status"] != OFFICIAL_EVAL_STATUS_READY or not status_info["evaluate_py_path"]:
        raise FileNotFoundError(
            "Official evaluation script `evaluate.py` is not configured or missing: "
            f"{status_info.get('action_required')}"
        )

    pre_hashes = compute_files_sha256(protected_input_paths) if protected_input_paths else {}
    eval_script = Path(status_info["evaluate_py_path"])
    cmd = [python_executable or sys.executable, str(eval_script), *list(evaluator_args)]

    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    post_hashes = compute_files_sha256(protected_input_paths) if protected_input_paths else {}
    inputs_unchanged = pre_hashes == post_hashes
    if not inputs_unchanged:
        raise RuntimeError("Official evaluator mutated a protected input or test-label file (SHA-256 mismatch).")

    log_file = reject_remote_uri(log_path)
    log_file.parent.mkdir(parents=True, exist_ok=True)
    log_payload = {
        "command": cmd,
        "returncode": proc.returncode,
        "inputs_unchanged": inputs_unchanged,
        "protected_inputs_sha256": pre_hashes,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
    }
    log_file.write_text(json.dumps(log_payload, indent=2), encoding="utf-8")

    return {
        "status": "EVALUATED" if proc.returncode == 0 else "EVALUATOR_FAILED",
        "returncode": proc.returncode,
        "log_path": str(log_file),
        "inputs_unchanged": inputs_unchanged,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
    }
