"""Deterministic pytest suite covering Workstream 2 Scenarios A through H."""

from __future__ import annotations

from .challenge_suite import (
    evaluate_all_scenarios,
    run_stochastic_statistical_benchmark,
)


def test_incident_challenge_scenarios_a_through_h(tmp_path):
    res = evaluate_all_scenarios(tmp_dir=tmp_path)
    assert res["provenance_tag"] == "SYNTHETIC_DEV_ONLY"
    for name, passed in res["checks"].items():
        assert passed is True, f"Scenario check failed: {name} -> details={res['details']}"


def test_stochastic_statistical_challenge_controls_false_alarms():
    rep = run_stochastic_statistical_benchmark(n_seeds=6, n_stores=6, n_categories=4, n_mc=400, seed=42)
    assert rep["provenance_tag"] == "SYNTHETIC_DEV_ONLY"
    assert rep["detection_rate"] >= 0.75
    assert rep["empirical_fdr"] <= 0.15
    assert rep["per_hypothesis_false_alert_rate"] <= 0.05
