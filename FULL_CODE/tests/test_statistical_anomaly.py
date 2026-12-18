"""Test Suites 11 & 12: Store-size exposure, Gamma-Poisson, NegBin, max-CUSUM, and BY FDR."""

import math
from datetime import datetime, timedelta

from scipy.stats import nbinom

from feedback_engine.anomaly import (
    GammaPosterior,
    apply_by_fdr,
    build_gamma_posterior,
    calibrate_horizon_pvalues_monte_carlo,
    combine_dependent_pvalues,
    compute_poisson_cusum_series,
    compute_store_exposure_weights,
    estimate_empirical_bayes_priors,
    estimate_weekday_factors,
    expected_daily_rate,
    negbin_burst_p_value,
    plugin_poisson_burst_p_value_approximate,
    rolling_window_burst_series,
    simulate_in_control_false_alarm_rate,
    validate_historical_baseline,
)
from feedback_engine.config import load_configs
from feedback_engine.contracts import StoreMasterRecord


def test_exposure_weights_weekday_normalization_and_cold_start():
    cfg = load_configs("configs")
    stores = [
        StoreMasterRecord(store_id="BIG", region="West", store_size=9000.0, store_format="flagship"),
        StoreMasterRecord(store_id="SMALL", region="West", store_size=1000.0, store_format="express"),
        StoreMasterRecord(store_id="NEW", region="West", store_size=2000.0, store_format="express"),
    ]
    weights = compute_store_exposure_weights(stores, cfg.exposure)
    assert math.isclose(weights["BIG"] / weights["SMALL"], 9.0, rel_tol=1e-6)

    # Weekday factors must average strictly to 1.0
    base_d = datetime(2026, 11, 2)  # Monday
    recs = [(base_d + timedelta(days=d), 10.0 if d % 7 >= 5 else 2.0) for d in range(14)]
    wf = estimate_weekday_factors(recs)
    assert math.isclose(sum(wf.values()) / 7.0, 1.0, rel_tol=1e-6)
    assert wf[5] > wf[0]

    # Cold-start store (< min_history_days) falls back to format/region prior with cold_start_status=True
    priors = estimate_empirical_bayes_priors(
        {("SMALL", "Cold_Chain_Failure"): (3.0, 10.0), ("BIG", "Cold_Chain_Failure"): (27.0, 90.0)},
        {s.store_id: s for s in stores},
    )
    post_new = build_gamma_posterior(
        store=stores[2],
        issue_type="Cold_Chain_Failure",
        history_start=base_d,
        history_end_exclusive=base_d + timedelta(days=2),  # < 7 days min_history_days
        daily_counts={},
        exposure_weights=weights,
        weekday_factors=wf,
        priors=priors,
        exposure_cfg=cfg.exposure,
        stats_cfg=cfg.stats,
    )
    assert post_new.cold_start_status is True
    assert post_new.baseline_source.startswith("prior_")


def test_negbin_exact_formula_and_cusum_recurrence():
    post = GammaPosterior(
        store_id="S-1",
        region="West",
        issue_type="Cold_Chain_Failure",
        alpha=2.0,
        beta=10.0,
        exposure_weight=1.0,
        cold_start_status=False,
        baseline_source="posterior_gamma_poisson",
        history_days=30,
    )
    wf = {d: 1.0 for d in range(7)}
    win_dates = [datetime(2026, 11, 20).date(), datetime(2026, 11, 21).date()]  # E_win = 2.0
    p_nb, r_val, p_val = negbin_burst_p_value(4, post, win_dates, wf)

    # Analytical verification: r=2.0, p=10/(10+2)=10/12
    expected_p = nbinom.sf(3, 2.0, 10.0 / 12.0)
    assert math.isclose(r_val, 2.0)
    assert math.isclose(p_val, 10.0 / 12.0)
    assert math.isclose(p_nb, expected_p, rel_tol=1e-9)

    # Approximate plug-in Poisson gives smaller tail probability because it ignores posterior variance
    p_approx = plugin_poisson_burst_p_value_approximate(4, post, win_dates, wf)
    assert p_approx < p_nb

    # CUSUM step recurrence check
    rates = [0.2, 0.2, 0.2, 0.2]
    counts = [0, 1, 2, 2]
    s_ser, k_ser, max_s = compute_poisson_cusum_series(counts, rates, shift_multiplier_kappa=3.5)
    k_expected = (0.7 - 0.2) / math.log(3.5)
    assert math.isclose(k_ser[0], k_expected, rel_tol=1e-9)
    assert s_ser[0] == 0.0
    assert math.isclose(s_ser[1], max(0.0, 1.0 - k_expected), rel_tol=1e-9)
    assert math.isclose(max_s, max(s_ser))


