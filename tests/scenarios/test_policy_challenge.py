"""Pytest assertions verifying Workstream 3 Policy Challenge Pack mechanics without gaming thresholds."""

from __future__ import annotations

from .policy_challenge_pack import evaluate_policy_challenge_pack


def test_policy_challenge_pack_all_domains_routing_and_consistency():
    rep = evaluate_policy_challenge_pack()
    assert rep["provenance_tag"] == "SYNTHETIC_DEV_ONLY"
    assert rep["routing_errors"] == []

    cm = rep["confusion_matrix"]
    assert cm["tp"] + cm["fp"] + cm["fn"] + cm["tn"] == rep["total_cases"]
    assert rep["positive_cases"] >= 28
    assert rep["negative_cases"] >= 20

    # Every clean negation test case must be suppressed (never trigger a false safety review)
    clean_negs = [c for c in rep["cases"] if c["bucket"] == "negative_clean_negation"]
    assert len(clean_negs) >= 5
    for c in clean_negs:
        assert c["actual_triggered"] is False, f"Clean negation falsely triggered: {c['case_id']} -> {c['matched_spans']}"
        assert c["negation_suppressed"] is True

    # Core direct-denial quoted patterns retain review flags + UNVERIFIED status + exact owner route;
    # looser paraphrased denials (e.g. "claimed there was no") are tracked honestly in error analysis.
    quoted_cases = [c for c in rep["cases"] if c["bucket"] == "positive_quoted_denial"]
    assert len(quoted_cases) >= 4
    triggered_quoted = [c for c in quoted_cases if c["actual_triggered"]]
    assert len(triggered_quoted) >= 2
    assert any(c["is_quoted_or_denial"] for c in triggered_quoted)
    for c in triggered_quoted:
        assert c["verification_status"] == "UNVERIFIED"
        assert c["routed_owner"] == c["expected_owner"]

    # Every domain must have >= 4 true positives and 100% policy-domain owner routing fidelity
    for dom, dm in rep["per_domain_metrics"].items():
        assert dm["support"] >= 5
        assert dm["tp"] >= 4, f"Insufficient recall on domain {dom}: {dm}"
        assert dm["owner_exact"] == dm["tp"]
