"""Quality Gate 1: Independent Safety Guardrail validation, blinding, and invariant tests."""

from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tests"))

from feedback_engine.config import load_configs
from feedback_engine.contracts import (
    AnomalySignal,
    Disposition,
    PredictionOutput,
    RawRecord,
    SeverityLevel,
    SourceChannel,
    StoreMasterRecord,
    VerificationStatus,
)
from feedback_engine.dedup import deduplicate_exact
from feedback_engine.normalisation import normalize_record
from feedback_engine.policy import evaluate_policy_guardrail
from feedback_engine.routing import build_escalations
from scenarios.policy_challenge_pack import build_policy_challenge_cases
from scenarios.policy_challenge_v2_suite import (
    build_v2_candidate_eval_cases,
    build_v2_development_cases,
    evaluate_all_three_suites,
)
from scenarios.policy_guardrail_qg1_suite import (
    ADJUDICATION_CSV_COLUMNS,
    BLINDED_CSV_COLUMNS,
    QG1_REVIEW_STATUS,
    QG1_SUITE_TAG,
    build_qg1_independent_challenge_cases,
    evaluate_qg1_candidate_suite,
    export_blinded_review_kit,
)


def test_frozen_sets_remain_unmodified_and_qg1_suite_is_disjoint() -> None:
    suites = evaluate_all_three_suites()
    assert suites["frozen_56_regression"]["total_cases"] == 56
    assert suites["frozen_56_regression"]["confusion_matrix"] == {"tp": 32, "fp": 0, "fn": 0, "tn": 24}
    assert suites["v2_development_suite"]["total_cases"] == 22
    assert suites["v2_development_suite"]["confusion_matrix"] == {"tp": 10, "fp": 0, "fn": 0, "tn": 12}
    assert suites["v2_candidate_evaluation"]["total_cases"] == 48
    assert suites["v2_candidate_evaluation"]["confusion_matrix"] == {"tp": 28, "fp": 4, "fn": 0, "tn": 16}

    existing_texts = {
        c.text.strip().lower()
        for c in (
            build_policy_challenge_cases()
            + build_v2_development_cases()
            + build_v2_candidate_eval_cases()
        )
    }
    qg1_cases = build_qg1_independent_challenge_cases()
    assert len(qg1_cases) == 128
    assert len({c.case_id for c in qg1_cases}) == 128

    for dom in ("physical_safety", "allergens", "hygiene", "staff_misconduct"):
        dom_items = [c for c in qg1_cases if c.domain_candidate == dom]
        assert len(dom_items) == 32
        assert sum(1 for c in dom_items if c.candidate_expected_trigger) == 16
        assert sum(1 for c in dom_items if not c.candidate_expected_trigger) == 16

    for c in qg1_cases:
        assert c.text.strip().lower() not in existing_texts, f"Duplicate text reused in {c.case_id}"


