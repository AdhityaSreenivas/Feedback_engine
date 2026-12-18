#!/usr/bin/env python3
"""Statistical Validation v2: Production Threshold, Mixed Alternatives, and FDR/FWER Analysis.

Strictly evaluates Stage 5 statistical anomaly surveillance (Gamma-Poisson EB baseline,
NegBin posterior predictive bursts, Poisson LLR CUSUM, Besag-Clifford adaptive MC,
Bonferroni factor-2 combination, and Benjamini-Yekutieli FDR control) at the configured
production threshold (`q_BY <= 0.05`) plus secondary diagnostics (`0.01`, `0.15`).

All datasets are `SYNTHETIC_DEV_ONLY` parametric simulations using independent
`SeedSequence`-derived RNGs and full a priori `|S| x |I|` hypothesis families.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import resource
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import scipy
import yaml

from feedback_engine.anomaly import (
    GammaPosterior,
    apply_by_fdr,
    build_gamma_posterior,
    calibrate_horizon_pvalues_with_details,
    combine_dependent_pvalues,
    compute_adaptive_mc_budget,
    compute_poisson_cusum_series,
    compute_store_exposure_weights,
    estimate_empirical_bayes_priors,
    estimate_weekday_factors,
    expected_daily_rate,
    rolling_window_burst_series,
)
from feedback_engine.config import load_configs
from feedback_engine.contracts import StoreMasterRecord

# Deterministic weekday curve (mean strictly 1.0 over 7 weekdays)
DEFAULT_WEEKDAY_CURVE: dict[int, float] = {
    0: 0.70,
    1: 0.78,
    2: 0.85,
    3: 0.95,
    4: 1.15,
    5: 1.52,
    6: 1.05,
}
FLAT_WEEKDAY_CURVE: dict[int, float] = {d: 1.0 for d in range(7)}


def wilson_ci(successes: int, total: int, z: float = 1.959963984540054) -> tuple[float, float]:
    """Return 95% Wilson score confidence interval for Binomial proportion."""
    if total <= 0:
        return (0.0, 0.0)
    p = successes / total
    z2 = z * z
    denom = 1.0 + z2 / total
    center = (p + z2 / (2.0 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * total)) / total)) / denom
    return (float(max(0.0, center - half)), float(min(1.0, center + half)))


def mean_ci_95(values: list[float]) -> dict[str, float]:
    """Return mean, SD, Monte Carlo SE, and clipped normal-approx 95% CI over independent trials."""
    n = len(values)
    if n == 0:
        return {"mean": 0.0, "sd": 0.0, "se": 0.0, "ci_low": 0.0, "ci_high": 0.0}
    arr = np.asarray(values, dtype=np.float64)
    mean = float(np.mean(arr))
    if n == 1:
        return {"mean": mean, "sd": 0.0, "se": 0.0, "ci_low": mean, "ci_high": mean}
    sd = float(np.std(arr, ddof=1))
    se = float(sd / math.sqrt(n))
    half = 1.959963984540054 * se
    return {
        "mean": mean,
        "sd": sd,
        "se": se,
        "ci_low": float(max(0.0, mean - half)),
        "ci_high": float(min(1.0, mean + half)),
    }


def _peak_rss_mib() -> float:
    """Return peak process RSS in MiB (macOS reports ru_maxrss in bytes; Linux in KiB)."""
    ru = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    ru_child = float(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)
    peak = max(ru, ru_child)
    if sys.platform == "darwin":
        return peak / (1024.0 * 1024.0)
    return peak / 1024.0


def build_stores(n_stores: int, cold_start_fraction: float = 0.0) -> tuple[list[StoreMasterRecord], set[str]]:
    """Construct balanced multi-region, multi-format synthetic store master."""
    stores: list[StoreMasterRecord] = []
    n_cold = int(round(n_stores * cold_start_fraction))
    for i in range(n_stores):
        mod4 = i % 4
        if mod4 == 0:
            fmt, size = "express", 500.0
        elif i % 2 == 1:
            fmt, size = "standard", 3000.0
        else:
            fmt, size = "flagship", 8500.0
        region = "West" if i < max(1, n_stores // 2) else "South"
        stores.append(
            StoreMasterRecord(
                store_id=f"VAL-S-{i:02d}",
                region=region,
                store_size=size,
                store_format=fmt,
                city_tier="tier_1" if fmt == "flagship" else "tier_2",
            )
        )
    # Assign cold-start deterministically across indices striding store formats evenly
    cold_ids: set[str] = set()
    if n_cold > 0:
        step = max(1, n_stores // n_cold)
        for idx in range(0, n_stores, step):
            if len(cold_ids) < n_cold:
                cold_ids.add(stores[idx].store_id)
    return stores, cold_ids


@dataclass(frozen=True)
class ScenarioSpec:
    scenario_id: str
    suite: str  # "global_null" or "mixed"
    description: str
    n_stores: int
    n_categories: int
    n_datasets: int
    gamma_shape: float = 1.5
    gamma_rate: float = 10.0
    hist_days: int = 21
    guard_days: int = 3
    horizon_days: int = 14
    weekday_variation: bool = True
    cold_start_fraction: float = 0.0
    cold_start_hist_days: int = 2
    corr_store_shape: float | None = None
    corr_cat_shape: float | None = None
    daily_overdisp_phi: float | None = None
    # Mixed-alternative parameters
    n_strong_burst: int = 0
    n_strong_gradual: int = 0
    n_weak_boundary: int = 0
    correlated_cluster_shocks: int = 0  # clusters of 3 categories in same store
    plant_in_cold_start: bool = False
    base_seed: int = 20261206
    compute_delay: bool = True
    max_delay_samples_per_trial: int = 25


def _inject_incident_spec(
    rng: np.random.Generator,
    kind: str,
    base_mu_func,
    w_s: float,
    horizon_dates: list[date],
    extra_daily: np.ndarray,
) -> tuple[int, str, str]:
    """Mutate extra_daily (Poisson increment means) for one planted alternative."""
    n_h = len(horizon_dates)
    scale_w = max(w_s, 0.38)
    if kind == "strong_burst":
        onset = 10 if n_h >= 13 else max(0, n_h - 3)
        days = range(onset, min(onset + 3, n_h))
        for di in days:
            mu0 = base_mu_func(di)
            extra_daily[di] += max(7.5 * mu0, 3.8 * scale_w)
        return onset, "strong", "sudden_burst"
    if kind == "strong_gradual":
        onset = 6 if n_h >= 14 else max(0, n_h // 2 - 1)
        span = max(1, n_h - onset)
        for idx_k, di in enumerate(range(onset, n_h)):
            ramp = (idx_k + 1) / span
            mu0 = base_mu_func(di)
            extra_daily[di] += max(5.8 * ramp * mu0, 2.7 * ramp * scale_w)
        return onset, "strong", "gradual_drift"
    if kind == "weak_boundary":
        # Choose either mild 3-day burst or mild 7-day drift near detection boundary (~35-60% recall at M=300, q<=0.05)
        if rng.random() < 0.5:
            onset = 9 if n_h >= 12 else max(0, n_h - 3)
            for di in range(onset, min(onset + 3, n_h)):
                mu0 = base_mu_func(di)
                extra_daily[di] += max(2.8 * mu0, 1.50 * scale_w)
            return onset, "weak", "weak_burst"
        onset = 5 if n_h >= 14 else max(0, n_h // 3)
        span = max(1, n_h - onset)
        for idx_k, di in enumerate(range(onset, n_h)):
            ramp = 0.5 + 0.5 * ((idx_k + 1) / span)
            mu0 = base_mu_func(di)
            extra_daily[di] += max(2.5 * ramp * mu0, 1.05 * ramp * scale_w)
        return onset, "weak", "weak_drift"
    raise ValueError(f"Unknown incident kind: {kind}")


def _prefix_detection_day(
    *,
    post: GammaPosterior,
    h_counts: list[int],
    horizon_dates: list[date],
    wf_est: dict[int, float],
    window_sizes: list[int],
    kappa: float,
    min_mu0: float,
    n_mc: int,
    n_hypotheses: int,
    fdr_alpha: float,
    by_cutoff_p: float,
    onset_idx: int,
    seed: int,
) -> float:
    """Find earliest day t >= onset_idx where prefix [0..t] crosses trial BY significance."""
    n_h = len(horizon_dates)
    for t in range(onset_idx, n_h):
        sub_dates = horizon_dates[: t + 1]
        sub_counts = h_counts[: t + 1]
        # Analytical rolling-window Bonferroni bound check first (exact O(1))
        n_win = sum(max(0, (t + 1) - w + 1) for w in window_sizes if w > 0)
        min_bp, _, _, _ = rolling_window_burst_series(sub_dates, sub_counts, post, wf_est, window_sizes)
        bonf_b = min(1.0, max(n_win, 1) * min_bp)
        if min(1.0, 2.0 * bonf_b) <= by_cutoff_p:
            return float(t - onset_idx)

    # Otherwise binary-search sequential prefix CUSUM + burst MC across [onset_idx, n_h - 1]
    lo, hi = onset_idx, n_h - 1
    best_t = hi
    while lo <= hi:
        mid = (lo + hi) // 2
        sub_dates = horizon_dates[: mid + 1]
        sub_counts = h_counts[: mid + 1]
        sub_rates = [expected_daily_rate(post, d, wf_est) for d in sub_dates]
        _, _, cm = compute_poisson_cusum_series(sub_counts, sub_rates, shift_multiplier_kappa=kappa, min_mu0=min_mu0)
        mbp, _, _, _ = rolling_window_burst_series(sub_dates, sub_counts, post, wf_est, window_sizes)
        det = calibrate_horizon_pvalues_with_details(
            observed_cusum_max=cm,
            observed_min_burst_p=mbp,
            posterior=post,
            horizon_dates=sub_dates,
            weekday_factors=wf_est,
            window_sizes=window_sizes,
            shift_multiplier_kappa=kappa,
            min_mu0=min_mu0,
            n_simulations=n_mc,
            seed=seed + mid * 131,
            n_hypotheses=n_hypotheses,
            fdr_alpha=fdr_alpha,
        )
        p_c = combine_dependent_pvalues(float(det["p_cusum"]), float(det["p_burst_horizon"]))
        if p_c <= by_cutoff_p:
            best_t = mid
            hi = mid - 1
        else:
            lo = mid + 1
    return float(best_t - onset_idx)


def _evaluate_single_dataset(task_args: tuple[ScenarioSpec, int, int, dict[str, Any]]) -> dict[str, Any]:
    """Run one completely independent outer dataset trial."""
    spec, trial_idx, rng_seed, stats_cfg = task_args
    t_trial0 = time.perf_counter()
    rng = np.random.default_rng(rng_seed)

    stores, cold_ids = build_stores(spec.n_stores, spec.cold_start_fraction)
    stores_by_id = {s.store_id: s for s in stores}
    exposure_cfg = {"exposure_field": "store_size", "cold_start": {"min_history_days": 7}}
    ew = compute_store_exposure_weights(stores, exposure_cfg)
    cats = [f"Val_Cat_{j:02d}" for j in range(spec.n_categories)]
    pairs = [(s.store_id, c) for s in stores for c in cats]
    m = len(pairs)

    t0 = datetime(2026, 11, 1, 0, 0)
    all_dates = [t0.date() + timedelta(days=d) for d in range(spec.hist_days + spec.guard_days + spec.horizon_days)]
    hist_dates = all_dates[: spec.hist_days]
    hor_dates = all_dates[spec.hist_days + spec.guard_days :]
    history_end_excl = datetime.combine(hist_dates[-1] + timedelta(days=1), datetime.min.time())

    wf_true = DEFAULT_WEEKDAY_CURVE if spec.weekday_variation else FLAT_WEEKDAY_CURVE
    window_sizes = list(stats_cfg["detectors"]["burst"]["rolling_window_days"])
    kappa = float(stats_cfg["detectors"]["cusum"]["shift_multiplier_kappa"])
    min_mu0 = float(stats_cfg["detectors"]["cusum"]["min_mu0"])
    n_mc = int(stats_cfg["multiple_testing"]["monte_carlo_null_simulations"])
    fdr_alpha = float(stats_cfg["multiple_testing"]["fdr_alpha"])

    # Correlated store and category latent multipliers (pure cross-cell dependence, valid GP marginals)
    store_mult = {
        s.store_id: float(rng.gamma(spec.corr_store_shape, 1.0 / spec.corr_store_shape))
        if spec.corr_store_shape
        else 1.0
        for s in stores
    }
    cat_mult = {
        c: float(rng.gamma(spec.corr_cat_shape, 1.0 / spec.corr_cat_shape)) if spec.corr_cat_shape else 1.0
        for c in cats
    }

    # Select planted alternatives a priori (strictly disjoint from observed counts)
    planted: dict[tuple[str, str], dict[str, Any]] = {}
    if spec.suite == "mixed":
        candidate_pairs = list(pairs)
        total_indep_need = spec.n_strong_burst + spec.n_strong_gradual + spec.n_weak_boundary
        chosen_indices: set[int] = set()
        kinds_to_assign: list[str] = (
            ["strong_burst"] * spec.n_strong_burst
            + ["strong_gradual"] * spec.n_strong_gradual
            + ["weak_boundary"] * spec.n_weak_boundary
        )

        # Optionally plant first cluster(s) as correlated 3-category store shocks
        if spec.correlated_cluster_shocks > 0:
            store_choices = rng.choice(
                len(stores), size=min(spec.correlated_cluster_shocks, len(stores)), replace=False
            )
            for s_idx in store_choices:
                sid = stores[int(s_idx)].store_id
                cat_choices = rng.choice(len(cats), size=min(3, len(cats)), replace=False)
                for c_idx in cat_choices:
                    pair = (sid, cats[int(c_idx)])
                    if pair not in planted and len(kinds_to_assign) > 0:
                        k_kind = kinds_to_assign.pop(0)
                        planted[pair] = {"kind": k_kind}
                        chosen_indices.add(pairs.index(pair))

        # Ensure some alternatives land inside cold-start stores if requested
        if spec.plant_in_cold_start and cold_ids and kinds_to_assign:
            cold_pool = [i for i, p in enumerate(pairs) if p[0] in cold_ids and i not in chosen_indices]
            n_cs_plant = min(len(cold_pool), max(1, len(kinds_to_assign) // 3))
            if n_cs_plant > 0:
                for p_idx in rng.choice(cold_pool, size=n_cs_plant, replace=False):
                    pair = pairs[int(p_idx)]
                    planted[pair] = {"kind": kinds_to_assign.pop(0)}
                    chosen_indices.add(int(p_idx))

        if kinds_to_assign:
            rem_pool = [i for i in range(len(pairs)) if i not in chosen_indices]
            pick = rng.choice(rem_pool, size=len(kinds_to_assign), replace=False)
            for p_idx, k_kind in zip(pick, kinds_to_assign):
                planted[pairs[int(p_idx)]] = {"kind": k_kind}

    # Generate daily counts over historical + guard + horizon windows
    daily_counts: dict[tuple[str, str], dict[date, int]] = {}
    for sid, c in pairs:
        is_cold = sid in cold_ids
        st_hist_dates = (
            hist_dates[-spec.cold_start_hist_days :]
            if (is_cold and spec.cold_start_hist_days > 0)
            else ([] if is_cold else hist_dates)
        )
        st_hist_set = set(st_hist_dates)

        lam = float(rng.gamma(shape=spec.gamma_shape, scale=1.0 / spec.gamma_rate)) * store_mult[sid] * cat_mult[c]
        extra_daily = np.zeros(len(hor_dates), dtype=np.float64)
        if (sid, c) in planted:
            onset, strength_grp, mech_grp = _inject_incident_spec(
                rng=rng,
                kind=planted[(sid, c)]["kind"],
                base_mu_func=lambda di, _lam=lam, _sid=sid: _lam * ew[_sid] * wf_true[hor_dates[di].weekday()],
                w_s=ew[sid],
                horizon_dates=hor_dates,
                extra_daily=extra_daily,
            )
            planted[(sid, c)]["onset_idx"] = onset
            planted[(sid, c)]["strength"] = strength_grp
            planted[(sid, c)]["mechanism"] = mech_grp

        dmap: dict[date, int] = {}
        # Historical + guard days
        for d in hist_dates + all_dates[spec.hist_days : spec.hist_days + spec.guard_days]:
            if d in hist_dates and d not in st_hist_set:
                continue
            mu = lam * ew[sid] * wf_true[d.weekday()]
            if spec.daily_overdisp_phi is not None and mu > 0.0:
                mu = float(rng.gamma(spec.daily_overdisp_phi, mu / spec.daily_overdisp_phi))
            dmap[d] = int(rng.poisson(mu))
        # Horizon days
        for hi, d in enumerate(hor_dates):
            mu = lam * ew[sid] * wf_true[d.weekday()] + float(extra_daily[hi])
            if spec.daily_overdisp_phi is not None and mu > 0.0:
                mu = float(rng.gamma(spec.daily_overdisp_phi, mu / spec.daily_overdisp_phi))
            dmap[d] = int(rng.poisson(mu))
        daily_counts[(sid, c)] = dmap

    # Estimate weekday factors strictly from pre-horizon history (excluding guard & horizon)
    wf_records: list[tuple[datetime, float]] = []
    for s in stores:
        st_hist = (
            hist_dates[-spec.cold_start_hist_days :]
            if (s.store_id in cold_ids and spec.cold_start_hist_days > 0)
            else ([] if s.store_id in cold_ids else hist_dates)
        )
        for d in st_hist:
            day_sum = float(sum(daily_counts[(s.store_id, c)].get(d, 0) for c in cats))
            wf_records.append((datetime(d.year, d.month, d.day), day_sum))
    wf_est = estimate_weekday_factors(
        wf_records,
        min_factor=float(stats_cfg["baseline"]["min_weekday_factor"]),
        max_factor=float(stats_cfg["baseline"]["max_weekday_factor"]),
    )

    hist_exp_by_store: dict[str, float] = {}
    for s in stores:
        st_hist = (
            hist_dates[-spec.cold_start_hist_days :]
            if (s.store_id in cold_ids and spec.cold_start_hist_days > 0)
            else ([] if s.store_id in cold_ids else hist_dates)
        )
        hist_exp_by_store[s.store_id] = sum(ew[s.store_id] * wf_est[d.weekday()] for d in st_hist)

    hist_stats = {
        (sid, c): (float(sum(daily_counts[(sid, c)].get(d, 0) for d in hist_dates)), hist_exp_by_store[sid])
        for sid, c in pairs
    }
    priors = estimate_empirical_bayes_priors(
        hist_stats,
        stores_by_id,
        default_alpha=float(stats_cfg["baseline"]["default_prior_alpha"]),
        default_beta=float(stats_cfg["baseline"]["default_prior_beta"]),
    )

    p_combs: list[float] = []
    p_cusums: list[float] = []
    p_bursts: list[float] = []
    posts: list[GammaPosterior] = []
    h_counts_all: list[list[int]] = []
    total_mc_draws = 0

    for idx_p, (sid, c) in enumerate(pairs):
        if sid in cold_ids:
            if spec.cold_start_hist_days > 0:
                st_hist_start = datetime.combine(hist_dates[-spec.cold_start_hist_days], datetime.min.time())
            else:
                st_hist_start = history_end_excl
        else:
            st_hist_start = t0

        post = build_gamma_posterior(
            store=stores_by_id[sid],
            issue_type=c,
            history_start=st_hist_start,
            history_end_exclusive=history_end_excl,
            daily_counts=daily_counts[(sid, c)],
            exposure_weights=ew,
            weekday_factors=wf_est,
            priors=priors,
            exposure_cfg=exposure_cfg,
            stats_cfg=stats_cfg,
        )
        hc = [int(daily_counts[(sid, c)][d]) for d in hor_dates]
        hr = [expected_daily_rate(post, d, wf_est) for d in hor_dates]
        _, _, cm = compute_poisson_cusum_series(hc, hr, shift_multiplier_kappa=kappa, min_mu0=min_mu0)
        mbp, _, _, _ = rolling_window_burst_series(hor_dates, hc, post, wf_est, window_sizes)

        # Deterministic disjoint seed per (dataset, hypothesis) avoiding collisions
        hyp_seed = int(rng.integers(1, 2**31 - 1))
        det = calibrate_horizon_pvalues_with_details(
            observed_cusum_max=cm,
            observed_min_burst_p=mbp,
            posterior=post,
            horizon_dates=hor_dates,
            weekday_factors=wf_est,
            window_sizes=window_sizes,
            shift_multiplier_kappa=kappa,
            min_mu0=min_mu0,
            n_simulations=n_mc,
            seed=hyp_seed,
            n_hypotheses=m,
            fdr_alpha=fdr_alpha,
        )
        total_mc_draws += int(det["cusum_sims_used"])
        pc = float(det["p_cusum"])
        pb = float(det["p_burst_horizon"])
        p_cusums.append(pc)
        p_bursts.append(pb)
        p_combs.append(combine_dependent_pvalues(pc, pb))
        posts.append(post)
        h_counts_all.append(hc)

    q_vals = apply_by_fdr(p_combs)
    hor_totals = [sum(hc) for hc in h_counts_all]

    # Collect outcomes at primary (0.05) and secondary (0.01, 0.15) thresholds
    thresholds = (0.05, 0.01, 0.15)
    per_thr: dict[str, dict[str, Any]] = {}
    h_m = sum(1.0 / i for i in range(1, m + 1))

    for thr in thresholds:
        v = 0
        tp = 0
        v_gated = 0
        tp_gated = 0
        group_counts = {
            "strong": [0, 0],
            "weak": [0, 0],
            "sudden_burst": [0, 0],
            "gradual_drift": [0, 0],
            "weak_burst": [0, 0],
            "weak_drift": [0, 0],
        }
        for pair, qv, tot_cnt in zip(pairs, q_vals, hor_totals):
            rej = qv <= thr
            rej_g = rej and (tot_cnt >= 2)
            if pair in planted:
                meta = planted[pair]
                group_counts[meta["strength"]][1] += 1
                group_counts[meta["mechanism"]][1] += 1
                if rej:
                    tp += 1
                    group_counts[meta["strength"]][0] += 1
                    group_counts[meta["mechanism"]][0] += 1
                if rej_g:
                    tp_gated += 1
            else:
                if rej:
                    v += 1
                if rej_g:
                    v_gated += 1

        r = v + tp
        r_g = v_gated + tp_gated
        per_thr[f"{thr:.2f}"] = {
            "V": v,
            "TP": tp,
            "R": r,
            "FN": len(planted) - tp,
            "TN": (m - len(planted)) - v,
            "FDP": float(v / max(r, 1)),
            "any_false": int(v >= 1),
            "V_gated": v_gated,
            "TP_gated": tp_gated,
            "FDP_gated": float(v_gated / max(r_g, 1)),
            "group_counts": group_counts,
        }

    # Exact detection delay at primary threshold q <= 0.05
    delays_by_group: dict[str, list[float]] = {
        "all": [],
        "strong": [],
        "weak": [],
        "sudden_burst": [],
        "gradual_drift": [],
        "weak_burst": [],
        "weak_drift": [],
    }
    if spec.suite == "mixed" and spec.compute_delay:
        primary_r = max(per_thr["0.05"]["R"], 1)
        by_cutoff_p = min(1.0, (0.05 * primary_r) / (m * h_m))
        tp_indices = [i for i, (p, qv) in enumerate(zip(pairs, q_vals)) if p in planted and qv <= 0.05]
        if len(tp_indices) > spec.max_delay_samples_per_trial:
            tp_indices = [int(i) for i in rng.choice(tp_indices, size=spec.max_delay_samples_per_trial, replace=False)]
        for i in tp_indices:
            pair = pairs[i]
            meta = planted[pair]
            d_days = _prefix_detection_day(
                post=posts[i],
                h_counts=h_counts_all[i],
                horizon_dates=hor_dates,
                wf_est=wf_est,
                window_sizes=window_sizes,
                kappa=kappa,
                min_mu0=min_mu0,
                n_mc=n_mc,
                n_hypotheses=m,
                fdr_alpha=fdr_alpha,
                by_cutoff_p=by_cutoff_p,
                onset_idx=int(meta["onset_idx"]),
                seed=int(rng.integers(1, 2**31 - 1)),
            )
            delays_by_group["all"].append(d_days)
            delays_by_group[meta["strength"]].append(d_days)
            delays_by_group[meta["mechanism"]].append(d_days)

    # Calibration diagnostics on true nulls inside this dataset
    null_pc = [pc for p, pc in zip(pairs, p_combs) if p not in planted]
    null_cal = {
        "n_null": len(null_pc),
        "le_0.05": sum(x <= 0.05 for x in null_pc),
        "le_0.01": sum(x <= 0.01 for x in null_pc),
        "le_0.002": sum(x <= 0.002 for x in null_pc),
        "le_0.0005": sum(x <= 0.0005 for x in null_pc),
    }

    return {
        "trial_idx": trial_idx,
        "rng_seed": rng_seed,
        "mc_draws": total_mc_draws,
        "duration_s": time.perf_counter() - t_trial0,
        "per_thr": per_thr,
        "delays": delays_by_group,
        "null_cal": null_cal,
    }


def run_scenario(spec: ScenarioSpec, stats_cfg: dict[str, Any], workers: int = 8) -> dict[str, Any]:
    """Execute B independent datasets for one ScenarioSpec and compute all estimands & CIs."""
    t_start = time.perf_counter()
    ss = np.random.SeedSequence(spec.base_seed)
    child_seeds = [int(s.generate_state(1, dtype=np.uint32)[0]) for s in ss.spawn(spec.n_datasets)]

    tasks = [(spec, i, child_seeds[i], stats_cfg) for i in range(spec.n_datasets)]
    if workers > 1 and spec.n_datasets > 1:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            results = list(
                pool.map(_evaluate_single_dataset, tasks, chunksize=max(1, spec.n_datasets // (workers * 4)))
            )
    else:
        results = [_evaluate_single_dataset(t) for t in tasks]

    wall_s = time.perf_counter() - t_start
    m = spec.n_stores * spec.n_categories
    m1 = spec.n_strong_burst + spec.n_strong_gradual + spec.n_weak_boundary
    m0 = m - m1
    b = len(results)
    total_mc = sum(r["mc_draws"] for r in results)

    summary_by_thr: dict[str, Any] = {}
    for thr_key in ("0.05", "0.01", "0.15"):
        fdp_list = [r["per_thr"][thr_key]["FDP"] for r in results]
        fdp_gated_list = [r["per_thr"][thr_key]["FDP_gated"] for r in results]
        any_false_list = [r["per_thr"][thr_key]["any_false"] for r in results]
        ph_rates = [r["per_thr"][thr_key]["V"] / max(m0, 1) for r in results]
        tp_sum = sum(r["per_thr"][thr_key]["TP"] for r in results)
        fp_sum = sum(r["per_thr"][thr_key]["V"] for r in results)
        fn_sum = sum(r["per_thr"][thr_key]["FN"] for r in results)
        tn_sum = sum(r["per_thr"][thr_key]["TN"] for r in results)
        tp_g_sum = sum(r["per_thr"][thr_key]["TP_gated"] for r in results)
        fp_g_sum = sum(r["per_thr"][thr_key]["V_gated"] for r in results)

        fdr_ci = mean_ci_95(fdp_list)
        fdr_g_ci = mean_ci_95(fdp_gated_list)
        v_datasets = sum(any_false_list)
        fwer_val = v_datasets / b
        fwer_ci = wilson_ci(v_datasets, b)
        ph_ci = mean_ci_95(ph_rates)

        block: dict[str, Any] = {
            "threshold": float(thr_key),
            "TP": tp_sum,
            "FP": fp_sum,
            "FN": fn_sum,
            "TN": tn_sum,
            "empirical_fdr": fdr_ci["mean"],
            "empirical_fdr_se": fdr_ci["se"],
            "empirical_fdr_ci95": [fdr_ci["ci_low"], fdr_ci["ci_high"]],
            "empirical_fdr_gated": fdr_g_ci["mean"],
            "empirical_fwer": fwer_val,
            "datasets_with_false_discovery": v_datasets,
            "empirical_fwer_ci95": [fwer_ci[0], fwer_ci[1]],
            "per_hypothesis_false_alert_rate": fp_sum / max(b * m0, 1),
            "per_hypothesis_false_alert_rate_ci95": [ph_ci["ci_low"], ph_ci["ci_high"]],
            "precision_pooled": tp_sum / max(tp_sum + fp_sum, 1) if m1 > 0 else None,
            "mean_dataset_ppv_when_R_pos": (
                float(
                    np.mean(
                        [
                            r["per_thr"][thr_key]["TP"] / r["per_thr"][thr_key]["R"]
                            for r in results
                            if r["per_thr"][thr_key]["R"] > 0
                        ]
                    )
                )
                if m1 > 0 and any(r["per_thr"][thr_key]["R"] > 0 for r in results)
                else None
            ),
            "TP_gated": tp_g_sum,
            "FP_gated": fp_g_sum,
        }
        if m1 > 0:
            rec_per_ds = [r["per_thr"][thr_key]["TP"] / m1 for r in results]
            rec_ci = mean_ci_95(rec_per_ds)
            recall_val = tp_sum / (b * m1)
            block.update(
                {
                    "recall": recall_val,
                    "detection_rate": recall_val,
                    "recall_ci95": [rec_ci["ci_low"], rec_ci["ci_high"]],
                    "missed_incident_rate": fn_sum / (b * m1),
                }
            )
            # Per incident group metrics
            group_stats: dict[str, Any] = {}
            for grp in ("strong", "weak", "sudden_burst", "gradual_drift", "weak_burst", "weak_drift"):
                g_tp = sum(r["per_thr"][thr_key]["group_counts"][grp][0] for r in results)
                g_tot = sum(r["per_thr"][thr_key]["group_counts"][grp][1] for r in results)
                if g_tot > 0:
                    w_lo, w_hi = wilson_ci(g_tp, g_tot)
                    group_stats[grp] = {
                        "tp": g_tp,
                        "total": g_tot,
                        "recall": g_tp / g_tot,
                        "missed_rate": 1.0 - (g_tp / g_tot),
                        "ci95_wilson_unclustered": [w_lo, w_hi],
                    }
            block["by_incident_group"] = group_stats
        summary_by_thr[thr_key] = block

    # Detection delay stats at primary threshold 0.05
    delay_summary: dict[str, Any] = {}
    if m1 > 0:
        for grp in ("all", "strong", "weak", "sudden_burst", "gradual_drift", "weak_burst", "weak_drift"):
            vals = [x for r in results for x in r["delays"][grp]]
            if vals:
                arr = np.asarray(vals, dtype=np.float64)
                delay_summary[grp] = {
                    "n_measured": len(vals),
                    "mean_days": float(np.mean(arr)),
                    "median_days": float(np.median(arr)),
                    "p90_days": float(np.percentile(arr, 90)),
                }

    # Global null marginal combined p-value calibration summary
    null_tot = sum(r["null_cal"]["n_null"] for r in results)
    null_cal_summary = {
        "n_null_hypotheses": null_tot,
        "p_comb_le_0.05": sum(r["null_cal"]["le_0.05"] for r in results) / max(null_tot, 1),
        "p_comb_le_0.01": sum(r["null_cal"]["le_0.01"] for r in results) / max(null_tot, 1),
        "p_comb_le_0.002": sum(r["null_cal"]["le_0.002"] for r in results) / max(null_tot, 1),
        "p_comb_le_0.0005": sum(r["null_cal"]["le_0.0005"] for r in results) / max(null_tot, 1),
    }

    return {
        "provenance_tag": "SYNTHETIC_DEV_ONLY",
        "spec": asdict(spec),
        "m_total": m,
        "m1_alternatives": m1,
        "m0_nulls": m0,
        "actual_repetitions": b,
        "seed_range": [child_seeds[0], child_seeds[-1]],
        "runtime_seconds": float(wall_s),
        "total_mc_draws": int(total_mc),
        "peak_rss_mib": float(_peak_rss_mib()),
        "thresholds": summary_by_thr,
        "detection_delay_at_0_05": delay_summary,
        "marginal_null_p_comb_calibration": null_cal_summary,
    }


def run_marginal_calibration_diagnostics(stats_cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Run direct fixed-posterior N=10,000 null calibration diagnostics across M=100..1200."""
    wf = FLAT_WEEKDAY_CURVE
    t0 = datetime(2026, 11, 1)
    hor_dates = [t0.date() + timedelta(days=24 + i) for i in range(14)]
    window_sizes = list(stats_cfg["detectors"]["burst"]["rolling_window_days"])
    kappa = float(stats_cfg["detectors"]["cusum"]["shift_multiplier_kappa"])
    min_mu0 = float(stats_cfg["detectors"]["cusum"]["min_mu0"])
    n_mc = int(stats_cfg["multiple_testing"]["monte_carlo_null_simulations"])
    fdr_alpha = float(stats_cfg["multiple_testing"]["fdr_alpha"])

    configs = [
        ("MCAL-MOD-M300", 300, GammaPosterior("S1", "West", "C1", 3.0, 20.0, 1.0, False, "diag", 21), 5000, 11001),
        ("MCAL-SPARSE-M300", 300, GammaPosterior("S2", "West", "C2", 0.6, 30.0, 0.5, False, "diag", 21), 10000, 12001),
        ("MCAL-HIGH-M300", 300, GammaPosterior("S3", "West", "C3", 12.0, 20.0, 2.0, False, "diag", 21), 5000, 13001),
        ("MCAL-MOD-M750", 750, GammaPosterior("S4", "West", "C4", 3.0, 20.0, 1.0, False, "diag", 21), 2500, 14001),
        ("MCAL-MOD-M1200", 1200, GammaPosterior("S5", "West", "C5", 3.0, 20.0, 1.0, False, "diag", 21), 2500, 15001),
    ]
    out: list[dict[str, Any]] = []
    for name, m_hyp, post, n_rep, bseed in configs:
        t_s = time.perf_counter()
        rng = np.random.default_rng(bseed)
        ss = np.random.SeedSequence(bseed + 999)
        seeds = [int(x.generate_state(1, dtype=np.uint32)[0]) for x in ss.spawn(n_rep)]
        h_rates = [expected_daily_rate(post, d, wf) for d in hor_dates]
        daily_exp = np.array([post.exposure_weight * wf[d.weekday()] for d in hor_dates])
        pc_arr = np.empty(n_rep)
        pb_arr = np.empty(n_rep)
        pcomb_arr = np.empty(n_rep)
        total_sims = 0
        for i in range(n_rep):
            lam = float(rng.gamma(post.alpha, 1.0 / post.beta))
            cnts = [int(x) for x in rng.poisson(lam * daily_exp)]
            _, _, cm = compute_poisson_cusum_series(cnts, h_rates, kappa, min_mu0)
            mbp, _, _, _ = rolling_window_burst_series(hor_dates, cnts, post, wf, window_sizes)
            det = calibrate_horizon_pvalues_with_details(
                cm,
                mbp,
                post,
                hor_dates,
                wf,
                window_sizes,
                kappa,
                min_mu0,
                n_simulations=n_mc,
                seed=seeds[i],
                n_hypotheses=m_hyp,
                fdr_alpha=fdr_alpha,
            )
            total_sims += int(det["cusum_sims_used"])
            pc_arr[i] = float(det["p_cusum"])
            pb_arr[i] = float(det["p_burst_horizon"])
            pcomb_arr[i] = combine_dependent_pvalues(pc_arr[i], pb_arr[i])
        thresholds = [0.05, 0.01, 0.005, 0.002, 0.001, 0.0005]
        cal_rows = {}
        for t in thresholds:
            cnt = int(np.sum(pcomb_arr <= t))
            ci = wilson_ci(cnt, n_rep)
            cal_rows[f"{t:.4f}"] = {
                "p_cusum_rate": float(np.mean(pc_arr <= t)),
                "p_burst_h_rate": float(np.mean(pb_arr <= t)),
                "p_comb_rate": float(cnt / n_rep),
                "p_comb_count": cnt,
                "p_comb_ci95": [ci[0], ci[1]],
            }
        out.append(
            {
                "id": name,
                "n_hypotheses_budget": m_hyp,
                "max_mc_budget": int(compute_adaptive_mc_budget(m_hyp, fdr_alpha, n_mc)["max_mc_budget"]),
                "alpha": post.alpha,
                "beta": post.beta,
                "exposure_weight": post.exposure_weight,
                "mu_daily": float(post.exposure_weight * post.alpha / post.beta),
                "n_draws": n_rep,
                "total_mc_draws": total_sims,
                "runtime_seconds": float(time.perf_counter() - t_s),
                "calibration": cal_rows,
            }
        )
    return out


