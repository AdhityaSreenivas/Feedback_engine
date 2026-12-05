"""Negative Binomial posterior predictive burst detector and Poisson LLR CUSUM."""

from __future__ import annotations

from datetime import datetime, timedelta
import math
import numpy as np
from scipy.stats import nbinom, poisson

from feedback_engine.anomaly.baseline import GammaPosterior


def negbin_posterior_predictive_params(
    posterior: GammaPosterior,
    window_dates: list[datetime.date],
    weekday_factors: dict[int, float],
) -> tuple[float, float, float]:
    """Compute Negative Binomial (r, p) and total window exposure E_win.

    Parameterisation:
        r = alpha_{s,i,t}
        p = beta_{s,i,t} / (beta_{s,i,t} + E_win)
    """
    e_win = sum(
        posterior.exposure_weight * weekday_factors.get(d.weekday(), 1.0)
        for d in window_dates
    )
    r = float(posterior.alpha)
    p = float(posterior.beta / (posterior.beta + max(e_win, 1e-9)))
    p = float(np.clip(p, 1e-9, 1.0))
    return r, p, float(e_win)


def negbin_burst_p_value(
    observed_window_count: int,
    posterior: GammaPosterior,
    window_dates: list[datetime.date],
    weekday_factors: dict[int, float],
) -> tuple[float, float, float]:
    """Exact upper-tail P(Y >= C | NegBin(r, p)) plus (r, p) for logging."""
    r, p, _ = negbin_posterior_predictive_params(posterior, window_dates, weekday_factors)
    if observed_window_count <= 0:
        return 1.0, r, p
    p_val = float(nbinom.sf(observed_window_count - 1, r, p))
    return float(np.clip(p_val, 0.0, 1.0)), r, p


def plugin_poisson_burst_p_value_approximate(
    observed_window_count: int,
    posterior: GammaPosterior,
    window_dates: list[datetime.date],
    weekday_factors: dict[int, float],
) -> float:
    """APPROXIMATE fallback only: ignores posterior variance on low-count stores."""
    if observed_window_count <= 0:
        return 1.0
    e_win = sum(
        posterior.exposure_weight * weekday_factors.get(d.weekday(), 1.0)
        for d in window_dates
    )
    mu_plug = max(1e-9, e_win * (posterior.alpha / posterior.beta))
    return float(np.clip(poisson.sf(observed_window_count - 1, mu_plug), 0.0, 1.0))


def compute_poisson_cusum_series(
    daily_counts: list[int],
    daily_expected_rates: list[float],
    shift_multiplier_kappa: float = 3.5,
    min_mu0: float = 0.005,
) -> tuple[list[float], list[float], float]:
    """Compute Poisson LLR CUSUM statistic S_t (Lucas, 1985) and horizon max statistic.

    Returns:
        (s_series, k_series, max_cusum_stat)
    """
    if len(daily_counts) != len(daily_expected_rates):
        raise ValueError("daily_counts and daily_expected_rates must have equal length.")
    if shift_multiplier_kappa <= 1.0:
        raise ValueError("shift_multiplier_kappa must exceed 1.0.")

    s_val = 0.0
    s_series: list[float] = []
    k_series: list[float] = []
    log_kappa = math.log(shift_multiplier_kappa)

    for y_t, mu0_raw in zip(daily_counts, daily_expected_rates):
        mu0 = max(float(mu0_raw), min_mu0)
        mu1 = shift_multiplier_kappa * mu0
        k_t = (mu1 - mu0) / log_kappa
        s_val = max(0.0, s_val + float(y_t) - k_t)
        s_series.append(s_val)
        k_series.append(k_t)

    max_stat = max(s_series) if s_series else 0.0
    return s_series, k_series, float(max_stat)


def rolling_window_burst_series(
    horizon_dates: list[datetime.date],
    daily_counts: list[int],
    posterior: GammaPosterior,
    weekday_factors: dict[int, float],
    window_sizes: list[int],
) -> tuple[float, float, float, float]:
    """Compute rolling burst p-values over the fixed horizon.

    Returns:
        (min_burst_p_raw, latest_burst_p, latest_r, latest_p)
    """
    min_p = 1.0
    latest_p = 1.0
    latest_r = posterior.alpha
    latest_nb_p = 1.0

    n = len(horizon_dates)
    for w in window_sizes:
        if w <= 0 or w > n:
            continue
        for end_idx in range(w - 1, n):
            start_idx = end_idx - w + 1
            w_dates = horizon_dates[start_idx : end_idx + 1]
            c_win = sum(daily_counts[start_idx : end_idx + 1])
            pval, r_val, nb_p = negbin_burst_p_value(c_win, posterior, w_dates, weekday_factors)
            if pval < min_p:
                min_p = pval
            if end_idx == n - 1:
                latest_p = pval
                latest_r = r_val
                latest_nb_p = nb_p

    return float(min_p), float(latest_p), float(latest_r), float(latest_nb_p)
