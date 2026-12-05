"""Test Suite 13: Escalation disposition, severity override separation, and 5-team routing."""

from datetime import datetime
from feedback_engine.config import load_configs
from feedback_engine.contracts import (
    AnomalySignal,
    DeduplicationResult,
    DedupStatus,
    Disposition,
    PolicyAlert,
    PredictionOutput,
    RawRecord,
    SeverityLevel,
    SourceChannel,
    StoreMasterRecord,
    VerificationStatus,
)
from feedback_engine.routing import build_escalations, route_issue_to_owner


def test_policy_override_preserves_pred_severity_and_routes_to_five_teams():
    cfg = load_configs("configs")
    assert route_issue_to_owner("Cold_Chain_Failure", cfg.department_routing) == "Supply Chain"
    assert route_issue_to_owner("Food_Safety_Allergen", cfg.department_routing) == "Merchandising"
    assert route_issue_to_owner("Store_Hygiene_Pest", cfg.department_routing) == "Store Ops"
    assert route_issue_to_owner("Billing_POS_Failure", cfg.department_routing) == "Digital"
    assert route_issue_to_owner("Staff_Misconduct", cfg.department_routing) == "HR"

    t0 = datetime(2026, 11, 20, 10, 0)
    stores = {"S-01": StoreMasterRecord(store_id="S-01", region="West", store_size=1000.0)}

    r_pol = RawRecord(record_id="R-POL", source_channel=SourceChannel.ONLINE_REVIEW, store_id="S-01", timestamp=t0, raw_text="Peanut allergen missing on pack")
    r_wch = RawRecord(record_id="R-WCH", source_channel=SourceChannel.APP_RATING, store_id="S-01", timestamp=t0, raw_text="Price mismatch on shelf")
    r_ops1 = RawRecord(record_id="R-OP1", source_channel=SourceChannel.STAFF_WHATSAPP, store_id="S-01", timestamp=t0, raw_text="Freezer 2 warm")
    r_ops2 = RawRecord(record_id="R-OP2", source_channel=SourceChannel.APP_RATING, store_id="S-01", timestamp=t0, raw_text="Ice cream melted")

    recs = [r_pol, r_wch, r_ops1, r_ops2]
    policies = [
        PolicyAlert(record_id="R-POL", policy_flag=True, matched_categories=["allergens"], matched_spans=["allergen"], final_severity=SeverityLevel.HIGH, disposition=Disposition.HIGH_SAFETY_REVIEW, verification_status=VerificationStatus.UNVERIFIED, requires_human_review=True),
        PolicyAlert(record_id="R-WCH", policy_flag=False),
        PolicyAlert(record_id="R-OP1", policy_flag=False),
        PolicyAlert(record_id="R-OP2", policy_flag=False),
    ]
    preds = [
        # Notice classifier predicted LOW severity -> MUST be preserved in pred_severity while final_severity=HIGH!
        PredictionOutput(record_id="R-POL", pred_issue="Food_Safety_Allergen", issue_confidence=0.80, pred_severity=SeverityLevel.LOW, severity_confidence=0.55, actionability_prob=0.90, pred_actionable=True, model_version="test"),
        PredictionOutput(record_id="R-WCH", pred_issue="Pricing_Promotion_Error", issue_confidence=0.85, pred_severity=SeverityLevel.MEDIUM, severity_confidence=0.80, actionability_prob=0.70, pred_actionable=True, model_version="test"),
        PredictionOutput(record_id="R-OP1", pred_issue="Cold_Chain_Failure", issue_confidence=0.92, pred_severity=SeverityLevel.HIGH, severity_confidence=0.90, actionability_prob=0.90, pred_actionable=True, model_version="test"),
        PredictionOutput(record_id="R-OP2", pred_issue="Cold_Chain_Failure", issue_confidence=0.91, pred_severity=SeverityLevel.HIGH, severity_confidence=0.88, actionability_prob=0.85, pred_actionable=True, model_version="test"),
    ]
    dedups = [
        DeduplicationResult(record_id=r.record_id, canonical_record_id=r.record_id, dedup_group_id=f"DG-{r.record_id}", source_record_ids=[r.record_id], dedup_status=DedupStatus.UNIQUE, eligible_for_counting=True, reason="Unique")
        for r in recs
    ]
    anoms = [
        AnomalySignal(
            store_id="S-01", region="West", issue_type="Cold_Chain_Failure",
            horizon_start=t0, horizon_end=t0, observed_horizon_count=2, independent_report_count=2, distinct_channels=2,
            expected_rate_daily=0.1, exposure_weight=1.0, cold_start_status=False, baseline_source="posterior",
            negbin_r=2.0, negbin_p=0.8, burst_p_value=0.002, burst_horizon_p_value=0.005, cusum_max_stat=3.0,
            cusum_p_value=0.005, combined_p_value=0.01, by_adjusted_q=0.02,
        )
    ]

    escs = build_escalations(recs, stores, policies, preds, dedups, anoms, cfg.department_routing, cfg.stats)
    by_issue = {e.issue_type: e for e in escs}

    pol_esc = by_issue["Food_Safety_Allergen"]
    assert pol_esc.pred_severity == SeverityLevel.LOW
    assert pol_esc.final_severity == SeverityLevel.HIGH
    assert pol_esc.disposition == Disposition.HIGH_SAFETY_REVIEW
    assert pol_esc.verification_status == VerificationStatus.UNVERIFIED
    assert pol_esc.owning_function == "Merchandising"

    cold_esc = by_issue["Cold_Chain_Failure"]
    assert cold_esc.disposition == Disposition.OPERATIONAL_ESCALATION
    assert cold_esc.verification_status == VerificationStatus.CORROBORATED
    assert cold_esc.owning_function == "Supply Chain"

    wch_esc = by_issue["Pricing_Promotion_Error"]
    assert wch_esc.disposition == Disposition.WATCHLIST
