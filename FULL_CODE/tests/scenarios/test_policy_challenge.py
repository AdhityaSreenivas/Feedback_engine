"""Pytest verification across all three separated Policy Guardrail challenge suites."""

from __future__ import annotations

from .policy_challenge_v2_suite import CANDIDATE_EVAL_TAG, evaluate_all_three_suites


def test_frozen_56_regression_and_v2_context_and_candidate_suites():
    res = evaluate_all_three_suites()

    # 1. Frozen 56-case v1 historical regression baseline (inputs unmodified)
    f56 = res["frozen_56_regression"]
    assert f56["provenance_tag"] == "SYNTHETIC_DEV_ONLY"
    assert f56["routing_errors"] == []
    assert f56["total_cases"] == 56
    assert f56["confusion_matrix"] == {"tp": 32, "fp": 0, "fn": 0, "tn": 24}
    for dom, dm in f56["per_domain_metrics"].items():
        assert dm["owner_exact"] == dm["tp"]

    # 2. v2 Context/Negation/Ambiguity Development Suite (Section 4 & 6 coverage)
    dev = res["v2_development_suite"]
    assert dev["provenance_tag"] == "SYNTHETIC_DEV_ONLY"
    assert dev["routing_errors"] == []
    assert dev["confusion_matrix"]["fn"] == 0
    assert dev["confusion_matrix"]["fp"] == 0

    # 3. Independent Candidate Evaluation Suite (NOT tuned against rules; honest FPs retained)
    cand = res["v2_candidate_evaluation"]
    assert cand["provenance_tag"] == CANDIDATE_EVAL_TAG
    assert cand["routing_errors"] == []
    assert cand["total_cases"] == 48
    assert cand["positive_cases"] == 28
    assert cand["overall_metrics"]["recall"] >= 0.90
    assert cand["overall_metrics"]["precision"] >= 0.80
    for dom, dm in cand["per_domain_metrics"].items():
        assert dm["support"] == 7
        assert dm["owner_exact"] == dm["tp"]
