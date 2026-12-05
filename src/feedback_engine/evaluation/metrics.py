"""Evaluation metrics for all 8 RT-05 dimensions (never reports unmeasured numbers)."""

from __future__ import annotations

from datetime import datetime
from typing import Optional
import numpy as np
from sklearn.metrics import average_precision_score, brier_score_loss, f1_score

from feedback_engine.contracts import Disposition, EscalationItem, PolicyAlert, PredictionOutput, SeverityLevel


SEVERITY_TO_INT = {SeverityLevel.LOW: 0, SeverityLevel.MEDIUM: 1, SeverityLevel.HIGH: 2}


def compute_ece(y_true: list[int], y_prob: list[float], n_bins: int = 10) -> float:
    """Compute Expected Calibration Error (ECE) on binary probabilities."""
    if not y_true:
        return 0.0
    yt = np.asarray(y_true, dtype=np.float64)
    yp = np.clip(np.asarray(y_prob, dtype=np.float64), 0.0, 1.0)
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    for i in range(n_bins):
        lo, hi = bins[i], bins[i + 1]
        mask = (yp >= lo) & (yp <= hi if i == n_bins - 1 else yp < hi)
        if np.any(mask):
            ece += (np.sum(mask) / len(yt)) * abs(float(np.mean(yt[mask])) - float(np.mean(yp[mask])))
    return float(ece)


def evaluate_classifier_metrics(
    predictions: list[PredictionOutput],
    true_issues: list[str],
    true_severities: list[SeverityLevel],
    true_actionable: list[int],
) -> dict[str, float]:
    """Compute Issue Macro F1, Severity Macro F1 & MAE, and Actionability PR-AUC/F1/ECE."""
    if not predictions:
        raise ValueError("Cannot compute metrics on empty prediction list.")
    pred_issues = [p.pred_issue for p in predictions]
    pred_sevs = [SEVERITY_TO_INT[p.pred_severity] for p in predictions]
    true_sevs = [SEVERITY_TO_INT[s] for s in true_severities]
    pred_act = [1 if p.pred_actionable else 0 for p in predictions]
    prob_act = [p.actionability_prob for p in predictions]

    issue_f1 = float(f1_score(true_issues, pred_issues, average="macro", zero_division=0))
    sev_f1 = float(f1_score(true_sevs, pred_sevs, average="macro", zero_division=0))
    sev_mae = float(np.mean(np.abs(np.asarray(true_sevs) - np.asarray(pred_sevs))))
    act_f1 = float(f1_score(true_actionable, pred_act, zero_division=0))
    act_pr_auc = (
        float(average_precision_score(true_actionable, prob_act))
        if len(set(true_actionable)) > 1
        else 0.0
    )
    act_ece = compute_ece(true_actionable, prob_act)
    act_brier = float(
        brier_score_loss(
            np.asarray(true_actionable, dtype=np.int64),
            np.clip(np.asarray(prob_act, dtype=np.float64), 0.0, 1.0),
        )
    )

    return {
        "issue_macro_f1": issue_f1,
        "severity_macro_f1": sev_f1,
        "severity_ordinal_mae": sev_mae,
        "actionability_pr_auc": act_pr_auc,
        "actionability_f1": act_f1,
        "actionability_brier": act_brier,
        "actionability_ece": act_ece,
    }


def evaluate_safety_recall(
    policy_alerts: list[PolicyAlert],
    true_policy_flags: list[bool],
) -> float:
    """Compute recall on the mandatory safety/allergen/hygiene/misconduct slice."""
    positives = [i for i, flag in enumerate(true_policy_flags) if flag]
    if not positives:
        return 1.0
    caught = sum(1 for i in positives if policy_alerts[i].policy_flag)
    return float(caught / len(positives))


def evaluate_escalation_precision(
    escalations: list[EscalationItem],
    actionable_by_record_id: dict[str, int],
) -> float:
    """Measure actual escalation precision: fraction of escalated alerts confirmed actionable."""
    active = [
        e for e in escalations
        if e.disposition in {Disposition.HIGH_SAFETY_REVIEW, Disposition.OPERATIONAL_ESCALATION}
    ]
    if not active:
        return 0.0
    hits = 0
    for esc in active:
        if any(actionable_by_record_id.get(rid, 0) == 1 for rid in esc.supporting_record_ids):
            hits += 1
    return float(hits / len(active))


def evaluate_detection_lead_time(
    alert_timestamp: Optional[datetime],
    incident_onset: datetime,
    baseline_detection: datetime,
) -> dict[str, float]:
    """Measure lead-time advantage vs baseline detection timestamp in hours/days."""
    if alert_timestamp is None:
        return {"detected": 0.0, "delay_from_onset_days": float("inf"), "lead_time_vs_baseline_days": -float("inf")}
    delay_days = (alert_timestamp - incident_onset).total_seconds() / 86400.0
    lead_days = (baseline_detection - alert_timestamp).total_seconds() / 86400.0
    return {
        "detected": 1.0,
        "delay_from_onset_days": float(delay_days),
        "lead_time_vs_baseline_days": float(lead_days),
    }
