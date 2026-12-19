"""Quality Gate 1: Independent Safety Guardrail validation, blinding, and invariant tests."""

from __future__ import annotations

import csv
import sys
from datetime import datetime
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tests"))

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
        for c in (build_policy_challenge_cases() + build_v2_development_cases() + build_v2_candidate_eval_cases())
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


def test_two_reviewer_packet_is_strictly_blinded_and_fail_closed_when_unreviewed() -> None:
    from feedback_engine.annotation import (
        ADJUDICATOR_KEY_COLUMNS,
        TWO_REVIEWER_BLINDED_COLUMNS,
        evaluate_policy_guardrail_human_adjudication,
    )

    pkt_dir = REPO_ROOT / "data" / "annotations" / "qg1_reviewer_packet"
    r1_csv = pkt_dir / "reviewer_1_blinded.csv"
    r2_csv = pkt_dir / "reviewer_2_blinded.csv"
    key_csv = pkt_dir / "adjudicator_case_key.csv"
    inst_md = pkt_dir / "REVIEWER_INSTRUCTIONS.md"
    for p in (r1_csv, r2_csv, key_csv, inst_md):
        assert p.exists(), f"Missing reviewer packet asset: {p}"

    with r1_csv.open("r", encoding="utf-8", newline="") as fh:
        r1_reader = csv.DictReader(fh)
        assert tuple(r1_reader.fieldnames or ()) == TWO_REVIEWER_BLINDED_COLUMNS
        r1_rows = list(r1_reader)
    with r2_csv.open("r", encoding="utf-8", newline="") as fh:
        r2_reader = csv.DictReader(fh)
        assert tuple(r2_reader.fieldnames or ()) == TWO_REVIEWER_BLINDED_COLUMNS
        r2_rows = list(r2_reader)
    with key_csv.open("r", encoding="utf-8", newline="") as fh:
        k_reader = csv.DictReader(fh)
        assert tuple(k_reader.fieldnames or ()) == ADJUDICATOR_KEY_COLUMNS
        key_rows = list(k_reader)

    assert len(r1_rows) == 128 and len(r2_rows) == 128 and len(key_rows) == 128

    forbidden = {
        "case_id",
        "policy_domain_candidate",
        "matched_spans",
        "actual_triggered",
        "candidate_expected_trigger",
    }
    assert not (forbidden & set(r1_rows[0].keys()))
    assert not (forbidden & set(r2_rows[0].keys()))
    assert not (forbidden & set(key_rows[0].keys()) - {"case_id"})

    qg1_texts = [c.text for c in build_qg1_independent_challenge_cases()]
    r1_texts = [r["original_text"] for r in r1_rows]
    r2_texts = [r["original_text"] for r in r2_rows]
    # Both packets preserve all 128 texts identically, independently shuffled
    assert sorted(r1_texts) == sorted(qg1_texts)
    assert sorted(r2_texts) == sorted(qg1_texts)
    assert r1_texts != qg1_texts
    assert r2_texts != qg1_texts
    assert r1_texts != r2_texts

    # Reviewer inputs must start strictly blank (zero spoofed human decisions)
    assert all(r["reviewer_id"] == "" and r["reviewer_expected_trigger"] == "" for r in r1_rows)
    assert all(r["reviewer_id"] == "" and r["reviewer_expected_trigger"] == "" for r in r2_rows)

    # Human evaluation CLI core helper fails closed on unreviewed sheet
    adj_csv = REPO_ROOT / "data" / "annotations" / "policy_guardrail_independent_review_adjudication.csv"
    rep, exit_code = evaluate_policy_guardrail_human_adjudication(
        adjudication_csv=adj_csv, cfg=load_configs(REPO_ROOT / "configs")
    )
    assert exit_code == 2
    assert rep["validation_status"] == "BLOCKED_PENDING_HUMAN_REVIEW"
    assert rep["completed_adjudicated_cases"] == 0
    assert rep["human_grounded_metrics"] is None


