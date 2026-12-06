"""Evaluation package."""

from .metrics import (
    compute_ece,
    evaluate_classifier_metrics,
    evaluate_detection_lead_time,
    evaluate_escalation_precision,
    evaluate_safety_recall,
)
from .runner import run_level1_pipeline
from .splits import ValidationSplits, audit_split_integrity, build_leakage_free_splits, split_chronological_calibration

__all__ = [
    "ValidationSplits",
    "audit_split_integrity",
    "build_leakage_free_splits",
    "compute_ece",
    "evaluate_classifier_metrics",
    "evaluate_detection_lead_time",
    "evaluate_escalation_precision",
    "evaluate_safety_recall",
    "run_level1_pipeline",
    "split_chronological_calibration",
]
