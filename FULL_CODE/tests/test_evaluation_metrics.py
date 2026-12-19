"""Additional tests covering evaluation metrics module and CLI error/dev-fixture paths."""

import subprocess
import sys
from datetime import datetime, timedelta

from feedback_engine.contracts import (
    Disposition,
    EscalationItem,
    PolicyAlert,
    PredictionOutput,
    SeverityLevel,
    VerificationStatus,
)
from feedback_engine.evaluation import (
    compute_ece,
    evaluate_classifier_metrics,
    evaluate_detection_lead_time,
    evaluate_escalation_precision,
    evaluate_safety_recall,
)


def test_evaluation_metrics_suite():
    preds = [
        PredictionOutput(
            record_id="R1",
            pred_issue="Cold_Chain_Failure",
            issue_confidence=0.9,
            pred_severity=SeverityLevel.HIGH,
            severity_confidence=0.9,
            actionability_prob=0.9,
            pred_actionable=True,
            model_version="v1",
        ),
        PredictionOutput(
            record_id="R2",
            pred_issue="Billing_POS_Failure",
            issue_confidence=0.8,
            pred_severity=SeverityLevel.MEDIUM,
            severity_confidence=0.8,
            actionability_prob=0.8,
            pred_actionable=True,
            model_version="v1",
        ),
        PredictionOutput(
            record_id="R3",
            pred_issue="General_Praise_Noise",
            issue_confidence=0.95,
            pred_severity=SeverityLevel.LOW,
            severity_confidence=0.95,
            actionability_prob=0.1,
            pred_actionable=False,
            model_version="v1",
        ),
    ]
    cls_m = evaluate_classifier_metrics(
        preds,
        true_issues=["Cold_Chain_Failure", "Billing_POS_Failure", "General_Praise_Noise"],
        true_severities=[SeverityLevel.HIGH, SeverityLevel.MEDIUM, SeverityLevel.LOW],
        true_actionable=[1, 1, 0],
    )
    assert cls_m["issue_macro_f1"] == 1.0
    assert cls_m["severity_macro_f1"] == 1.0
    assert cls_m["severity_ordinal_mae"] == 0.0
    assert cls_m["actionability_f1"] == 1.0
    assert cls_m["actionability_pr_auc"] == 1.0
    assert 0.0 <= cls_m["actionability_brier"] < 0.05
    assert 0.0 <= cls_m["actionability_ece"] < 0.2
    assert 0.0 <= compute_ece([1, 1, 0], [0.9, 0.8, 0.1]) < 0.2

    pols = [PolicyAlert(record_id="R1", policy_flag=True), PolicyAlert(record_id="R2", policy_flag=False)]
    assert evaluate_safety_recall(pols, [True, False]) == 1.0

    esc = EscalationItem(
        escalation_id="E1",
        store_id="S1",
        region="West",
        issue_type="Cold_Chain_Failure",
        owning_function="Supply Chain",
        pred_severity=SeverityLevel.HIGH,
        final_severity=SeverityLevel.HIGH,
        policy_flag=False,
        disposition=Disposition.OPERATIONAL_ESCALATION,
        verification_status=VerificationStatus.CORROBORATED,
        requires_human_review=True,
        classification_confidence=0.9,
        actionability_confidence=0.9,
        corroboration_confidence=0.75,
        supporting_record_ids=["R1"],
        verbatim_quotes=["freezer warm"],
        matched_evidence_spans=[],
        statistical_evidence={},
        sla_target="12h",
    )
    assert evaluate_escalation_precision([esc], {"R1": 1}) == 1.0

    onset = datetime(2026, 11, 10, 8, 0)
    alert_ts = onset + timedelta(days=2)
    base_ts = onset + timedelta(days=9)
    lt = evaluate_detection_lead_time(alert_ts, onset, base_ts)
    assert lt["detected"] == 1.0
    assert lt["lead_time_vs_baseline_days"] == 7.0


def test_cli_dataset_mode_errors_cleanly_without_files():
    proc = subprocess.run(
        [sys.executable, "scripts/run_level1.py", "--mode", "dataset"],
        capture_output=True,
        text=True,
    )
    assert proc.returncode != 0
    assert "--feedback-file" in (proc.stderr + proc.stdout)
