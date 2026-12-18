"""Test Suite 13: Escalation disposition, severity override separation, and 5-team routing."""

from datetime import datetime

import pytest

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
from feedback_engine.routing import (
    RoutingConfigurationError,
    build_escalations,
    lookup_sla_target,
    resolve_policy_domain_route,
    route_issue_to_owner,
    validate_routing_configuration,
)


def test_policy_override_preserves_pred_severity_and_routes_to_five_teams():
    cfg = load_configs("configs")
    assert route_issue_to_owner("Cold_Chain_Failure", cfg.department_routing) == "Supply Chain"
    assert route_issue_to_owner("Food_Safety_Allergen", cfg.department_routing) == "Merchandising"
    assert route_issue_to_owner("Store_Hygiene_Pest", cfg.department_routing) == "Store Ops"
    assert route_issue_to_owner("Billing_POS_Failure", cfg.department_routing) == "Digital"
    assert route_issue_to_owner("Staff_Misconduct", cfg.department_routing) == "HR"

    t0 = datetime(2026, 11, 20, 10, 0)
    stores = {"S-01": StoreMasterRecord(store_id="S-01", region="West", store_size=1000.0)}

    r_pol = RawRecord(
        record_id="R-POL",
        source_channel=SourceChannel.ONLINE_REVIEW,
        store_id="S-01",
        timestamp=t0,
        raw_text="Peanut allergen missing on pack",
    )
    r_wch = RawRecord(
        record_id="R-WCH",
        source_channel=SourceChannel.APP_RATING,
        store_id="S-01",
        timestamp=t0,
        raw_text="Price mismatch on shelf",
    )
    r_ops1 = RawRecord(
        record_id="R-OP1",
        source_channel=SourceChannel.STAFF_WHATSAPP,
        store_id="S-01",
        timestamp=t0,
        raw_text="Freezer 2 warm",
    )
    r_ops2 = RawRecord(
        record_id="R-OP2",
        source_channel=SourceChannel.APP_RATING,
        store_id="S-01",
        timestamp=t0,
        raw_text="Ice cream melted",
    )

    recs = [r_pol, r_wch, r_ops1, r_ops2]
    policies = [
        PolicyAlert(
            record_id="R-POL",
            policy_flag=True,
            matched_categories=["allergens"],
            matched_spans=["allergen"],
            final_severity=SeverityLevel.HIGH,
            disposition=Disposition.HIGH_SAFETY_REVIEW,
            verification_status=VerificationStatus.UNVERIFIED,
            requires_human_review=True,
        ),
        PolicyAlert(record_id="R-WCH", policy_flag=False),
        PolicyAlert(record_id="R-OP1", policy_flag=False),
        PolicyAlert(record_id="R-OP2", policy_flag=False),
    ]
    preds = [
        # Notice classifier predicted LOW severity -> MUST be preserved in pred_severity while final_severity=HIGH!
        PredictionOutput(
            record_id="R-POL",
            pred_issue="Food_Safety_Allergen",
            issue_confidence=0.80,
            pred_severity=SeverityLevel.LOW,
            severity_confidence=0.55,
            actionability_prob=0.90,
            pred_actionable=True,
            model_version="test",
        ),
        PredictionOutput(
            record_id="R-WCH",
            pred_issue="Pricing_Promotion_Error",
            issue_confidence=0.85,
            pred_severity=SeverityLevel.MEDIUM,
            severity_confidence=0.80,
            actionability_prob=0.70,
            pred_actionable=True,
            model_version="test",
        ),
        PredictionOutput(
            record_id="R-OP1",
            pred_issue="Cold_Chain_Failure",
            issue_confidence=0.92,
            pred_severity=SeverityLevel.HIGH,
            severity_confidence=0.90,
            actionability_prob=0.90,
            pred_actionable=True,
            model_version="test",
        ),
        PredictionOutput(
            record_id="R-OP2",
            pred_issue="Cold_Chain_Failure",
            issue_confidence=0.91,
            pred_severity=SeverityLevel.HIGH,
            severity_confidence=0.88,
            actionability_prob=0.85,
            pred_actionable=True,
            model_version="test",
        ),
    ]
    dedups = [
        DeduplicationResult(
            record_id=r.record_id,
            canonical_record_id=r.record_id,
            dedup_group_id=f"DG-{r.record_id}",
            source_record_ids=[r.record_id],
            dedup_status=DedupStatus.UNIQUE,
            eligible_for_counting=True,
            reason="Unique",
        )
        for r in recs
    ]
    anoms = [
        AnomalySignal(
            store_id="S-01",
            region="West",
            issue_type="Cold_Chain_Failure",
            horizon_start=t0,
            horizon_end=t0,
            observed_horizon_count=2,
            independent_report_count=2,
            distinct_channels=2,
            expected_rate_daily=0.1,
            exposure_weight=1.0,
            cold_start_status=False,
            baseline_source="posterior",
            negbin_r=2.0,
            negbin_p=0.8,
            burst_p_value=0.002,
            burst_horizon_p_value=0.005,
            cusum_max_stat=3.0,
            cusum_p_value=0.005,
            combined_p_value=0.01,
            by_adjusted_q=0.02,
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


def test_physical_safety_policy_routes_by_domain_and_preserves_classifier_prediction():
    cfg = load_configs("configs")
    t0 = datetime(2026, 11, 20, 10, 0)
    stores = {"S-03": StoreMasterRecord(store_id="S-03", region="West", store_size=1000.0)}

    r_wire = RawRecord(
        record_id="R-WIRE",
        source_channel=SourceChannel.STAFF_WHATSAPP,
        store_id="S-03",
        timestamp=t0,
        raw_text="exposed wire near freezer 3 panel causing electric shock hazard",
    )
    r_stock = RawRecord(
        record_id="R-STOCK",
        source_channel=SourceChannel.ONLINE_REVIEW,
        store_id="S-03",
        timestamp=t0,
        raw_text="empty shelf out of stock butter",
    )
    recs = [r_wire, r_stock]
    policies = [
        PolicyAlert(
            record_id="R-WIRE",
            policy_flag=True,
            matched_categories=["physical_safety"],
            matched_spans=["exposed wire", "electric shock"],
            final_severity=SeverityLevel.HIGH,
            disposition=Disposition.HIGH_SAFETY_REVIEW,
            verification_status=VerificationStatus.UNVERIFIED,
            requires_human_review=True,
        ),
        PolicyAlert(record_id="R-STOCK", policy_flag=False),
    ]
    preds = [
        PredictionOutput(
            record_id="R-WIRE",
            pred_issue="Stock_Availability_Mismatch",
            issue_confidence=0.72,
            pred_severity=SeverityLevel.LOW,
            severity_confidence=0.61,
            actionability_prob=0.92,
            pred_actionable=True,
            model_version="test",
        ),
        PredictionOutput(
            record_id="R-STOCK",
            pred_issue="Stock_Availability_Mismatch",
            issue_confidence=0.88,
            pred_severity=SeverityLevel.MEDIUM,
            severity_confidence=0.80,
            actionability_prob=0.75,
            pred_actionable=True,
            model_version="test",
        ),
    ]
    dedups = [
        DeduplicationResult(
            record_id=r.record_id,
            canonical_record_id=r.record_id,
            dedup_group_id=f"DG-{r.record_id}",
            source_record_ids=[r.record_id],
            dedup_status=DedupStatus.UNIQUE,
            eligible_for_counting=True,
            reason="Unique",
        )
        for r in recs
    ]

    escs = build_escalations(recs, stores, policies, preds, dedups, [], cfg.department_routing, cfg.stats)
    wire_esc = next(e for e in escs if e.supporting_record_ids == ["R-WIRE"])
    stock_esc = next(e for e in escs if e.supporting_record_ids == ["R-STOCK"])

    # Physical safety alert uses policy_domain_routing ("Store Ops"), NOT Stock_Availability_Mismatch ("Supply Chain")
    assert wire_esc.owning_function == "Store Ops"
    assert wire_esc.issue_type == "Physical_Safety_Hazard"
    assert wire_esc.policy_domains == ["physical_safety"]
    assert wire_esc.disposition == Disposition.HIGH_SAFETY_REVIEW
    # Classifier prediction stays preserved intact separately
    assert preds[0].pred_issue == "Stock_Availability_Mismatch"
    assert preds[0].pred_severity == SeverityLevel.LOW
    assert wire_esc.pred_issue == "Stock_Availability_Mismatch"
    assert wire_esc.pred_severity == SeverityLevel.LOW
    assert wire_esc.statistical_evidence["pred_issue"] == "Stock_Availability_Mismatch"
    assert wire_esc.statistical_evidence["routing_override_applied"] is True

    # Ordinary stock availability issue follows normal routing
    assert stock_esc.owning_function == "Supply Chain"
    assert stock_esc.issue_type == "Stock_Availability_Mismatch"

    # Editable config: overriding policy_domain_routing redirects without touching code
    custom_routing = {
        **cfg.department_routing,
        "policy_domain_routing": {
            **cfg.department_routing["policy_domain_routing"],
            "physical_safety": "Digital",
        },
    }
    escs_custom = build_escalations(recs, stores, policies, preds, dedups, [], custom_routing, cfg.stats)
    wire_custom = next(e for e in escs_custom if e.supporting_record_ids == ["R-WIRE"])
    assert wire_custom.owning_function == "Digital"


def test_unmapped_policy_domain_surfaces_explicit_configuration_error():
    cfg = load_configs("configs")
    t0 = datetime(2026, 11, 20, 10, 0)
    stores = {"S-03": StoreMasterRecord(store_id="S-03", region="West", store_size=1000.0)}
    rec = RawRecord(
        record_id="R-WIRE",
        source_channel=SourceChannel.STAFF_WHATSAPP,
        store_id="S-03",
        timestamp=t0,
        raw_text="exposed wire",
    )
    pol = PolicyAlert(
        record_id="R-WIRE",
        policy_flag=True,
        matched_categories=["physical_safety"],
        matched_spans=["exposed wire"],
        final_severity=SeverityLevel.HIGH,
        disposition=Disposition.HIGH_SAFETY_REVIEW,
        verification_status=VerificationStatus.UNVERIFIED,
        requires_human_review=True,
    )
    pred = PredictionOutput(
        record_id="R-WIRE",
        pred_issue="Stock_Availability_Mismatch",
        issue_confidence=0.70,
        pred_severity=SeverityLevel.MEDIUM,
        severity_confidence=0.70,
        actionability_prob=0.90,
        pred_actionable=True,
        model_version="test",
    )
    dedup = DeduplicationResult(
        record_id="R-WIRE",
        canonical_record_id="R-WIRE",
        dedup_group_id="DG-1",
        source_record_ids=["R-WIRE"],
        dedup_status=DedupStatus.UNIQUE,
        eligible_for_counting=True,
        reason="Unique",
    )

    broken_routing = {
        **cfg.department_routing,
        "policy_domain_routing": {
            k: v for k, v in cfg.department_routing["policy_domain_routing"].items() if k != "physical_safety"
        },
    }
    with pytest.raises(RoutingConfigurationError, match="physical_safety"):
        resolve_policy_domain_route(["physical_safety"], broken_routing)
    with pytest.raises(RoutingConfigurationError, match="physical_safety"):
        build_escalations([rec], stores, [pol], [pred], [dedup], [], broken_routing, cfg.stats)

    config_errs = validate_routing_configuration(broken_routing, cfg.safety_lexicons)
    assert any("physical_safety" in e for e in config_errs)


def test_sla_guidance_omits_unapproved_hours_target():
    cfg = load_configs("configs")
    sla_map = cfg.department_routing.get("sla_by_disposition", {})
    assert "<2 hours" not in " ".join(sla_map.values())
    assert lookup_sla_target("HIGH_SAFETY_REVIEW", cfg.department_routing) == "Immediate human safety triage required"
