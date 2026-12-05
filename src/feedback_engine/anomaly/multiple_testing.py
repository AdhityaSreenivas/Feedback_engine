"""Fixed-horizon Monte Carlo null calibration, dependence-valid combination, and BY FDR."""

from __future__ import annotations

import math
from datetime import datetime
import numpy as np
from scipy.stats import false_discovery_control, nbinom

from feedback_engine.anomaly.baseline import GammaPosterior, expected_daily_rate
from feedback_engine.anomaly.detectors import compute_poisson_cusum_series


def _sample_gamma_poisson_counts(
    posterior: GammaPosterior,
    daily_exposures: np.ndarray,
    n_simulations: int,
    seed: int,
) -> np.ndarray:
    """Sample Gamma-Poisson daily trajectory counts of shape (n_simulations, n_days)."""
    rng = np.random.default_rng(seed)
    lambdas = rng.gamma(shape=posterior.alpha, scale=1.0 / posterior.beta, size=n_simulations)
    sim_means = lambdas[:, None] * daily_exposures[None, :]
    return rng.poisson(lam=sim_means)


def _cusum_exceed_mask(
    sim_counts: np.ndarray,
    k_arr: np.ndarray,
    observed_cusum_max: float,
) -> np.ndarray:
    """Compute boolean mask of simulated trajectories attaining max-CUSUM >= observed."""
    n_simulations, n_days = sim_counts.shape
    s_vals = np.zeros(n_simulations, dtype=np.float64)
    max_s = np.zeros(n_simulations, dtype=np.float64)
    for t in range(n_days):
        s_vals = np.maximum(0.0, s_vals + sim_counts[:, t] - k_arr[t])
        max_s = np.maximum(max_s, s_vals)
    return max_s >= observed_cusum_max


def _run_mc_batch(
    observed_cusum_max: float,
    observed_min_burst_p: float,
    posterior: GammaPosterior,
    daily_exposures: np.ndarray,
    k_arr: np.ndarray,
    window_specs: list[tuple[int, int, float, float]],
    n_simulations: int,
    seed: int,
) -> tuple[int, int]:
    """Run vectorized Gamma-Poisson Monte Carlo null trajectories for CUSUM + burst."""
    n_days = len(daily_exposures)
    sim_counts = _sample_gamma_poisson_counts(posterior, daily_exposures, n_simulations, seed)

    prefix = np.zeros((n_simulations, n_days + 1), dtype=np.int64)
    prefix[:, 1:] = np.cumsum(sim_counts, axis=1)

    sim_min_burst_p = np.ones(n_simulations, dtype=np.float64)
    for start_idx, end_idx, r_val, nb_p in window_specs:
        c_win = prefix[:, end_idx + 1] - prefix[:, start_idx]
        pos_mask = c_win > 0
        if np.any(pos_mask):
            p_vals = np.ones(n_simulations, dtype=np.float64)
            p_vals[pos_mask] = nbinom.sf(c_win[pos_mask] - 1, r_val, nb_p)
            sim_min_burst_p = np.minimum(sim_min_burst_p, p_vals)

    burst_exceed = int(np.sum(sim_min_burst_p <= observed_min_burst_p))
    cusum_exceed = int(np.sum(_cusum_exceed_mask(sim_counts, k_arr, observed_cusum_max)))
    return cusum_exceed, burst_exceed


def compute_adaptive_mc_budget(
    n_hypotheses: int,
    fdr_alpha: float = 0.05,
    base_simulations: int = 400,
    safety_multiplier: int = 2,
) -> dict[str, int | float]:
    """Compute required CUSUM Monte Carlo resolution and budget for BY FDR rank-1 discovery."""
    m = max(int(n_hypotheses), 1)
    harmonic_m = sum(1.0 / i for i in range(1, m + 1))
    min_sims_rank1 = int(math.ceil(2.0 * m * harmonic_m / max(float(fdr_alpha), 1e-6))) if m > 1 else base_simulations
    max_budget = max(base_simulations, safety_multiplier * min_sims_rank1) if m > 1 else base_simulations
    min_p_cusum = 1.0 / (max_budget + 1.0)
    min_p_comb = min(1.0, 2.0 * min_p_cusum)
    min_q_by = min(1.0, min_p_comb * m * harmonic_m)
    return {
        "n_hypotheses": m,
        "harmonic_m": float(harmonic_m),
        "min_sims_rank1": min_sims_rank1,
        "max_mc_budget": max_budget,
        "min_attainable_p_cusum": float(min_p_cusum),
        "min_attainable_p_comb": float(min_p_comb),
        "min_attainable_q_by": float(min_q_by),
    }