def test_blinded_review_kit_has_no_machine_leaks_and_blocks_without_human_labels(
    tmp_path: Path,
) -> None:
    blind_csv = REPO_ROOT / "data" / "annotations" / "policy_guardrail_independent_review_blinded.csv"
    adj_csv = REPO_ROOT / "data" / "annotations" / "policy_guardrail_independent_review_adjudication.csv"
    handbook = REPO_ROOT / "data" / "annotations" / "README_POLICY_GUARDRAIL_REVIEW_HANDBOOK.md"

    assert blind_csv.exists()
    assert adj_csv.exists()
    assert handbook.exists()

    with blind_csv.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        assert tuple(reader.fieldnames or ()) == BLINDED_CSV_COLUMNS
        blind_rows = list(reader)

    assert len(blind_rows) == 128
    forbidden_cols = {"matched_spans", "actual_triggered", "candidate_expected_trigger", "expected_trigger"}
    assert not (forbidden_cols & set(blind_rows[0].keys()))

    qg1_cases = build_qg1_independent_challenge_cases()
    assert [r["case_id"] for r in blind_rows] == [c.case_id for c in qg1_cases]
    assert [r["original_text"] for r in blind_rows] == [c.text for c in qg1_cases]
    # Unreviewed baseline: every reviewer column stays blank (never spoofed)
    assert all(r["reviewer_id"] == "" and r["reviewer_expected_trigger"] == "" for r in blind_rows)

    with adj_csv.open("r", encoding="utf-8", newline="") as fh:
        adj_reader = csv.DictReader(fh)
        assert tuple(adj_reader.fieldnames or ()) == ADJUDICATION_CSV_COLUMNS
        adj_rows = list(adj_reader)
    assert len(adj_rows) == 128
    assert all(r["adjudication_status"] == QG1_REVIEW_STATUS and r["adjudicator_id"] == "" for r in adj_rows)

    res = evaluate_qg1_candidate_suite(blinded_csv_path=blind_csv)
    assert res["provenance_tag"] == QG1_SUITE_TAG
    assert res["independent_validation_status"] == QG1_REVIEW_STATUS
    assert res["completed_human_reviews"] == 0
    assert res["human_grounded_accuracy"] is None
    assert res["routing_errors"] == []

    # Export helper parity in isolated tmp_path
    tmp_blind = tmp_path / "blind.csv"
    tmp_adj = tmp_path / "adj.csv"
    export_blinded_review_kit(tmp_blind, tmp_adj, cases=qg1_cases)
    assert tmp_blind.read_text(encoding="utf-8") == blind_csv.read_text(encoding="utf-8")
    assert tmp_adj.read_text(encoding="utf-8") == adj_csv.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "rec_id,text,expected_domain,expected_owner,mispred_issue",
    [
        (
            "INV-PS-01",
            "Sparking AC junction box dripping water onto brass fittings near entrance",
            "physical_safety",
            "Store Ops",
            "Cold_Chain_Failure",
        ),
        (
            "INV-AL-01",
            "Child developed severe hives and throat swelling after eating mislabeled nut-free bar",
            "allergens",
            "Merchandising",
            "Stock_Availability_Mismatch",
        ),
        (
            "INV-HY-01",
            "Live rat droppings inside infant cereal shelf and overpowering rotten milk stench",
            "hygiene",
            "Store Ops",
            "Delivery_Packaging_Damage",
        ),
        (
            "INV-SM-01",
            "Security guard shoved teenage shopper and hurled racial slurs near exit gate",
            "staff_misconduct",
            "HR",
            "Billing_POS_Failure",
        ),
    ],
)
def test_mandatory_safety_invariants_vol1_unverified_override_and_stat_immunity(
    rec_id: str,
    text: str,
    expected_domain: str,
    expected_owner: str,
    mispred_issue: str,
) -> None:
    cfg = load_configs(REPO_ROOT / "configs")
    ts = datetime(2026, 12, 1, 11, 0)
    stores = {"ST-INV": StoreMasterRecord(store_id="ST-INV", region="South", store_size=4000.0)}

    raw_safety = RawRecord(
        record_id=rec_id,
        source_channel=SourceChannel.ONLINE_REVIEW,
        store_id="ST-INV",
        timestamp=ts,
        raw_text=text,
        provenance_tag="SYNTHETIC_DEV_ONLY",
    )
    raw_negative_non_safety = RawRecord(
        record_id=f"{rec_id}-NEG",
        source_channel=SourceChannel.APP_RATING,
        store_id="ST-INV",
        timestamp=ts,
        raw_text="Checkout queue dragged and shelf price tag differed from billing receipt",
        provenance_tag="SYNTHETIC_DEV_ONLY",
    )

    n_saf = normalize_record(raw_safety)
    n_neg = normalize_record(raw_negative_non_safety)
    pol_saf = evaluate_policy_guardrail(n_saf, cfg.safety_lexicons)
    pol_neg = evaluate_policy_guardrail(n_neg, cfg.safety_lexicons)

    assert pol_saf.policy_flag is True
    assert expected_domain in pol_saf.matched_categories
    assert pol_saf.final_severity == SeverityLevel.HIGH
    assert pol_saf.disposition == Disposition.HIGH_SAFETY_REVIEW
    assert pol_saf.verification_status == VerificationStatus.UNVERIFIED
    assert pol_saf.requires_human_review is True
    assert pol_neg.policy_flag is False

    preds = [
        PredictionOutput(
            record_id=rec_id,
            pred_issue=mispred_issue,
            issue_confidence=0.89,
            pred_severity=SeverityLevel.LOW,
            severity_confidence=0.82,
            actionability_prob=0.91,
            pred_actionable=True,
            model_version="qg1-invariant",
        ),
        PredictionOutput(
            record_id=f"{rec_id}-NEG",
            pred_issue="Pricing_Promotion_Error",
            issue_confidence=0.84,
            pred_severity=SeverityLevel.MEDIUM,
            severity_confidence=0.77,
            actionability_prob=0.79,
            pred_actionable=True,
            model_version="qg1-invariant",
        ),
    ]
    dedups = deduplicate_exact([raw_safety, raw_negative_non_safety], [n_saf, n_neg])
    # Deliberately supply completely non-significant statistical q_BY=0.94 to prove
    # statistical thresholds NEVER suppress a vol=1 safety trigger, while the isolated
    # ordinary negative review remains WATCHLIST (never OPERATIONAL_ESCALATION).
    anomalies = [
        AnomalySignal(
            store_id="ST-INV",
            region="South",
            issue_type=mispred_issue,
            horizon_start=ts,
            horizon_end=ts,
            observed_horizon_count=1,
            independent_report_count=1,
            distinct_channels=1,
            expected_rate_daily=0.25,
            exposure_weight=1.0,
            baseline_source="posterior_gamma_poisson",
            negbin_r=2.0,
            negbin_p=0.5,
            burst_p_value=0.88,
            burst_horizon_p_value=0.88,
            cusum_max_stat=0.2,
            cusum_p_value=0.92,
            combined_p_value=1.0,
            by_adjusted_q=0.94,
        ),
        AnomalySignal(
            store_id="ST-INV",
            region="South",
            issue_type="Pricing_Promotion_Error",
            horizon_start=ts,
            horizon_end=ts,
            observed_horizon_count=1,
            independent_report_count=1,
            distinct_channels=1,
            expected_rate_daily=0.25,
            exposure_weight=1.0,
            baseline_source="posterior_gamma_poisson",
            negbin_r=2.0,
            negbin_p=0.5,
            burst_p_value=0.88,
            burst_horizon_p_value=0.88,
            cusum_max_stat=0.2,
            cusum_p_value=0.92,
            combined_p_value=1.0,
            by_adjusted_q=0.94,
        ),
    ]

    escs = build_escalations(
        raw_records=[raw_safety, raw_negative_non_safety],
        stores_by_id=stores,
        policy_alerts=[pol_saf, pol_neg],
        predictions=preds,
        dedup_results=dedups,
        anomaly_signals=anomalies,
        routing_cfg=cfg.department_routing,
        stats_cfg=cfg.stats,
    )

    safety_escs = [e for e in escs if e.disposition == Disposition.HIGH_SAFETY_REVIEW]
    assert len(safety_escs) == 1
    se = safety_escs[0]
    assert se.owning_function == expected_owner
    assert se.pred_issue == mispred_issue
    assert se.pred_severity == SeverityLevel.LOW
    assert se.final_severity == SeverityLevel.HIGH
    assert se.verification_status == VerificationStatus.UNVERIFIED
    assert se.requires_human_review is True
    assert se.sla_target == "Immediate human safety triage required"

    op_escs = [e for e in escs if e.disposition == Disposition.OPERATIONAL_ESCALATION]
    assert op_escs == []
    pricing_escs = [e for e in escs if e.issue_type == "Pricing_Promotion_Error"]
    assert pricing_escs[0].disposition == Disposition.WATCHLIST
