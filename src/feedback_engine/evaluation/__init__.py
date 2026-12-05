"""Evaluation package."""

from .metrics import (
    compute_ece,
    evaluate_classifier_metrics,
    evaluate_detection_lead_time,
    evaluate_escalation_precision,
    evaluate_safety_recall,
)
from .runner import run_level1_pipeline
from .splits import ValidationSplits, build_leakage_free_splits

__all__ = [
    "ValidationSplits",
    "build_leakage_free_splits",
    "compute_ece",
    "evaluate_classifier_metrics",
    "evaluate_detection_lead_time",
    "evaluate_escalation_precision",
    "evaluate_safety_recall",
    "run_level1_pipeline",
]