def calibrate_horizon_pvalues_with_details(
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
    n_hypotheses: int = 1,
    fdr_alpha: float = 0.05,
) -> dict[str, float | int | bool]:
    """Calibrate max-CUSUM and overlapping rolling-window min-burst under Gamma-Poisson null.

    Uses Besag-Clifford sequential stopping (exceedance target h=25) with adaptive maximum
    CUSUM simulation budget scaled to `2 * ceil(2 * M * H_M / alpha)` so rank-1 BY alerts
    remain discoverable across realistic large hypothesis families (M up to 750+) without
    exhausting compute on non-tail nulls or inflating Type-I error.
    """
    if n_simulations <= 0:
        raise ValueError("n_simulations must be positive.")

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

    window_specs: list[tuple[int, int, float, float]] = []
    for w in window_sizes:
        if w <= 0 or w > n_days:
            continue
        for end_idx in range(w - 1, n_days):
            start_idx = end_idx - w + 1
            e_win = float(np.sum(daily_exposures[start_idx : end_idx + 1]))
            nb_p = float(np.clip(posterior.beta / (posterior.beta + max(e_win, 1e-9)), 1e-9, 1.0))
            window_specs.append((start_idx, end_idx, float(posterior.alpha), nb_p))

    budget_info = compute_adaptive_mc_budget(
        n_hypotheses=n_hypotheses,
        fdr_alpha=fdr_alpha,
        base_simulations=n_simulations,
    )
    max_mc_budget = int(budget_info["max_mc_budget"])
    besag_clifford_h = 25

    c_exc, b_exc = _run_mc_batch(
        observed_cusum_max,
        observed_min_burst_p,
        posterior,
        daily_exposures,
        k_arr,
        window_specs,
        n_simulations,
        seed,
    )

    p_burst_horizon = (1.0 + b_exc) / (n_simulations + 1.0)
    n_win = max(len(window_specs), 1)
    bonf_burst_bound = min(1.0, n_win * float(observed_min_burst_p))
    if bonf_burst_bound < p_burst_horizon:
        p_burst_horizon = bonf_burst_bound

    total_done = n_simulations
    stopped_early = False
    if n_hypotheses <= 1 or c_exc >= besag_clifford_h or max_mc_budget <= n_simulations:
        p_cusum = (1.0 + c_exc) / (total_done + 1.0)
        stopped_early = c_exc >= besag_clifford_h and n_hypotheses > 1
    else:
        batch_idx = 0
        p_cusum = -1.0
        while total_done < max_mc_budget:
            remaining = max_mc_budget - total_done
            batch_len = min(remaining, max(2000, total_done * 2), 50000)
            sim_counts = _sample_gamma_poisson_counts(
                posterior, daily_exposures, batch_len, seed + 100003 + batch_idx * 7919
            )
            exceed_mask = _cusum_exceed_mask(sim_counts, k_arr, observed_cusum_max)
            hits = int(np.sum(exceed_mask))
            if c_exc + hits >= besag_clifford_h:
                need = besag_clifford_h - c_exc
                stop_idx = int(np.flatnonzero(exceed_mask)[need - 1])
                stop_step = total_done + stop_idx + 1
                p_cusum = float(besag_clifford_h / stop_step)
                total_done = stop_step
                c_exc = besag_clifford_h
                stopped_early = True
                break
            c_exc += hits
            total_done += batch_len
            batch_idx += 1

        if p_cusum < 0.0:
            p_cusum = (1.0 + c_exc) / (total_done + 1.0)

    return {
        "p_cusum": float(np.clip(p_cusum, 0.0, 1.0)),
        "p_burst_horizon": float(np.clip(p_burst_horizon, 0.0, 1.0)),
        "cusum_sims_used": int(total_done),
        "cusum_exceedances": int(c_exc),
        "max_mc_budget": int(max_mc_budget),
        "besag_clifford_stopped": bool(stopped_early),
    }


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
    n_hypotheses: int = 1,
    fdr_alpha: float = 0.05,
) -> tuple[float, float]:
    """Return calibrated (p_cusum, p_burst_horizon) under Gamma-Poisson null."""
    details = calibrate_horizon_pvalues_with_details(
        observed_cusum_max=observed_cusum_max,
        observed_min_burst_p=observed_min_burst_p,
        posterior=posterior,
        horizon_dates=horizon_dates,
        weekday_factors=weekday_factors,
        window_sizes=window_sizes,
        shift_multiplier_kappa=shift_multiplier_kappa,
        min_mu0=min_mu0,
        n_simulations=n_simulations,
        seed=seed,
        n_hypotheses=n_hypotheses,
        fdr_alpha=fdr_alpha,
    )
    return float(details["p_cusum"]), float(details["p_burst_horizon"])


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
    false_discovery_props: list[float] = []
    per_hypothesis_rates: list[float] = []
    total_false_alerts = 0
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
                n_hypotheses=len(posteriors),
                fdr_alpha=fdr_alpha,
            )
            p_combs.append(combine_dependent_pvalues(pc, pb))

        q_vals = apply_by_fdr(p_combs)
        rejections = sum(q <= fdr_alpha for q in q_vals)
        total_false_alerts += rejections
        per_hypothesis_rates.append(rejections / len(q_vals))
        # Global null simulation: V = R, so V / max(R, 1) is 1.0 iff R > 0
        false_discovery_props.append(rejections / max(rejections, 1))
        if rejections > 0:
            any_false_alarm_trials += 1

    fdr_val = float(np.mean(false_discovery_props))
    fwer_val = float(any_false_alarm_trials / n_outer_trials)
    return {
        "n_outer_trials": float(n_outer_trials),
        "n_hypotheses_per_trial": float(len(posteriors)),
        "total_hypotheses_evaluated": float(n_outer_trials * len(posteriors)),
        "total_false_alerts": float(total_false_alerts),
        "datasets_with_false_alert": float(any_false_alarm_trials),
        "empirical_fdr": fdr_val,
        "empirical_family_wise_error_rate": fwer_val,
        "per_hypothesis_false_alert_rate": float(np.mean(per_hypothesis_rates)),
        "empirical_false_discovery_fraction": fdr_val,
    }
