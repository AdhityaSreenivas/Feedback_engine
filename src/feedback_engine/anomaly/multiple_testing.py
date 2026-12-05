"""Fixed-horizon Monte Carlo null calibration, dependence-valid combination, and BY FDR."""

from __future__ import annotations

import math
from datetime import datetime
import numpy as np
from scipy.stats import false_discovery_control, nbinom

from feedback_engine.anomaly.baseline import GammaPosterior, expected_daily_rate
from feedback_engine.anomaly.detectors import compute_poisson_cusum_series


def calibrate_horizon_pvalues_monte_carlo(
    observed_cusum_max: float,
    observed_min_burst_p: float,
    posterior: GammaPosterior,
    horizon_dates: list[datetime.date],
    weekday_factors: dict[int, float],
    window_sizes: list[int],
    shift_multiplier_kappa: float = 3.5,
    min_mu0: float = 0.005,
    n_simulations: int = 400,
    seed: int = 42,
) -> tuple[float, float]:
    """Calibrate max-CUSUM and overlapping rolling-window min-burst under Gamma-Poisson null.

    Samples lambda ~ Gamma(alpha, beta) per simulated trajectory so parameter uncertainty
    is reproduced accurately across the entire fixed horizon.
    """
    if n_simulations <= 0:
        raise ValueError("n_simulations must be positive.")

    rng = np.random.default_rng(seed)
    n_days = len(horizon_dates)
    daily_exposures = np.array(
        [posterior.exposure_weight * weekday_factors.get(d.weekday(), 1.0) for d in horizon_dates],
        dtype=np.float64,
    )
    expected_rates = [
        expected_daily_rate(posterior, d, weekday_factors) for d in horizon_dates
    ]

    mu0_arr = np.maximum(np.asarray(expected_rates, dtype=np.float64), min_mu0)
    k_arr = (shift_multiplier_kappa * mu0_arr - mu0_arr) / math.log(shift_multiplier_kappa)

    # Precompute Negative Binomial (r, p) per rolling (w, end_idx) for fast vectorized sf lookups
    window_specs: list[tuple[int, int, float, float]] = []
    for w in window_sizes:
        if w <= 0 or w > n_days:
            continue
        for end_idx in range(w - 1, n_days):
            start_idx = end_idx - w + 1
            e_win = float(np.sum(daily_exposures[start_idx : end_idx + 1]))
            nb_p = float(np.clip(posterior.beta / (posterior.beta + max(e_win, 1e-9)), 1e-9, 1.0))
            window_specs.append((start_idx, end_idx, float(posterior.alpha), nb_p))

    # Sample latent rate lambda^(b) ~ Gamma(shape=alpha, scale=1/beta)
    lambdas = rng.gamma(shape=posterior.alpha, scale=1.0 / posterior.beta, size=n_simulations)
    sim_means = lambdas[:, None] * daily_exposures[None, :]
    sim_counts = rng.poisson(lam=sim_means)

    # Max CUSUM over horizon for each simulation
    cusum_exceed = 0
    burst_min_p_exceed = 0

    # Precompute prefix sums for fast rolling window counts
    prefix = np.zeros((n_simulations, n_days + 1), dtype=np.int64)
    prefix[:, 1:] = np.cumsum(sim_counts, axis=1)

    sim_min_burst_p = np.ones(n_simulations, dtype=np.float64)
    for start_idx, end_idx, r_val, nb_p in window_specs:
        c_win = prefix[:, end_idx + 1] - prefix[:, start_idx]
        # Compute sf only where c_win > 0
        pos_mask = c_win > 0
        if np.any(pos_mask):
            p_vals = np.ones(n_simulations, dtype=np.float64)
            p_vals[pos_mask] = nbinom.sf(c_win[pos_mask] - 1, r_val, nb_p)
            sim_min_burst_p = np.minimum(sim_min_burst_p, p_vals)

    burst_min_p_exceed = int(np.sum(sim_min_burst_p <= observed_min_burst_p))

    for b in range(n_simulations):
        s_val = 0.0
        max_s = 0.0
        row = sim_counts[b]
        for t in range(n_days):
            s_val = max(0.0, s_val + float(row[t]) - float(k_arr[t]))
            if s_val > max_s:
                max_s = s_val
        if max_s >= observed_cusum_max:
            cusum_exceed += 1

    # Add-one Monte Carlo p-value correction (Phipson & Smyth, 2010)
    p_cusum = (1.0 + cusum_exceed) / (n_simulations + 1.0)
    p_burst_horizon = (1.0 + burst_min_p_exceed) / (n_simulations + 1.0)
    return float(np.clip(p_cusum, 0.0, 1.0)), float(np.clip(p_burst_horizon, 0.0, 1.0))


