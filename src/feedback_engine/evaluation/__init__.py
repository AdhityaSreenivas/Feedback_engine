"""Evaluation package."""

from .metrics import (
    compute_ece,
    evaluate_classifier_metrics,
    evaluate_detection_lead_time,
    evaluate_escalation_precision,
    evaluate_safety_recall,
)
from .official_harness import (
    OFFICIAL_EVAL_STATUS_AWAITING,
    OFFICIAL_EVAL_STATUS_READY,
    compute_files_sha256,
    export_predictions_for_official_evaluator,
    inspect_official_evaluator_status,
    run_official_evaluator,
)
from .runner import run_level1_pipeline
from .splits import ValidationSplits, audit_split_integrity, build_leakage_free_splits, split_chronological_calibration

__all__ = [
    "OFFICIAL_EVAL_STATUS_AWAITING",
    "OFFICIAL_EVAL_STATUS_READY",
    "ValidationSplits",
    "audit_split_integrity",
    "build_leakage_free_splits",
    "compute_ece",
    "compute_files_sha256",
    "evaluate_classifier_metrics",
    "evaluate_detection_lead_time",
    "evaluate_escalation_precision",
    "evaluate_safety_recall",
    "export_predictions_for_official_evaluator",
    "inspect_official_evaluator_status",
    "run_level1_pipeline",
    "run_official_evaluator",
    "split_chronological_calibration",
]