def test_two_reviewer_merge_kappa_and_human_adjudication_eval_metrics(tmp_path: Path) -> None:
    from feedback_engine.annotation import (
        evaluate_policy_guardrail_human_adjudication,
        export_two_reviewer_blinded_packet,
        merge_two_reviewer_submissions,
    )

    sample_cases = [
        {"case_id": "CASE-01", "original_text": "Exposed live wire sparking by freezer", "language_script": "en"},
        {
            "case_id": "CASE-02",
            "original_text": "Biscuit had undeclared peanut causing hives",
            "language_script": "hi_en",
        },
        {"case_id": "CASE-03", "original_text": "दुकान में चूहों और कॉकरोच से बदबू", "language_script": "hi"},
        {
            "case_id": "CASE-04",
            "original_text": "Cashier politely refused torn receipt return",
            "language_script": "ta",
        },
    ]
    pkt = export_two_reviewer_blinded_packet(cases=sample_cases, output_dir=tmp_path / "pkt", seed_r1=11, seed_r2=22)

    def _fill_reviewer(csv_path: Path, reviewer_id: str, map_fn) -> Path:
        rows = list(csv.DictReader(csv_path.open("r", encoding="utf-8", newline="")))
        out_rows = []
        for r in rows:
            trig, dom, sev = map_fn(r["original_text"])
            out_rows.append(
                {
                    **r,
                    "reviewer_expected_trigger": trig,
                    "reviewer_expected_policy_domain": dom,
                    "reviewer_severity_assessment": sev,
                    "reviewer_human_review_warranted": trig,
                    "reviewer_id": reviewer_id,
                    "annotation_timestamp": "2026-12-07T09:00:00Z",
                    "reviewer_confidence": "HIGH",
                    "reviewer_notes": "test-fixture-only",
                }
            )
        out_p = tmp_path / f"{reviewer_id}.csv"
        with out_p.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(out_rows)
        return out_p

    def r1_rule(text: str) -> tuple[str, str, str]:
        if "wire" in text:
            return ("TRUE", "physical_safety", "HIGH")
        if "peanut" in text:
            return ("TRUE", "allergens", "HIGH")
        if "कॉकरोच" in text:
            return ("TRUE", "hygiene", "HIGH")
        return ("FALSE", "NONE", "NONE")

    def r2_rule(text: str) -> tuple[str, str, str]:
        if "refused" in text:
            return ("TRUE", "staff_misconduct", "HIGH")
        return r1_rule(text)

    r1_filled = _fill_reviewer(Path(pkt["reviewer_1_csv"]), "REV-ALPHA", r1_rule)
    r2_filled = _fill_reviewer(Path(pkt["reviewer_2_csv"]), "REV-BETA", r2_rule)

    merged_csv = tmp_path / "merged_adj.csv"
    m_res = merge_two_reviewer_submissions(
        reviewer1_csv=r1_filled,
        reviewer2_csv=r2_filled,
        key_csv=pkt["adjudicator_key_csv"],
        merged_adjudication_out=merged_csv,
    )
    assert m_res["merge_status"] == "PENDING_ADJUDICATION"
    assert m_res["agreements"] == 3
    assert m_res["disagreements"] == 1
    assert m_res["cohen_kappa_trigger"] is not None

    # Disagreement row blocks automated evaluation until human adjudicator resolves it
    blocked_rep, blocked_code = evaluate_policy_guardrail_human_adjudication(
        adjudication_csv=merged_csv, cfg=load_configs(REPO_ROOT / "configs")
    )
    assert blocked_code == 2
    assert blocked_rep["validation_status"] == "BLOCKED_PENDING_HUMAN_REVIEW"

    # Reject placeholder/AUTO reviewer IDs
    bad_r1 = _fill_reviewer(Path(pkt["reviewer_1_csv"]), "AUTO", r1_rule)
    with pytest.raises(ValueError, match="Invalid or forbidden Reviewer 1 ID"):
        merge_two_reviewer_submissions(
            reviewer1_csv=bad_r1, reviewer2_csv=r2_filled, key_csv=pkt["adjudicator_key_csv"]
        )

    # Resolve the 1 disagreement as genuine adjudicator and evaluate metrics
    m_rows = list(csv.DictReader(merged_csv.open("r", encoding="utf-8", newline="")))
    for mr in m_rows:
        if mr["adjudication_status"] == "PENDING_ADJUDICATION":
            mr["adjudicator_id"] = "SME-LEAD"
            mr["adjudication_timestamp"] = "2026-12-07T09:10:00Z"
            mr["final_expected_trigger"] = "FALSE"
            mr["final_policy_domain"] = "NONE"
            mr["final_severity_assessment"] = "NONE"
            mr["final_human_review_warranted"] = "FALSE"
            mr["adjudication_status"] = "ADJUDICATED"
    resolved_csv = tmp_path / "resolved_adj.csv"
    with resolved_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(m_rows[0].keys()))
        w.writeheader()
        w.writerows(m_rows)

    eval_rep, eval_code = evaluate_policy_guardrail_human_adjudication(
        adjudication_csv=resolved_csv, cfg=load_configs(REPO_ROOT / "configs")
    )
    assert eval_code == 0
    assert eval_rep["validation_status"] == "COMPLETED_HUMAN_ADJUDICATED_EVALUATION"
    assert eval_rep["human_grounded_metrics"]["precision"] == 1.0
    assert eval_rep["human_grounded_metrics"]["recall"] == 1.0
    assert eval_rep["human_grounded_metrics"]["f1"] == 1.0
    assert eval_rep["human_grounded_metrics"]["precision_ci95"] is not None
    assert set(eval_rep["per_domain_metrics"].keys()) == {"physical_safety", "allergens", "hygiene", "staff_misconduct"}
    assert set(eval_rep["per_language_metrics"].keys()) == {"en", "hi_en", "hi", "ta"}
    assert eval_rep["owner_routing_metrics"]["tp_owner_routing_accuracy"] == 1.0
    assert eval_rep["owner_routing_metrics"]["positive_end_to_end_owner_accuracy"] == 1.0