def combine_dependent_pvalues(p_cusum: float, p_burst_horizon: float) -> float:
    """Dependence-valid Bonferroni factor-2 combination: min(1, 2 * min(p1, p2))."""
    return float(min(1.0, 2.0 * min(float(p_cusum), float(p_burst_horizon))))


def apply_by_fdr(combined_pvalues: list[float]) -> list[float]:
    """Apply Benjamini-Yekutieli (BY) FDR control across the fixed-horizon hypothesis family."""
    if not combined_pvalues:
        return []
    arr = np.clip(np.asarray(combined_pvalues, dtype=np.float64), 0.0, 1.0)
    q_vals = false_discovery_control(arr, method="by")
    return [float(q) for q in q_vals]


def simulate_in_control_false_alarm_rate(
    posteriors: list[GammaPosterior],
    horizon_dates: list[datetime.date],
    weekday_factors: dict[int, float],
    window_sizes: list[int],
    shift_multiplier_kappa: float = 3.5,
    min_mu0: float = 0.005,
    n_outer_trials: int = 20,
    n_inner_mc: int = 200,
    fdr_alpha: float = 0.05,
    seed: int = 42,
) -> dict[str, float]:
    """Run Monte Carlo in-control check to measure empirical false-alarm & FDR behavior."""
    if not posteriors:
        return {"empirical_fdr_mean": 0.0, "empirical_family_wise_rate": 0.0}

    rng = np.random.default_rng(seed)
    n_days = len(horizon_dates)
    false_alarm_fractions: list[float] = []
    any_false_alarm_trials = 0

    for trial in range(n_outer_trials):
        p_combs: list[float] = []
        for idx, post in enumerate(posteriors):
            daily_exp = np.array(
                [post.exposure_weight * weekday_factors.get(d.weekday(), 1.0) for d in horizon_dates],
                dtype=np.float64,
            )
            lam = rng.gamma(shape=post.alpha, scale=1.0 / post.beta)
            counts = [int(x) for x in rng.poisson(lam=lam * daily_exp)]
            exp_rates = [expected_daily_rate(post, d, weekday_factors) for d in horizon_dates]
            _, _, max_s = compute_poisson_cusum_series(
                counts, exp_rates, shift_multiplier_kappa=shift_multiplier_kappa, min_mu0=min_mu0
            )
            # Compute min rolling burst p
            min_bp = 1.0
            for w in window_sizes:
                if w <= 0 or w > n_days:
                    continue
                for end_i in range(w - 1, n_days):
                    st_i = end_i - w + 1
                    c_w = sum(counts[st_i : end_i + 1])
                    if c_w > 0:
                        e_w = float(np.sum(daily_exp[st_i : end_i + 1]))
                        nb_p = float(np.clip(post.beta / (post.beta + max(e_w, 1e-9)), 1e-9, 1.0))
                        pv = float(nbinom.sf(c_w - 1, post.alpha, nb_p))
                        if pv < min_bp:
                            min_bp = pv
            pc, pb = calibrate_horizon_pvalues_monte_carlo(
                observed_cusum_max=max_s,
                observed_min_burst_p=min_bp,
                posterior=post,
                horizon_dates=horizon_dates,
                weekday_factors=weekday_factors,
                window_sizes=window_sizes,
                shift_multiplier_kappa=shift_multiplier_kappa,
                min_mu0=min_mu0,
                n_simulations=n_inner_mc,
                seed=seed + trial * 1000 + idx,
            )
            p_combs.append(combine_dependent_pvalues(pc, pb))

        q_vals = apply_by_fdr(p_combs)
        rejections = sum(q <= fdr_alpha for q in q_vals)
        false_alarm_fractions.append(rejections / len(q_vals))
        if rejections > 0:
            any_false_alarm_trials += 1

    return {
        "n_outer_trials": float(n_outer_trials),
        "n_hypotheses_per_trial": float(len(posteriors)),
        "empirical_false_discovery_fraction": float(np.mean(false_alarm_fractions)),
        "empirical_family_wise_error_rate": float(any_false_alarm_trials / n_outer_trials),
    }
