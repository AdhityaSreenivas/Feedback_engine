"""Test Suites 11 & 12: Store-size exposure, Gamma-Poisson, NegBin, max-CUSUM, and BY FDR."""

from datetime import datetime, timedelta
import math
import numpy as np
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