def test_combined_pvalue_by_fdr_and_in_control_simulation():
    post = GammaPosterior(
        store_id="S-LOW",
        region="West",
        issue_type="Cold_Chain_Failure",
        alpha=1.5,
        beta=15.0,
        exposure_weight=0.5,
        cold_start_status=False,
        baseline_source="posterior_gamma_poisson",
        history_days=30,
    )
    wf = {d: 1.0 for d in range(7)}
    h_dates = [datetime(2026, 11, 10).date() + timedelta(days=i) for i in range(10)]
    p_c, p_b = calibrate_horizon_pvalues_monte_carlo(
        observed_cusum_max=4.5,
        observed_min_burst_p=0.0005,
        posterior=post,
        horizon_dates=h_dates,
        weekday_factors=wf,
        window_sizes=[2, 3],
        n_simulations=200,
        seed=42,
    )
    assert 0.0 < p_c < 0.1
    assert 0.0 < p_b < 0.1
    p_comb = combine_dependent_pvalues(p_c, p_b)
    assert math.isclose(p_comb, min(1.0, 2.0 * min(p_c, p_b)))

    q_vals = apply_by_fdr([p_comb, 0.4, 0.7, 0.9])
    assert len(q_vals) == 4
    assert q_vals[0] <= q_vals[1]

    # Monte Carlo in-control check: FDR remains low when no planted spike exists
    mc_report = simulate_in_control_false_alarm_rate(
        [post],
        horizon_dates=h_dates,
        weekday_factors=wf,
        window_sizes=[2, 3],
        n_outer_trials=10,
        n_inner_mc=100,
        fdr_alpha=0.05,
        seed=42,
    )
    assert mc_report["empirical_false_discovery_fraction"] <= 0.15

    bval = validate_historical_baseline([(0.0, 0.1), (1.0, 0.2), (0.0, 0.15)])
    assert bval["n_obs"] == 3.0 and bval["mean_poisson_deviance"] >= 0.0


def test_adaptive_mc_and_burst_tail_enable_by_detection_across_50_hypotheses():
    # Regression test: previously n_sim=400 capped p_comb at 2/401, making BY q <= 0.05 unreachable for M>=15
    post = GammaPosterior(
        store_id="S-SPIKE",
        region="West",
        issue_type="Cold_Chain_Failure",
        alpha=2.0,
        beta=40.0,  # ~0.05 events/day
        exposure_weight=1.0,
        cold_start_status=False,
        baseline_source="posterior_gamma_poisson",
        history_days=30,
    )
    wf = {d: 1.0 for d in range(7)}
    h_dates = [datetime(2026, 11, 10).date() + timedelta(days=i) for i in range(14)]
    h_counts = [0] * 12 + [4, 3]  # 7 events in final 2 days vs ~0.10 expected!
    h_rates = [expected_daily_rate(post, d, wf) for d in h_dates]
    _, _, cusum_max = compute_poisson_cusum_series(h_counts, h_rates, shift_multiplier_kappa=3.5)
    min_bp, _, _, _ = rolling_window_burst_series(h_dates, h_counts, post, wf, [2, 3])
    p_c, p_b = calibrate_horizon_pvalues_monte_carlo(
        observed_cusum_max=cusum_max,
        observed_min_burst_p=min_bp,
        posterior=post,
        horizon_dates=h_dates,
        weekday_factors=wf,
        window_sizes=[2, 3],
        n_simulations=400,
        seed=42,
        n_hypotheses=50,
        fdr_alpha=0.05,
    )
    p_comb = combine_dependent_pvalues(p_c, p_b)
    q_vals = apply_by_fdr([p_comb] + [0.6] * 49)
    assert q_vals[0] <= 0.05