def default_scenario_matrix(quick: bool = False) -> list[ScenarioSpec]:
    """Build complete Statistical Validation v2 scenario matrix across M=40..1200."""
    gn_reps_main = 120 if quick else 1000
    gn_reps_stress = 80 if quick else 500
    mx_reps_main = 40 if quick else 200
    mx_reps_large = 30 if quick else 100

    return [
        # --- GLOBAL-NULL EVALUATIONS ---
        ScenarioSpec(
            "GN-M100-MOD",
            "global_null",
            "Global null M=100 moderate rate + weekday + mixed store sizes",
            10,
            10,
            gn_reps_main,
            base_seed=30100,
        ),
        ScenarioSpec(
            "GN-M300-MOD",
            "global_null",
            "Global null M=300 moderate rate + weekday + mixed store sizes",
            10,
            30,
            gn_reps_main,
            base_seed=30200,
        ),
        ScenarioSpec(
            "GN-M750-MOD",
            "global_null",
            "Global null M=750 moderate rate + weekday + mixed store sizes",
            25,
            30,
            gn_reps_main,
            base_seed=30300,
        ),
        ScenarioSpec(
            "GN-M1200-MOD",
            "global_null",
            "Global null M=1200 moderate rate + weekday + mixed store sizes",
            40,
            30,
            300 if quick else 1000,
            base_seed=30400,
        ),
        ScenarioSpec(
            "GN-M300-SPARSE",
            "global_null",
            "Global null M=300 sparse historical baseline Gamma(0.5,40)",
            10,
            30,
            gn_reps_main,
            gamma_shape=0.5,
            gamma_rate=40.0,
            base_seed=30500,
        ),
        ScenarioSpec(
            "GN-M100-HIGHRATE",
            "global_null",
            "Global null M=100 high-rate baseline Gamma(6,6) (~1.0/day)",
            10,
            10,
            gn_reps_stress,
            gamma_shape=6.0,
            gamma_rate=6.0,
            base_seed=30600,
        ),
        ScenarioSpec(
            "GN-M300-OVERDISP-CELL",
            "global_null",
            "Global null M=300 heavy between-cell overdispersion Gamma(0.25,1.5)",
            10,
            30,
            gn_reps_stress,
            gamma_shape=0.25,
            gamma_rate=1.5,
            base_seed=30700,
        ),
        ScenarioSpec(
            "GN-M300-COLDSTART",
            "global_null",
            "Global null M=300 with 20% cold-start stores (2 hist days)",
            20,
            15,
            gn_reps_stress,
            cold_start_fraction=0.20,
            cold_start_hist_days=2,
            base_seed=30800,
        ),
        ScenarioSpec(
            "GN-M300-CORR-CELL",
            "global_null",
            "Global null M=300 correlated store & category multipliers (GP marginals)",
            10,
            30,
            gn_reps_stress,
            corr_store_shape=3.0,
            corr_cat_shape=4.0,
            base_seed=30900,
        ),
        ScenarioSpec(
            "GN-M300-DAILY-OVERDISP-MISSPEC",
            "global_null",
            "Model-misspecification stress: intra-day NegBin overdispersion phi=2.0",
            10,
            30,
            gn_reps_stress,
            daily_overdisp_phi=2.0,
            base_seed=31000,
        ),
        # --- READINESS BRIDGE (M=40) ---
        ScenarioSpec(
            "MX-M40-BRIDGE",
            "mixed",
            "Readiness bridge M=40 (8x5) with 1 burst + 1 gradual drift evaluated at q<=0.05 vs 0.15",
            8,
            5,
            mx_reps_main,
            hist_days=14,
            n_strong_burst=1,
            n_strong_gradual=1,
            base_seed=40050,
        ),
        # --- FAMILY SIZE x ALTERNATIVE DENSITY GRID ---
        ScenarioSpec(
            "MX-M100-SMALL",
            "mixed",
            "M=100 small alternative count (k=3: 2 burst, 1 gradual)",
            10,
            10,
            mx_reps_main,
            n_strong_burst=2,
            n_strong_gradual=1,
            base_seed=40100,
        ),
        ScenarioSpec(
            "MX-M100-MOD",
            "mixed",
            "M=100 moderate alternative proportion (k=10: 5 burst, 5 gradual)",
            10,
            10,
            mx_reps_main,
            n_strong_burst=5,
            n_strong_gradual=5,
            base_seed=40150,
        ),
        ScenarioSpec(
            "MX-M100-DENSE",
            "mixed",
            "M=100 dense alternative proportion (k=25: 13 burst, 12 gradual)",
            10,
            10,
            mx_reps_main,
            n_strong_burst=13,
            n_strong_gradual=12,
            base_seed=40200,
        ),
        ScenarioSpec(
            "MX-M300-SMALL",
            "mixed",
            "M=300 small alternative count (k=5: 3 burst, 2 gradual)",
            10,
            30,
            mx_reps_main,
            n_strong_burst=3,
            n_strong_gradual=2,
            base_seed=40300,
        ),
        ScenarioSpec(
            "MX-M300-MOD",
            "mixed",
            "M=300 moderate alternative proportion (k=30: 15 burst, 15 gradual)",
            10,
            30,
            mx_reps_main,
            n_strong_burst=15,
            n_strong_gradual=15,
            base_seed=40350,
        ),
        ScenarioSpec(
            "MX-M300-DENSE",
            "mixed",
            "M=300 dense alternative proportion (k=60: 30 burst, 30 gradual)",
            10,
            30,
            mx_reps_main,
            n_strong_burst=30,
            n_strong_gradual=30,
            base_seed=40400,
        ),
        ScenarioSpec(
            "MX-M750-SMALL",
            "mixed",
            "M=750 small alternative count (k=10: 5 burst, 5 gradual)",
            25,
            30,
            mx_reps_main,
            n_strong_burst=5,
            n_strong_gradual=5,
            base_seed=40500,
        ),
        ScenarioSpec(
            "MX-M750-MOD",
            "mixed",
            "M=750 moderate alternative proportion (k=75: 38 burst, 37 gradual)",
            25,
            30,
            mx_reps_main,
            n_strong_burst=38,
            n_strong_gradual=37,
            max_delay_samples_per_trial=12,
            base_seed=40550,
        ),
        ScenarioSpec(
            "MX-M750-DENSE",
            "mixed",
            "M=750 dense alternative proportion (k=150: 75 burst, 75 gradual)",
            25,
            30,
            mx_reps_large,
            n_strong_burst=75,
            n_strong_gradual=75,
            max_delay_samples_per_trial=12,
            base_seed=40600,
        ),
        ScenarioSpec(
            "MX-M1200-SMALL",
            "mixed",
            "M=1200 small alternative count (k=15: 8 burst, 7 gradual)",
            40,
            30,
            mx_reps_main,
            n_strong_burst=8,
            n_strong_gradual=7,
            base_seed=40700,
        ),
        ScenarioSpec(
            "MX-M1200-MOD",
            "mixed",
            "M=1200 moderate alternative proportion (k=100: 50 burst, 50 gradual)",
            40,
            30,
            mx_reps_large,
            n_strong_burst=50,
            n_strong_gradual=50,
            max_delay_samples_per_trial=10,
            base_seed=40750,
        ),
        ScenarioSpec(
            "MX-M1200-DENSE",
            "mixed",
            "M=1200 dense alternative proportion (k=200: 100 burst, 100 gradual)",
            40,
            30,
            20 if quick else 60,
            n_strong_burst=100,
            n_strong_gradual=100,
            max_delay_samples_per_trial=10,
            base_seed=40800,
        ),
        # --- INCIDENT-STRENGTH & SPECIAL MECHANISM REGIMES (M=300) ---
        ScenarioSpec(
            "MX-M300-STRONG-BURST",
            "mixed",
            "M=300 strong sudden bursts only (k=10)",
            10,
            30,
            mx_reps_main,
            n_strong_burst=10,
            base_seed=40850,
        ),
        ScenarioSpec(
            "MX-M300-STRONG-GRADUAL",
            "mixed",
            "M=300 strong gradual drifts only (k=10)",
            10,
            30,
            mx_reps_main,
            n_strong_gradual=10,
            base_seed=40875,
        ),
        ScenarioSpec(
            "MX-M300-WEAK",
            "mixed",
            "M=300 weak near-boundary incidents only (k=10)",
            10,
            30,
            mx_reps_main,
            n_weak_boundary=10,
            base_seed=40900,
        ),
        ScenarioSpec(
            "MX-M300-STRATIFIED",
            "mixed",
            "M=300 mixed-strength portfolio (4 burst + 4 gradual + 4 weak)",
            10,
            30,
            mx_reps_main,
            n_strong_burst=4,
            n_strong_gradual=4,
            n_weak_boundary=4,
            base_seed=41000,
        ),
        ScenarioSpec(
            "MX-M300-SPARSE",
            "mixed",
            "M=300 sparse historical baseline Gamma(0.5,40) + k=10 incidents",
            10,
            30,
            mx_reps_main,
            gamma_shape=0.5,
            gamma_rate=40.0,
            n_strong_burst=5,
            n_strong_gradual=5,
            base_seed=41100,
        ),
        ScenarioSpec(
            "MX-M300-HIGHRATE",
            "mixed",
            "M=300 high-rate baseline Gamma(6,6) + k=10 incidents",
            10,
            30,
            mx_reps_main,
            gamma_shape=6.0,
            gamma_rate=6.0,
            n_strong_burst=5,
            n_strong_gradual=5,
            base_seed=41200,
        ),
        ScenarioSpec(
            "MX-M300-COLDSTART",
            "mixed",
            "M=300 with 20% cold-start stores (2 hist days) + incidents inside cold-start",
            20,
            15,
            mx_reps_main,
            cold_start_fraction=0.20,
            cold_start_hist_days=2,
            n_strong_burst=5,
            n_strong_gradual=5,
            plant_in_cold_start=True,
            base_seed=41300,
        ),
        ScenarioSpec(
            "MX-M300-OVERDISP-CELL",
            "mixed",
            "M=300 heavy between-cell overdispersion Gamma(0.25,1.5) + k=10 incidents",
            10,
            30,
            mx_reps_main,
            gamma_shape=0.25,
            gamma_rate=1.5,
            n_strong_burst=5,
            n_strong_gradual=5,
            base_seed=41400,
        ),
        ScenarioSpec(
            "MX-M300-CORR-SHOCKS",
            "mixed",
            "M=300 correlated background multipliers + correlated 3-cat incident clusters (k=15)",
            10,
            30,
            mx_reps_main,
            corr_store_shape=3.0,
            corr_cat_shape=4.0,
            n_strong_burst=8,
            n_strong_gradual=7,
            correlated_cluster_shocks=3,
            base_seed=41500,
        ),
        ScenarioSpec(
            "MX-M300-DAILY-OVERDISP-MISSPEC",
            "mixed",
            "Model-misspecification stress: intra-day NegBin phi=2.0 + k=10 incidents",
            10,
            30,
            mx_reps_main,
            daily_overdisp_phi=2.0,
            n_strong_burst=5,
            n_strong_gradual=5,
            base_seed=41600,
        ),
    ]


def collect_environment_metadata() -> dict[str, Any]:
    """Capture hardware, OS, and dependency versions for reproducibility."""
    return {
        "timestamp_utc": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu_count": os.cpu_count(),
        "dependencies": {
            "numpy": np.__version__,
            "scipy": scipy.__version__,
            "polars": pl.__version__,
            "pyyaml": yaml.__version__,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Execute Statistical Validation v2 experiment campaign.")
    parser.add_argument("--config-dir", default="configs")
    parser.add_argument("--out-dir", default="outputs/benchmarks/stat_v2")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--quick", action="store_true", help="Reduced repetitions for fast smoke verification.")
    parser.add_argument("--only", nargs="*", default=None, help="Optional list of scenario_id prefixes to run.")
    parser.add_argument("--skip-marginal", action="store_true")
    parser.add_argument("--resume", action="store_true", help="Reuse completed scenario JSON checkpoints in out-dir.")
    args = parser.parse_args()

    cfg = load_configs(args.config_dir)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    env_meta = collect_environment_metadata()

    t_all = time.perf_counter()
    marginal_results: list[dict[str, Any]] = []
    marginal_path = out_dir / "marginal_calibration.json"
    if not args.skip_marginal:
        if args.resume and marginal_path.exists():
            marginal_results = json.loads(marginal_path.read_text(encoding="utf-8"))
        else:
            print("[stat_v2] Running direct fixed-posterior marginal null calibration diagnostics...", flush=True)
            marginal_results = run_marginal_calibration_diagnostics(cfg.stats)
            marginal_path.write_text(json.dumps(marginal_results, indent=2), encoding="utf-8")

    specs = default_scenario_matrix(quick=args.quick)
    if args.only:
        prefixes = tuple(args.only)
        specs = [s for s in specs if s.scenario_id.startswith(prefixes)]

    scenario_results: list[dict[str, Any]] = []
    for spec in specs:
        ckpt_path = out_dir / f"{spec.scenario_id}.json"
        if args.resume and ckpt_path.exists():
            res = json.loads(ckpt_path.read_text(encoding="utf-8"))
            print(f"[stat_v2] Loaded checkpoint {spec.scenario_id} ({res['actual_repetitions']} reps)", flush=True)
        else:
            print(
                f"[stat_v2] Running {spec.scenario_id}: M={spec.n_stores * spec.n_categories}, B={spec.n_datasets}...",
                flush=True,
            )
            res = run_scenario(spec, cfg.stats, workers=args.workers)
            ckpt_path.write_text(json.dumps(res, indent=2), encoding="utf-8")
            t05 = res["thresholds"]["0.05"]
            rec_str = (
                f", Recall={t05['recall']:.4f}, Delay={res['detection_delay_at_0_05'].get('all', {}).get('mean_days', 'n/a')}"
                if res["m1_alternatives"] > 0
                else ""
            )
            print(
                f"  -> {spec.scenario_id}: {res['runtime_seconds']:.2f}s | sims={res['total_mc_draws']:,} | "
                f"FDR@0.05={t05['empirical_fdr']:.4f} | FWER@0.05={t05['empirical_fwer']:.4f} | "
                f"PH_FAR={t05['per_hypothesis_false_alert_rate']:.6f}{rec_str}",
                flush=True,
            )
        scenario_results.append(res)

    bundle = {
        "provenance_tag": "SYNTHETIC_DEV_ONLY",
        "environment": env_meta,
        "production_stats_config": cfg.stats,
        "exposure_config": cfg.exposure,
        "total_runtime_seconds": float(time.perf_counter() - t_all),
        "marginal_calibration": marginal_results,
        "scenarios": scenario_results,
    }
    summary_path = out_dir / "statistical_validation_v2_summary.json"
    summary_path.write_text(json.dumps(bundle, indent=2), encoding="utf-8")
    print(
        f"[stat_v2] Complete! Summary written to {summary_path} in {bundle['total_runtime_seconds']:.2f}s", flush=True
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