def test_eb_priors_no_stratum_shadowing_and_mean_preserving_bounds():
    """Verify fixed EB moments never shadow hierarchy with defaults or truncate high-rate means."""
    stores = [
        # 5 standard stores in West with high uniform rate ~1.5/day (would previously clip alpha=25, beta=50 -> 0.50!)
        StoreMasterRecord(store_id=f"STD-{i}", region="West", store_size=3000.0, store_format="standard")
        for i in range(5)
    ] + [
        # Single express store in South (undersized rf:South:express must NOT poison fallback with (0.5, 5.0))
        StoreMasterRecord(store_id="EXP-SOLO", region="South", store_size=500.0, store_format="express")
    ]
    stores_by_id = {s.store_id: s for s in stores}
    hist_stats = {
        (f"STD-{i}", "Billing_POS_Failure"): (30.0, 20.0)  # rate = 1.50/day each, zero between-store variance
        for i in range(5)
    }
    hist_stats[("EXP-SOLO", "Billing_POS_Failure")] = (3.0, 2.0)  # rate = 1.50/day

    priors = estimate_empirical_bayes_priors(hist_stats, stores_by_id, default_alpha=0.5, default_beta=5.0)

    # Single-store rf stratum must be omitted so fallback reaches global, never dummy (0.5, 5.0)
    assert ("rf:South:express", "Billing_POS_Failure") not in priors
    # Standard stratum (5 stores) and global (6 stores) preserve true mean_r = 1.50 without halving to 0.50
    for key in [("rf:West:standard", "Billing_POS_Failure"), ("global", "Billing_POS_Failure")]:
        a0, b0 = priors[key]
        assert math.isclose(a0 / b0, 1.50, rel_tol=1e-6)
        assert b0 <= 10.0 or math.isclose(a0, 25.0)

    # Cold-start solo express store inherits global prior (~1.50/day), NOT default dummy 0.10/day
    cfg = load_configs("configs")
    weights = compute_store_exposure_weights(stores, cfg.exposure)
    wf = {d: 1.0 for d in range(7)}
    base_d = datetime(2026, 11, 1)
    cold_post = build_gamma_posterior(
        store=stores[-1],
        issue_type="Billing_POS_Failure",
        history_start=base_d + timedelta(days=19),
        history_end_exclusive=base_d + timedelta(days=21),  # 2 days < min_history_days=7
        daily_counts={},
        exposure_weights=weights,
        weekday_factors=wf,
        priors=priors,
        exposure_cfg=cfg.exposure,
        stats_cfg=cfg.stats,
    )
    assert cold_post.cold_start_status is True
    assert cold_post.baseline_source == "prior_global_scaled"
    assert math.isclose(cold_post.alpha / cold_post.beta, 1.5 * cold_post.beta / (cold_post.beta + 0.0), rel_tol=0.15)
    assert (cold_post.alpha / cold_post.beta) > 1.0


def test_guard_band_and_horizon_excluded_from_baseline_and_weekday_estimates(tmp_path):
    """Spikes on guard-band days (including sub-day timestamps) and horizon never alter baselines."""
    from types import SimpleNamespace

    from feedback_engine.config import EngineConfig
    from feedback_engine.contracts import PredictionOutput, RawRecord, SeverityLevel, SourceChannel
    from feedback_engine.evaluation import run_level1_pipeline

    base_cfg = load_configs("configs")
    tax_2 = {
        **base_cfg.taxonomy,
        "issue_types": [
            {"id": "Cold_Chain_Failure", "description": "Cold chain", "default_severity_prior": "HIGH"},
            {"id": "Billing_POS_Failure", "description": "Billing", "default_severity_prior": "MEDIUM"},
        ],
    }
    stats_fast = {
        **base_cfg.stats,
        "multiple_testing": {**base_cfg.stats["multiple_testing"], "monte_carlo_null_simulations": 40},
    }
    cfg = EngineConfig(
        root_dir=base_cfg.root_dir,
        taxonomy=tax_2,
        department_routing=base_cfg.department_routing,
        safety_lexicons=base_cfg.safety_lexicons,
        exposure=base_cfg.exposure,
        model=base_cfg.model,
        stats=stats_fast,
        eval=base_cfg.eval,
    )

    class _MetaStub:
        issue_head = SimpleNamespace(classes_=["Cold_Chain_Failure", "Billing_POS_Failure"])

        def predict(self, norm_records, raw_records, actionability_threshold=0.65, heldout_store_ids=None):
            return [
                PredictionOutput(
                    record_id=r.record_id,
                    pred_issue=r.metadata["issue"],
                    issue_confidence=0.95,
                    pred_severity=SeverityLevel.MEDIUM,
                    severity_confidence=0.90,
                    actionability_prob=0.92,
                    pred_actionable=True,
                    model_version="stub-v1",
                )
                for r in raw_records
            ]

    stores = [
        StoreMasterRecord(store_id=f"GB-{i}", region="West", store_size=2000.0 + i * 500.0, store_format="standard")
        for i in range(4)
    ]
    t0 = datetime(2026, 11, 1, 18, 0)  # End-of-day hour so guard day start 08:00 < t_end_excl hour
    hist_recs = [
        RawRecord(
            record_id=f"HIST-{d}-{i}",
            source_channel=SourceChannel.APP_RATING,
            store_id=f"GB-{i}",
            timestamp=t0 + timedelta(days=d),
            raw_text="steady billing issue",
            metadata={"issue": "Billing_POS_Failure"},
        )
        for d in range(11)  # Nov 1..Nov 11; max_ts = Nov 28 18:00 -> horizon Nov 15..28, guard Nov 12..14
        for i in range(4)
    ]
    hor_tail = [
        RawRecord(
            record_id="HOR-END",
            source_channel=SourceChannel.APP_RATING,
            store_id="GB-0",
            timestamp=datetime(2026, 11, 28, 18, 0),
            raw_text="end of horizon anchor",
            metadata={"issue": "Cold_Chain_Failure"},
        )
    ]
    guard_and_horizon_spikes = [
        RawRecord(
            record_id=f"GUARD-{k}",
            source_channel=SourceChannel.ONLINE_REVIEW,
            store_id="GB-1",
            timestamp=datetime(2026, 11, 12 + (k % 3), 8, 0),  # guard band days 12, 13, 14 (08:00 < 18:00!)
            raw_text="guard band spike must not leak into history",
            metadata={"issue": "Billing_POS_Failure"},
        )
        for k in range(30)
    ] + [
        RawRecord(
            record_id=f"HOR-SPIKE-{k}",
            source_channel=SourceChannel.ONLINE_REVIEW,
            store_id="GB-1",
            timestamp=datetime(2026, 11, 26, 10, 0),
            raw_text="horizon outbreak must not leak into baseline",
            metadata={"issue": "Cold_Chain_Failure"},
        )
        for k in range(25)
    ]

    res_clean = run_level1_pipeline(
        hist_recs + hor_tail, stores, cfg, model_bundle=_MetaStub(), output_dir=tmp_path / "clean"
    )
    res_spiked = run_level1_pipeline(
        hist_recs + hor_tail + guard_and_horizon_spikes,
        stores,
        cfg,
        model_bundle=_MetaStub(),
        output_dir=tmp_path / "spiked",
    )

    clean_rates = {(a.store_id, a.issue_type): a.expected_rate_daily for a in res_clean["anomaly_signals"]}
    spiked_rates = {(a.store_id, a.issue_type): a.expected_rate_daily for a in res_spiked["anomaly_signals"]}
    assert clean_rates == spiked_rates


def test_validation_v2_estimands_distinctness_and_reproducibility():
    """Verify Validation v2 runner preserves estimand definitions, global-null equality, and determinism."""
    import importlib.util
    from pathlib import Path

    script_path = Path(__file__).resolve().parents[1] / "scripts" / "run_statistical_validation_v2.py"
    spec = importlib.util.spec_from_file_location("run_statistical_validation_v2_test", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    import sys

    sys.modules["run_statistical_validation_v2_test"] = mod
    spec.loader.exec_module(mod)

    cfg = load_configs("configs")
    stats_fast = {
        **cfg.stats,
        "multiple_testing": {**cfg.stats["multiple_testing"], "monte_carlo_null_simulations": 100},
    }

    gn_spec = mod.ScenarioSpec(
        scenario_id="UNIT-GN",
        suite="global_null",
        description="Unit global-null determinism & identity check",
        n_stores=6,
        n_categories=5,
        n_datasets=8,
        gamma_shape=6.0,
        gamma_rate=6.0,
        base_seed=91001,
        compute_delay=False,
    )
    res_a = mod.run_scenario(gn_spec, stats_fast, workers=1)
    res_b = mod.run_scenario(gn_spec, stats_fast, workers=1)
    assert res_a["thresholds"]["0.05"] == res_b["thresholds"]["0.05"]
    t05_gn = res_a["thresholds"]["0.05"]
    # Under global null, V == R so empirical FDR strictly equals FWER and >= per-hypothesis FAR
    assert math.isclose(t05_gn["empirical_fdr"], t05_gn["empirical_fwer"], rel_tol=1e-12)
    assert t05_gn["per_hypothesis_false_alert_rate"] <= t05_gn["empirical_fdr"] + 1e-12

    mx_spec = mod.ScenarioSpec(
        scenario_id="UNIT-MX",
        suite="mixed",
        description="Unit mixed-alternative check",
        n_stores=6,
        n_categories=5,
        n_datasets=6,
        n_strong_burst=2,
        n_strong_gradual=2,
        base_seed=91002,
        compute_delay=True,
    )
    res_mx = mod.run_scenario(mx_spec, stats_fast, workers=1)
    t05_mx = res_mx["thresholds"]["0.05"]
    assert t05_mx["TP"] + t05_mx["FN"] == 6 * 4
    assert t05_mx["FP"] + t05_mx["TN"] == 6 * 26
    assert 0.0 <= t05_mx["empirical_fdr"] <= 0.15
    assert t05_mx["recall"] >= 0.50
