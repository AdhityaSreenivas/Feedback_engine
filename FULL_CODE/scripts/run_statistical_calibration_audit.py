#!/usr/bin/env python3
"""QUALITY GATE 2: Statistical Calibration & Overdispersion Audit Runner.

Independently audits the frozen Level 1 Stage 5 statistical anomaly engine at the
actual configured production threshold (`multiple_testing.fdr_alpha = 0.05`),
without altering production statistical formulas or decision thresholds.

Capabilities:
  1. Reproduces Validation v2 `GN-M300-DAILY-OVERDISP-MISSPEC` (`phi = 2.0`) bit-for-bit
     and expands replication (`B = 2,000`) plus other family sizes (`M = 100..750`).
  2. Diagnoses all 10 calibration components: marginal `p_cusum`, `p_burst_horizon`,
     and `p_comb` tail rates under exact Gamma-Poisson, Oracle fixed-lambda vs EB,
     NB2 quadratic daily overdispersion (`phi = 5.0, 2.0, 1.5, 0.75`), Linear-VMR
     overdispersion (`VMR = 1.25, 1.5, 2.0, 3.0`), weekday estimation errors, EB
     prior estimation moments/fallbacks, store-size exposure stratification, guard-band
     invariance, Besag-Clifford adaptive MC stopping, Bonferroni min-2 dependence, and
     BY adjustment under contemporaneous daily store-category shocks.
  3. Evaluates extended Global-Null (`M = 100..1,200`) and Mixed-Alternative
     (`q_BY <= 0.05` primary, `0.15` secondary) scenarios plus 26-horizon repeated
     annual cumulative FWER simulation.

Provenance: All simulations carry `SYNTHETIC_DEV_ONLY`.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
from scipy.stats import spearmanr

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

import run_statistical_validation_v2 as v2  # noqa: E402

from feedback_engine.anomaly import (  # noqa: E402
    GammaPosterior,
    apply_by_fdr,
    build_gamma_posterior,
    calibrate_horizon_pvalues_with_details,
    combine_dependent_pvalues,
    compute_poisson_cusum_series,
    compute_store_exposure_weights,
    estimate_empirical_bayes_priors,
    estimate_weekday_factors,
    expected_daily_rate,
    rolling_window_burst_series,
    validate_historical_baseline,
)
from feedback_engine.config import load_configs  # noqa: E402
from feedback_engine.contracts import StoreMasterRecord  # noqa: E402


@dataclass(frozen=True)
class AuditScenarioSpec:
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
    store_size_profile: str = "default"  # "default" (17x), "small_heavy" (10x small tilt), "uniform" (1x)
    corr_store_shape: float | None = None
    corr_cat_shape: float | None = None
    shared_day_shock_shape: float | None = None  # same-day shared Gamma shock across categories per store
    daily_overdisp_mode: str | None = None  # None, "nb2" (Var=mu+mu^2/phi), "vmr" (Var=phi*mu)
    daily_overdisp_phi: float | None = None
    overdisp_null_only_cat_fraction: float = 1.0  # apply overdispersion to a subset of non-incident categories if < 1.0
    # Mixed-alternative parameters
    n_strong_burst: int = 0
    n_strong_gradual: int = 0
    n_weak_boundary: int = 0
    correlated_cluster_shocks: int = 0
    plant_in_cold_start: bool = False
    base_seed: int = 60000
    compute_delay: bool = True
    max_delay_samples_per_trial: int = 15


def build_stores_profiled(
    n_stores: int,
    cold_start_fraction: float = 0.0,
    store_size_profile: str = "default",
) -> tuple[list[StoreMasterRecord], set[str]]:
    """Construct store master supporting default (17x), small-heavy, or uniform exposure."""
    if store_size_profile == "default":
        return v2.build_stores(n_stores, cold_start_fraction)

    stores: list[StoreMasterRecord] = []
    n_cold = int(round(n_stores * cold_start_fraction))
    for i in range(n_stores):
        if store_size_profile == "uniform":
            fmt, size = "standard", 3000.0
        elif store_size_profile == "small_heavy":
            # 60% small/express (300, 500, 800), 25% standard (2,500), 15% flagship (5,100) -> 17x max/min
            mod20 = i % 20
            if mod20 < 4:
                fmt, size = "express", 300.0
            elif mod20 < 8:
                fmt, size = "express", 500.0
            elif mod20 < 12:
                fmt, size = "express", 800.0
            elif mod20 < 17:
                fmt, size = "standard", 2500.0
            else:
                fmt, size = "flagship", 5100.0
        else:
            raise ValueError(f"Unknown store_size_profile: {store_size_profile}")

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

    cold_ids: set[str] = set()
    if n_cold > 0:
        step = max(1, n_stores // n_cold)
        for idx in range(0, n_stores, step):
            if len(cold_ids) < n_cold:
                cold_ids.add(stores[idx].store_id)
    return stores, cold_ids


def _draw_overdispersed_poisson(
    rng: np.random.Generator,
    mu: float,
    mode: str | None,
    phi: float | None,
) -> int:
    """Draw integer count from Poisson(mu), NB2(shape=phi, mean=mu), or Linear-VMR(d=phi, mean=mu)."""
    if mu <= 0.0:
        return 0
    if mode is None or phi is None:
        return int(rng.poisson(mu))
    if mode == "nb2":
        lam_day = float(rng.gamma(phi, mu / phi))
        return int(rng.poisson(lam_day))
    if mode == "vmr":
        if phi <= 1.0:
            return int(rng.poisson(mu))
        shape_t = mu / (phi - 1.0)
        lam_day = float(rng.gamma(shape_t, phi - 1.0))
        return int(rng.poisson(lam_day))
    raise ValueError(f"Unknown daily_overdisp_mode: {mode}")


def _eval_audit_dataset(task_args: tuple[AuditScenarioSpec, int, int, dict[str, Any]]) -> dict[str, Any]:
    """Run one completely independent outer dataset trial with full calibration & EB telemetry."""
    spec, trial_idx, rng_seed, stats_cfg = task_args
    t0_wall = time.perf_counter()
    rng = np.random.default_rng(rng_seed)

    stores, cold_ids = build_stores_profiled(
        spec.n_stores,
        cold_start_fraction=spec.cold_start_fraction,
        store_size_profile=spec.store_size_profile,
    )
    stores_by_id = {s.store_id: s for s in stores}
    exposure_cfg = {"exposure_field": "store_size", "cold_start": {"min_history_days": 7}}
    ew = compute_store_exposure_weights(stores, exposure_cfg)
    cats = [f"Val_Cat_{j:02d}" for j in range(spec.n_categories)]
    pairs = [(s.store_id, c) for s in stores for c in cats]
    m = len(pairs)

    t0 = datetime(2026, 11, 1, 0, 0)
    n_total_days = spec.hist_days + spec.guard_days + spec.horizon_days
    all_dates = [t0.date() + timedelta(days=d) for d in range(n_total_days)]
    hist_dates = all_dates[: spec.hist_days]
    guard_dates = all_dates[spec.hist_days : spec.hist_days + spec.guard_days]
    hor_dates = all_dates[spec.hist_days + spec.guard_days :]
    history_end_excl = datetime.combine(hist_dates[-1] + timedelta(days=1), datetime.min.time())

    wf_true = v2.DEFAULT_WEEKDAY_CURVE if spec.weekday_variation else v2.FLAT_WEEKDAY_CURVE
    window_sizes = list(stats_cfg["detectors"]["burst"]["rolling_window_days"])
    kappa = float(stats_cfg["detectors"]["cusum"]["shift_multiplier_kappa"])
    min_mu0 = float(stats_cfg["detectors"]["cusum"]["min_mu0"])
    n_mc = int(stats_cfg["multiple_testing"]["monte_carlo_null_simulations"])
    fdr_alpha = float(stats_cfg["multiple_testing"]["fdr_alpha"])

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

    # Optional contemporaneous same-day store shocks (correlates all categories inside store s on day d)
    shared_day_mult: dict[tuple[str, date], float] = {}
    if spec.shared_day_shock_shape is not None:
        sh = spec.shared_day_shock_shape
        for s in stores:
            for d in all_dates:
                shared_day_mult[(s.store_id, d)] = float(rng.gamma(sh, 1.0 / sh))

    # Determine which categories receive daily overdispersion (all when frac >= 1.0)
    if spec.daily_overdisp_mode is not None and spec.overdisp_null_only_cat_fraction < 1.0:
        n_od_cats = max(1, int(round(spec.n_categories * spec.overdisp_null_only_cat_fraction)))
        od_cats = set(cats[:n_od_cats])
    elif spec.daily_overdisp_mode is not None:
        od_cats = set(cats)
    else:
        od_cats = set()

    # Plant alternatives (if overdisp_null_only_cat_fraction < 1.0, keep incidents in non-OD categories)
    planted: dict[tuple[str, str], dict[str, Any]] = {}
    if spec.suite == "mixed":
        candidate_indices = [
            i for i, (_, c) in enumerate(pairs) if (spec.overdisp_null_only_cat_fraction >= 1.0 or c not in od_cats)
        ]
        chosen_indices: set[int] = set()
        kinds_to_assign: list[str] = (
            ["strong_burst"] * spec.n_strong_burst
            + ["strong_gradual"] * spec.n_strong_gradual
            + ["weak_boundary"] * spec.n_weak_boundary
        )

        if spec.correlated_cluster_shocks > 0:
            elig_cats = [c for c in cats if (spec.overdisp_null_only_cat_fraction >= 1.0 or c not in od_cats)]
            store_choices = rng.choice(
                len(stores), size=min(spec.correlated_cluster_shocks, len(stores)), replace=False
            )
            for s_idx in store_choices:
                sid = stores[int(s_idx)].store_id
                c_choices = rng.choice(len(elig_cats), size=min(3, len(elig_cats)), replace=False)
                for c_idx in c_choices:
                    pair = (sid, elig_cats[int(c_idx)])
                    if pair not in planted and kinds_to_assign:
                        planted[pair] = {"kind": kinds_to_assign.pop(0)}
                        chosen_indices.add(pairs.index(pair))

        if spec.plant_in_cold_start and cold_ids and kinds_to_assign:
            cold_pool = [i for i in candidate_indices if pairs[i][0] in cold_ids and i not in chosen_indices]
            n_cs = min(len(cold_pool), max(1, len(kinds_to_assign) // 2))
            if n_cs > 0:
                for p_idx in rng.choice(cold_pool, size=n_cs, replace=False):
                    planted[pairs[int(p_idx)]] = {"kind": kinds_to_assign.pop(0)}
                    chosen_indices.add(int(p_idx))

        if kinds_to_assign:
            rem_pool = [i for i in candidate_indices if i not in chosen_indices]
            pick = rng.choice(rem_pool, size=len(kinds_to_assign), replace=False)
            for p_idx, k_kind in zip(pick, kinds_to_assign):
                planted[pairs[int(p_idx)]] = {"kind": k_kind}

    # Generate daily counts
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
        use_od_mode = spec.daily_overdisp_mode if c in od_cats else None
        use_od_phi = spec.daily_overdisp_phi if c in od_cats else None

        extra_daily = np.zeros(len(hor_dates), dtype=np.float64)
        if (sid, c) in planted:
            onset, strength_grp, mech_grp = v2._inject_incident_spec(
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
        for d in hist_dates + guard_dates:
            if d in hist_dates and d not in st_hist_set:
                continue
            day_mult = shared_day_mult.get((sid, d), 1.0)
            mu = lam * ew[sid] * wf_true[d.weekday()] * day_mult
            dmap[d] = _draw_overdispersed_poisson(rng, mu, use_od_mode, use_od_phi)
        for hi, d in enumerate(hor_dates):
            day_mult = shared_day_mult.get((sid, d), 1.0)
            mu = lam * ew[sid] * wf_true[d.weekday()] * day_mult + float(extra_daily[hi])
            dmap[d] = _draw_overdispersed_poisson(rng, mu, use_od_mode, use_od_phi)
        daily_counts[(sid, c)] = dmap

    # Weekday factor estimation from pre-horizon history only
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
    wf_max_err = max(abs(wf_est[d] - wf_true[d]) for d in range(7))

    # Empirical Bayes priors from pre-horizon history only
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

    global_means = [a0 / b0 for (lvl, _), (a0, b0) in priors.items() if lvl == "global"]
    global_betas = [b0 for (lvl, _), (_, b0) in priors.items() if lvl == "global"]
    eb_diag = {
        "mean_global_rate_est": float(np.mean(global_means)) if global_means else 0.0,
        "mean_global_beta_est": float(np.mean(global_betas)) if global_betas else 0.0,
    }

    p_combs: list[float] = []
    p_cusums: list[float] = []
    p_bursts: list[float] = []
    posts: list[GammaPosterior] = []
    h_counts_all: list[list[int]] = []
    total_mc_draws = 0
    bc_stopped_cnt = 0
    max_budget_cnt = 0
    pearson_num = 0.0
    pearson_n = 0
    baseline_obs_pairs: list[tuple[float, float]] = []

    for sid, c in pairs:
        if sid in cold_ids:
            st_hist_start = (
                datetime.combine(hist_dates[-spec.cold_start_hist_days], datetime.min.time())
                if spec.cold_start_hist_days > 0
                else history_end_excl
            )
            st_hist = hist_dates[-spec.cold_start_hist_days :] if spec.cold_start_hist_days > 0 else []
        else:
            st_hist_start = t0
            st_hist = hist_dates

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
        # Out-of-sample historical residual dispersion (70/30 pre-horizon split, mirroring runner.py)
        if sid not in cold_ids and len(st_hist) >= 6:
            split_idx = max(4, int(len(st_hist) * 0.70))
            fit_dates = st_hist[:split_idx]
            val_dates = st_hist[split_idx:]
            fit_end_excl = datetime.combine(fit_dates[-1] + timedelta(days=1), datetime.min.time())
            val_post = build_gamma_posterior(
                store=stores_by_id[sid],
                issue_type=c,
                history_start=st_hist_start,
                history_end_exclusive=fit_end_excl,
                daily_counts=daily_counts[(sid, c)],
                exposure_weights=ew,
                weekday_factors=wf_est,
                priors=priors,
                exposure_cfg=exposure_cfg,
                stats_cfg=stats_cfg,
            )
            for d in val_dates:
                mu_hat = expected_daily_rate(val_post, d, wf_est)
                y_obs = float(daily_counts[(sid, c)][d])
                baseline_obs_pairs.append((y_obs, mu_hat))
                pearson_num += (y_obs - mu_hat) ** 2
                pearson_n += mu_hat  # weighted variance-to-mean estimator sum((y-mu)^2)/sum(mu)

        hc = [int(daily_counts[(sid, c)][d]) for d in hor_dates]
        hr = [expected_daily_rate(post, d, wf_est) for d in hor_dates]
        _, _, cm = compute_poisson_cusum_series(hc, hr, shift_multiplier_kappa=kappa, min_mu0=min_mu0)
        mbp, _, _, _ = rolling_window_burst_series(hor_dates, hc, post, wf_est, window_sizes)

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
        sims_used = int(det["cusum_sims_used"])
        total_mc_draws += sims_used
        if det["besag_clifford_stopped"]:
            bc_stopped_cnt += 1
        if sims_used >= int(det["max_mc_budget"]):
            max_budget_cnt += 1

        pc = float(det["p_cusum"])
        pb = float(det["p_burst_horizon"])
        p_cusums.append(pc)
        p_bursts.append(pb)
        p_combs.append(combine_dependent_pvalues(pc, pb))
        posts.append(post)
        h_counts_all.append(hc)

    q_vals = apply_by_fdr(p_combs)
    hor_totals = [sum(hc) for hc in h_counts_all]
    h_m = sum(1.0 / i for i in range(1, m + 1))

    # Threshold evaluations + store-format / cold-start stratification + trigger attribution
    thresholds = (0.05, 0.01, 0.15)
    per_thr: dict[str, dict[str, Any]] = {}
    for thr in thresholds:
        v = 0
        tp = 0
        v_gated = 0
        tp_gated = 0
        fp_by_fmt = {"express": 0, "standard": 0, "flagship": 0, "cold_start": 0}
        null_by_fmt = {"express": 0, "standard": 0, "flagship": 0, "cold_start": 0}
        tp_by_fmt = {"express": 0, "standard": 0, "flagship": 0, "cold_start": 0}
        alt_by_fmt = {"express": 0, "standard": 0, "flagship": 0, "cold_start": 0}
        fp_trigger = {"cusum_only": 0, "burst_only": 0, "both": 0}
        tp_trigger = {"cusum_only": 0, "burst_only": 0, "both": 0}
        group_counts = {
            "strong": [0, 0],
            "weak": [0, 0],
            "sudden_burst": [0, 0],
            "gradual_drift": [0, 0],
            "weak_burst": [0, 0],
            "weak_drift": [0, 0],
        }
        fp_od_cats = 0
        null_od_cats = 0

        r_total_thr = sum(1 for qv in q_vals if qv <= thr)
        by_cut_p = (thr * r_total_thr) / (m * h_m) if r_total_thr > 0 else 0.0

        for pair, qv, pc, pb, tot_cnt in zip(pairs, q_vals, p_cusums, p_bursts, hor_totals):
            sid, cat = pair
            fmt = stores_by_id[sid].store_format
            is_cs = sid in cold_ids
            rej = qv <= thr
            rej_g = rej and (tot_cnt >= 2)
            # Trigger attribution at the dataset's actual BY critical p-value cutoff (Bonferroni factor 2)
            cusum_hit = (2.0 * pc) <= by_cut_p + 1e-15
            burst_hit = (2.0 * pb) <= by_cut_p + 1e-15

            if pair in planted:
                meta = planted[pair]
                group_counts[meta["strength"]][1] += 1
                group_counts[meta["mechanism"]][1] += 1
                alt_by_fmt[fmt] += 1
                if is_cs:
                    alt_by_fmt["cold_start"] += 1
                if rej:
                    tp += 1
                    group_counts[meta["strength"]][0] += 1
                    group_counts[meta["mechanism"]][0] += 1
                    tp_by_fmt[fmt] += 1
                    if is_cs:
                        tp_by_fmt["cold_start"] += 1
                    if cusum_hit and burst_hit:
                        tp_trigger["both"] += 1
                    elif cusum_hit:
                        tp_trigger["cusum_only"] += 1
                    else:
                        tp_trigger["burst_only"] += 1
                if rej_g:
                    tp_gated += 1
            else:
                null_by_fmt[fmt] += 1
                if is_cs:
                    null_by_fmt["cold_start"] += 1
                if cat in od_cats:
                    null_od_cats += 1
                if rej:
                    v += 1
                    fp_by_fmt[fmt] += 1
                    if is_cs:
                        fp_by_fmt["cold_start"] += 1
                    if cat in od_cats:
                        fp_od_cats += 1
                    if cusum_hit and burst_hit:
                        fp_trigger["both"] += 1
                    elif cusum_hit:
                        fp_trigger["cusum_only"] += 1
                    else:
                        fp_trigger["burst_only"] += 1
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
            "fp_by_fmt": fp_by_fmt,
            "null_by_fmt": null_by_fmt,
            "tp_by_fmt": tp_by_fmt,
            "alt_by_fmt": alt_by_fmt,
            "fp_trigger": fp_trigger,
            "tp_trigger": tp_trigger,
            "fp_od_cats": fp_od_cats,
            "null_od_cats": null_od_cats,
        }

    # Exact prefix detection delay at q_BY <= 0.05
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
            d_days = v2._prefix_detection_day(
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

    # Marginal calibration separately for p_cusum, p_burst_horizon, p_comb on true nulls
    null_indices = [i for i, p in enumerate(pairs) if p not in planted]
    null_pc = [p_combs[i] for i in null_indices]
    null_cus = [p_cusums[i] for i in null_indices]
    null_bur = [p_bursts[i] for i in null_indices]
    bval = validate_historical_baseline(baseline_obs_pairs)

    return {
        "trial_idx": trial_idx,
        "rng_seed": rng_seed,
        "mc_draws": total_mc_draws,
        "bc_stopped": bc_stopped_cnt,
        "max_budget_hits": max_budget_cnt,
        "duration_s": time.perf_counter() - t0_wall,
        "per_thr": per_thr,
        "delays": delays_by_group,
        "eb_diag": eb_diag,
        "wf_max_err": wf_max_err,
        "hist_pearson_disp": float(pearson_num / max(pearson_n, 1e-9)),
        "hist_poisson_deviance": float(bval.get("mean_poisson_deviance", 0.0)),
        "null_cal": {
            "n_null": len(null_indices),
            "p_comb": {f"{t:.4f}": sum(x <= t for x in null_pc) for t in (0.05, 0.01, 0.002, 0.0005)},
            "p_cusum": {f"{t:.4f}": sum(x <= t for x in null_cus) for t in (0.05, 0.01, 0.002, 0.0005)},
            "p_burst": {f"{t:.4f}": sum(x <= t for x in null_bur) for t in (0.05, 0.01, 0.002, 0.0005)},
        },
    }


def run_audit_scenario(spec: AuditScenarioSpec, stats_cfg: dict[str, Any], workers: int = 8) -> dict[str, Any]:
    """Run B independent datasets for one AuditScenarioSpec and aggregate full statistics."""
    t_start = time.perf_counter()
    ss = np.random.SeedSequence(spec.base_seed)
    child_seeds = [int(s.generate_state(1, dtype=np.uint32)[0]) for s in ss.spawn(spec.n_datasets)]
    tasks = [(spec, i, child_seeds[i], stats_cfg) for i in range(spec.n_datasets)]

    if workers > 1 and spec.n_datasets > 1:
        chunk = max(1, spec.n_datasets // (workers * 4))
        with ProcessPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(_eval_audit_dataset, tasks, chunksize=chunk))
    else:
        results = [_eval_audit_dataset(t) for t in tasks]

    wall_s = time.perf_counter() - t_start
    m = spec.n_stores * spec.n_categories
    m1 = spec.n_strong_burst + spec.n_strong_gradual + spec.n_weak_boundary
    m0 = m - m1
    b = len(results)
    total_mc = sum(r["mc_draws"] for r in results)

    summary_by_thr: dict[str, Any] = {}
    for thr_key in ("0.05", "0.01", "0.15"):
        fdp_list = [r["per_thr"][thr_key]["FDP"] for r in results]
        fdp_g_list = [r["per_thr"][thr_key]["FDP_gated"] for r in results]
        any_false_list = [r["per_thr"][thr_key]["any_false"] for r in results]
        ph_rates = [r["per_thr"][thr_key]["V"] / max(m0, 1) for r in results]

        tp_sum = sum(r["per_thr"][thr_key]["TP"] for r in results)
        fp_sum = sum(r["per_thr"][thr_key]["V"] for r in results)
        fn_sum = sum(r["per_thr"][thr_key]["FN"] for r in results)
        tn_sum = sum(r["per_thr"][thr_key]["TN"] for r in results)
        tp_g_sum = sum(r["per_thr"][thr_key]["TP_gated"] for r in results)
        fp_g_sum = sum(r["per_thr"][thr_key]["V_gated"] for r in results)

        fdr_ci = v2.mean_ci_95(fdp_list)
        fdr_g_ci = v2.mean_ci_95(fdp_g_list)
        v_ds = sum(any_false_list)
        fwer_val = v_ds / b
        fwer_ci = v2.wilson_ci(v_ds, b)
        ph_ci = v2.mean_ci_95(ph_rates)

        # Exact global-null identity check
        exact_fdr_eq_fwer = abs(fdr_ci["mean"] - fwer_val) < 1e-12 if m1 == 0 else None

        # Format stratification
        fmt_strat = {}
        for fmt in ("express", "standard", "flagship", "cold_start"):
            f_fp = sum(r["per_thr"][thr_key]["fp_by_fmt"][fmt] for r in results)
            f_null = sum(r["per_thr"][thr_key]["null_by_fmt"][fmt] for r in results)
            f_tp = sum(r["per_thr"][thr_key]["tp_by_fmt"][fmt] for r in results)
            f_alt = sum(r["per_thr"][thr_key]["alt_by_fmt"][fmt] for r in results)
            if f_null > 0 or f_alt > 0:
                fmt_strat[fmt] = {
                    "fp": f_fp,
                    "null_hypotheses": f_null,
                    "ph_far": f_fp / max(f_null, 1),
                    "tp": f_tp,
                    "alt_hypotheses": f_alt,
                    "recall": (f_tp / f_alt) if f_alt > 0 else None,
                }

        fp_trig = {
            k: sum(r["per_thr"][thr_key]["fp_trigger"][k] for r in results)
            for k in ("cusum_only", "burst_only", "both")
        }
        tp_trig = {
            k: sum(r["per_thr"][thr_key]["tp_trigger"][k] for r in results)
            for k in ("cusum_only", "burst_only", "both")
        }

        fp_od = sum(r["per_thr"][thr_key]["fp_od_cats"] for r in results)
        null_od = sum(r["per_thr"][thr_key]["null_od_cats"] for r in results)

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
            "datasets_with_false_discovery": v_ds,
            "empirical_fwer_ci95": [fwer_ci[0], fwer_ci[1]],
            "exact_fdr_equals_fwer": exact_fdr_eq_fwer,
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
            "format_stratification": fmt_strat,
            "fp_trigger_attribution": fp_trig,
            "tp_trigger_attribution": tp_trig,
            "overdisp_category_null_far": (fp_od / null_od) if null_od > 0 else None,
            "overdisp_category_fp": fp_od,
            "overdisp_category_nulls": null_od,
        }
        if m1 > 0:
            rec_per_ds = [r["per_thr"][thr_key]["TP"] / m1 for r in results]
            rec_ci = v2.mean_ci_95(rec_per_ds)
            recall_val = tp_sum / (b * m1)
            block.update(
                {
                    "recall": recall_val,
                    "detection_rate": recall_val,
                    "recall_ci95": [rec_ci["ci_low"], rec_ci["ci_high"]],
                    "missed_incident_rate": fn_sum / (b * m1),
                }
            )
            group_stats = {}
            for grp in ("strong", "weak", "sudden_burst", "gradual_drift", "weak_burst", "weak_drift"):
                g_tp = sum(r["per_thr"][thr_key]["group_counts"][grp][0] for r in results)
                g_tot = sum(r["per_thr"][thr_key]["group_counts"][grp][1] for r in results)
                if g_tot > 0:
                    w_lo, w_hi = v2.wilson_ci(g_tp, g_tot)
                    group_stats[grp] = {
                        "tp": g_tp,
                        "total": g_tot,
                        "recall": g_tp / g_tot,
                        "missed_rate": 1.0 - (g_tp / g_tot),
                        "ci95_wilson_unclustered": [w_lo, w_hi],
                    }
            block["by_incident_group"] = group_stats
        summary_by_thr[thr_key] = block

    delay_summary = {}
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

    null_tot = sum(r["null_cal"]["n_null"] for r in results)
    null_cal = {"n_null_hypotheses": null_tot}
    for kind in ("p_comb", "p_cusum", "p_burst"):
        null_cal[kind] = {
            t_key: sum(r["null_cal"][kind][t_key] for r in results) / max(null_tot, 1)
            for t_key in ("0.0500", "0.0100", "0.0020", "0.0005")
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
        "mean_mc_draws_per_hyp": float(total_mc / max(b * m, 1)),
        "besag_clifford_stop_rate": float(sum(r["bc_stopped"] for r in results) / max(b * m, 1)),
        "max_mc_budget_hit_rate": float(sum(r["max_budget_hits"] for r in results) / max(b * m, 1)),
        "peak_rss_mib": float(v2._peak_rss_mib()),
        "eb_diagnostics": {
            "true_gamma_mean": float(spec.gamma_shape / spec.gamma_rate),
            "true_gamma_rate": float(spec.gamma_rate),
            "mean_estimated_global_rate": float(np.mean([r["eb_diag"]["mean_global_rate_est"] for r in results])),
            "mean_estimated_global_beta": float(np.mean([r["eb_diag"]["mean_global_beta_est"] for r in results])),
            "mean_weekday_linf_error": float(np.mean([r["wf_max_err"] for r in results])),
            "mean_hist_pearson_dispersion": float(np.mean([r["hist_pearson_disp"] for r in results])),
            "mean_hist_poisson_deviance": float(np.mean([r["hist_poisson_deviance"] for r in results])),
        },
        "thresholds": summary_by_thr,
        "detection_delay_at_0_05": delay_summary,
        "marginal_null_calibration": null_cal,
    }


def _marginal_worker(
    args: tuple[GammaPosterior, int, str | None, float | None, float, float, int, list[int], float, float, int, int],
) -> dict[str, Any]:
    """Simulate a chunk of single-hypothesis null draws under GP, NB2, Linear-VMR, or Oracle."""
    post, n_rep, od_mode, od_phi, true_shape, true_rate, m_hyp, window_sizes, kappa, min_mu0, n_mc, chunk_seed = args
    rng = np.random.default_rng(chunk_seed)
    ss = np.random.SeedSequence(chunk_seed + 777)
    mc_seeds = [int(x.generate_state(1, dtype=np.uint32)[0]) for x in ss.spawn(n_rep)]
    t0 = datetime(2026, 11, 1)
    hor_dates = [t0.date() + timedelta(days=24 + i) for i in range(14)]
    wf = v2.FLAT_WEEKDAY_CURVE
    h_rates = [expected_daily_rate(post, d, wf) for d in hor_dates]
    daily_exp = np.array([post.exposure_weight * wf[d.weekday()] for d in hor_dates])

    pc_list: list[float] = []
    pb_list: list[float] = []
    pcomb_list: list[float] = []
    sims_tot = 0
    bc_stopped = 0
    for i in range(n_rep):
        lam = float(rng.gamma(true_shape, 1.0 / true_rate))
        cnts = [_draw_overdispersed_poisson(rng, float(lam * de), od_mode, od_phi) for de in daily_exp]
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
            seed=mc_seeds[i],
            n_hypotheses=m_hyp,
            fdr_alpha=0.05,
        )
        sims_tot += int(det["cusum_sims_used"])
        if det["besag_clifford_stopped"]:
            bc_stopped += 1
        pc = float(det["p_cusum"])
        pb = float(det["p_burst_horizon"])
        pc_list.append(pc)
        pb_list.append(pb)
        pcomb_list.append(combine_dependent_pvalues(pc, pb))

    return {
        "pc": pc_list,
        "pb": pb_list,
        "pcomb": pcomb_list,
        "sims": sims_tot,
        "bc_stopped": bc_stopped,
    }


def run_oracle_and_marginal_diagnostics(
    stats_cfg: dict[str, Any], workers: int = 8, quick: bool = False
) -> list[dict[str, Any]]:
    """Quantify individual detector calibration (p_cusum, p_burst_h, p_comb) across GP, Oracle, NB2, VMR."""
    window_sizes = list(stats_cfg["detectors"]["burst"]["rolling_window_days"])
    kappa = float(stats_cfg["detectors"]["cusum"]["shift_multiplier_kappa"])
    min_mu0 = float(stats_cfg["detectors"]["cusum"]["min_mu0"])
    n_mc = int(stats_cfg["multiple_testing"]["monte_carlo_null_simulations"])

    # Format: (id, m_hyp, post, od_mode, od_phi, true_shape, true_rate, n_draws, base_seed)
    n_main = 1500 if quick else 8000
    configs = [
        # Well-specified GP reference (Moderate, Sparse, Flagship, High-rate)
        (
            "MDIAG-GP-MOD",
            300,
            GammaPosterior("D1", "West", "C", 3.0, 20.0, 1.0, False, "diag", 21),
            None,
            None,
            3.0,
            20.0,
            n_main,
            71001,
        ),
        (
            "MDIAG-GP-FLAGSHIP",
            300,
            GammaPosterior("D2", "West", "C", 3.0, 20.0, 2.125, False, "diag", 21),
            None,
            None,
            3.0,
            20.0,
            n_main,
            71002,
        ),
        (
            "MDIAG-GP-SPARSE",
            300,
            GammaPosterior("D3", "West", "C", 0.5, 40.0, 0.5, False, "diag", 21),
            None,
            None,
            0.5,
            40.0,
            n_main,
            71003,
        ),
        (
            "MDIAG-GP-HIGH",
            300,
            GammaPosterior("D4", "West", "C", 12.0, 20.0, 2.0, False, "diag", 21),
            None,
            None,
            12.0,
            20.0,
            n_main,
            71004,
        ),
        # True Fixed Lambda Oracle (zero posterior uncertainty) under GP vs NB2(phi=2) vs VMR(2.0)
        (
            "MDIAG-ORACLE-LAM-GP",
            300,
            GammaPosterior("D5", "West", "C", 150000.0, 1000000.0, 1.0, False, "oracle", 999),
            None,
            None,
            150000.0,
            1000000.0,
            n_main,
            71005,
        ),
        (
            "MDIAG-ORACLE-LAM-NB2-PHI2",
            300,
            GammaPosterior("D6", "West", "C", 150000.0, 1000000.0, 1.0, False, "oracle", 999),
            "nb2",
            2.0,
            150000.0,
            1000000.0,
            n_main,
            71006,
        ),
        (
            "MDIAG-ORACLE-LAM-VMR2",
            300,
            GammaPosterior("D7", "West", "C", 150000.0, 1000000.0, 1.0, False, "oracle", 999),
            "vmr",
            2.0,
            150000.0,
            1000000.0,
            n_main,
            71007,
        ),
        # NB2 intra-day dose response on Moderate (0.15/d) & Flagship (0.319/d) & High (1.20/d)
        (
            "MDIAG-NB2-MOD-PHI5.0",
            300,
            GammaPosterior("D8", "West", "C", 3.0, 20.0, 1.0, False, "diag", 21),
            "nb2",
            5.0,
            3.0,
            20.0,
            n_main,
            71008,
        ),
        (
            "MDIAG-NB2-MOD-PHI2.0",
            300,
            GammaPosterior("D9", "West", "C", 3.0, 20.0, 1.0, False, "diag", 21),
            "nb2",
            2.0,
            3.0,
            20.0,
            n_main,
            71009,
        ),
        (
            "MDIAG-NB2-MOD-PHI1.5",
            300,
            GammaPosterior("D10", "West", "C", 3.0, 20.0, 1.0, False, "diag", 21),
            "nb2",
            1.5,
            3.0,
            20.0,
            n_main,
            71010,
        ),
        (
            "MDIAG-NB2-MOD-PHI0.75",
            300,
            GammaPosterior("D11", "West", "C", 3.0, 20.0, 1.0, False, "diag", 21),
            "nb2",
            0.75,
            3.0,
            20.0,
            n_main,
            71011,
        ),
        (
            "MDIAG-NB2-FLAGSHIP-PHI2.0",
            300,
            GammaPosterior("D12", "West", "C", 4.65, 31.0, 2.125, False, "diag", 21),
            "nb2",
            2.0,
            4.65,
            31.0,
            n_main,
            71012,
        ),
        (
            "MDIAG-NB2-HIGH-PHI2.0",
            300,
            GammaPosterior("D13", "West", "C", 12.0, 20.0, 2.0, False, "diag", 21),
            "nb2",
            2.0,
            12.0,
            20.0,
            n_main,
            71013,
        ),
        # Linear-VMR intra-day dose response (constant Var/Mean = d regardless of rate)
        (
            "MDIAG-VMR-MOD-1.25",
            300,
            GammaPosterior("D14", "West", "C", 3.0, 20.0, 1.0, False, "diag", 21),
            "vmr",
            1.25,
            3.0,
            20.0,
            n_main,
            71014,
        ),
        (
            "MDIAG-VMR-MOD-1.50",
            300,
            GammaPosterior("D15", "West", "C", 3.0, 20.0, 1.0, False, "diag", 21),
            "vmr",
            1.50,
            3.0,
            20.0,
            n_main,
            71015,
        ),
        (
            "MDIAG-VMR-MOD-2.00",
            300,
            GammaPosterior("D16", "West", "C", 3.0, 20.0, 1.0, False, "diag", 21),
            "vmr",
            2.00,
            3.0,
            20.0,
            n_main,
            71016,
        ),
        (
            "MDIAG-VMR-MOD-3.00",
            300,
            GammaPosterior("D17", "West", "C", 3.0, 20.0, 1.0, False, "diag", 21),
            "vmr",
            3.00,
            3.0,
            20.0,
            n_main,
            71017,
        ),
    ]

    out: list[dict[str, Any]] = []
    for diag_id, m_hyp, post, od_mode, od_phi, tr_shape, tr_rate, n_draws, bseed in configs:
        t_s = time.perf_counter()
        n_chunks = min(workers, max(1, n_draws // 250))
        per_chunk = [n_draws // n_chunks + (1 if k < n_draws % n_chunks else 0) for k in range(n_chunks)]
        ss = np.random.SeedSequence(bseed)
        c_seeds = [int(x.generate_state(1, dtype=np.uint32)[0]) for x in ss.spawn(n_chunks)]
        tasks = [
            (
                post,
                per_chunk[k],
                od_mode,
                od_phi,
                tr_shape,
                tr_rate,
                m_hyp,
                window_sizes,
                kappa,
                min_mu0,
                n_mc,
                c_seeds[k],
            )
            for k in range(n_chunks)
        ]
        if workers > 1 and n_chunks > 1:
            with ProcessPoolExecutor(max_workers=workers) as pool:
                chunks = list(pool.map(_marginal_worker, tasks))
        else:
            chunks = [_marginal_worker(t) for t in tasks]

        pc = np.asarray([x for ch in chunks for x in ch["pc"]], dtype=np.float64)
        pb = np.asarray([x for ch in chunks for x in ch["pb"]], dtype=np.float64)
        pcomb = np.asarray([x for ch in chunks for x in ch["pcomb"]], dtype=np.float64)
        sims_tot = sum(ch["sims"] for ch in chunks)
        bc_stop = sum(ch["bc_stopped"] for ch in chunks)
        rho_sp = float(spearmanr(-np.log10(np.clip(pc, 1e-12, 1.0)), -np.log10(np.clip(pb, 1e-12, 1.0))).statistic)

        thrs = [0.05, 0.01, 0.005, 0.002, 0.001, 0.0005]
        cal = {}
        for t in thrs:
            c_cnt = int(np.sum(pcomb <= t))
            ci = v2.wilson_ci(c_cnt, len(pcomb))
            cal[f"{t:.4f}"] = {
                "p_cusum_rate": float(np.mean(pc <= t)),
                "p_burst_h_rate": float(np.mean(pb <= t)),
                "p_comb_rate": float(c_cnt / len(pcomb)),
                "p_comb_ci95": [ci[0], ci[1]],
            }
        out.append(
            {
                "id": diag_id,
                "od_mode": od_mode or "exact_gp",
                "od_phi": od_phi,
                "mu_daily": float(post.exposure_weight * post.alpha / post.beta),
                "n_draws": len(pcomb),
                "total_mc_draws": int(sims_tot),
                "besag_clifford_stop_rate": float(bc_stop / len(pcomb)),
                "spearman_corr_neglog10_cusum_burst": rho_sp,
                "runtime_seconds": float(time.perf_counter() - t_s),
                "calibration": cal,
            }
        )
    return out


def _repeated_year_worker(args: tuple[int, int, int, int, dict[str, Any], int]) -> dict[str, Any]:
    """Simulate 1 full year (26 non-overlapping 14-day horizons) under exact GP null."""
    n_stores, n_cats, n_horizons, _, stats_cfg, sim_seed = args
    rng = np.random.default_rng(sim_seed)
    stores, _ = build_stores_profiled(n_stores, 0.0, "default")
    stores_by_id = {s.store_id: s for s in stores}
    exposure_cfg = {"exposure_field": "store_size", "cold_start": {"min_history_days": 7}}
    ew = compute_store_exposure_weights(stores, exposure_cfg)
    cats = [f"Val_Cat_{j:02d}" for j in range(n_cats)]
    pairs = [(s.store_id, c) for s in stores for c in cats]
    m = len(pairs)

    hist_days = 21
    guard_days = 3
    hor_days = 14
    total_days = hist_days + guard_days + n_horizons * hor_days
    t0 = datetime(2026, 1, 1, 0, 0)
    all_dates = [t0.date() + timedelta(days=d) for d in range(total_days)]
    wf_true = v2.DEFAULT_WEEKDAY_CURVE
    window_sizes = list(stats_cfg["detectors"]["burst"]["rolling_window_days"])
    kappa = float(stats_cfg["detectors"]["cusum"]["shift_multiplier_kappa"])
    min_mu0 = float(stats_cfg["detectors"]["cusum"]["min_mu0"])
    n_mc = int(stats_cfg["multiple_testing"]["monte_carlo_null_simulations"])
    fdr_alpha = float(stats_cfg["multiple_testing"]["fdr_alpha"])

    daily_counts: dict[tuple[str, str], dict[date, int]] = {}
    for sid, c in pairs:
        lam = float(rng.gamma(1.5, 1.0 / 10.0))
        daily_counts[(sid, c)] = {d: int(rng.poisson(lam * ew[sid] * wf_true[d.weekday()])) for d in all_dates}

    horizon_fa_05: list[int] = []
    horizon_v_05: list[int] = []
    sims_tot = 0
    for h_idx in range(n_horizons):
        h_start_idx = hist_days + guard_days + h_idx * hor_days
        hor_dates = all_dates[h_start_idx : h_start_idx + hor_days]
        hist_end_idx = h_start_idx - guard_days
        cur_hist_dates = all_dates[max(0, hist_end_idx - hist_days) : hist_end_idx]
        cur_hist_start = datetime.combine(cur_hist_dates[0], datetime.min.time())
        cur_hist_end_excl = datetime.combine(cur_hist_dates[-1] + timedelta(days=1), datetime.min.time())

        wf_recs = [
            (datetime(d.year, d.month, d.day), float(sum(daily_counts[(s.store_id, c)][d] for c in cats)))
            for s in stores
            for d in cur_hist_dates
        ]
        wf_est = estimate_weekday_factors(wf_recs, 0.25, 3.0)
        hist_exp = {s.store_id: sum(ew[s.store_id] * wf_est[d.weekday()] for d in cur_hist_dates) for s in stores}
        h_stats = {
            (sid, c): (float(sum(daily_counts[(sid, c)][d] for d in cur_hist_dates)), hist_exp[sid]) for sid, c in pairs
        }
        priors = estimate_empirical_bayes_priors(h_stats, stores_by_id, 0.5, 5.0)
        p_combs = []
        for sid, c in pairs:
            post = build_gamma_posterior(
                stores_by_id[sid],
                c,
                cur_hist_start,
                cur_hist_end_excl,
                daily_counts[(sid, c)],
                ew,
                wf_est,
                priors,
                exposure_cfg,
                stats_cfg,
            )
            hc = [daily_counts[(sid, c)][d] for d in hor_dates]
            hr = [expected_daily_rate(post, d, wf_est) for d in hor_dates]
            _, _, cm = compute_poisson_cusum_series(hc, hr, kappa, min_mu0)
            mbp, _, _, _ = rolling_window_burst_series(hor_dates, hc, post, wf_est, window_sizes)
            det = calibrate_horizon_pvalues_with_details(
                cm,
                mbp,
                post,
                hor_dates,
                wf_est,
                window_sizes,
                kappa,
                min_mu0,
                n_simulations=n_mc,
                seed=int(rng.integers(1, 2**31 - 1)),
                n_hypotheses=m,
                fdr_alpha=fdr_alpha,
            )
            sims_tot += int(det["cusum_sims_used"])
            p_combs.append(combine_dependent_pvalues(float(det["p_cusum"]), float(det["p_burst_horizon"])))
        q_vals = apply_by_fdr(p_combs)
        v = sum(1 for qv in q_vals if qv <= 0.05)
        horizon_fa_05.append(1 if v >= 1 else 0)
        horizon_v_05.append(v)

    return {
        "any_year_fa": 1 if sum(horizon_fa_05) >= 1 else 0,
        "year_fa_horizons": sum(horizon_fa_05),
        "year_total_v": sum(horizon_v_05),
        "n_horizons": n_horizons,
        "sims": sims_tot,
    }


def run_repeated_horizon_simulation(
    stats_cfg: dict[str, Any],
    workers: int = 8,
    n_years: int = 120,
    n_horizons: int = 26,
    n_stores: int = 10,
    n_cats: int = 10,
    base_seed: int = 89000,
) -> dict[str, Any]:
    """Empirically quantify per-14d-horizon FWER vs annual cumulative repeated-horizon FWER."""
    t_s = time.perf_counter()
    ss = np.random.SeedSequence(base_seed)
    seeds = [int(x.generate_state(1, dtype=np.uint32)[0]) for x in ss.spawn(n_years)]
    tasks = [(n_stores, n_cats, n_horizons, i, stats_cfg, seeds[i]) for i in range(n_years)]
    if workers > 1 and n_years > 1:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            res = list(pool.map(_repeated_year_worker, tasks, chunksize=max(1, n_years // (workers * 2))))
    else:
        res = [_repeated_year_worker(t) for t in tasks]

    tot_horizons = sum(r["n_horizons"] for r in res)
    tot_fa_hor = sum(r["year_fa_horizons"] for r in res)
    any_year_cnt = sum(r["any_year_fa"] for r in res)
    per_hor_fwer = tot_fa_hor / max(tot_horizons, 1)
    ann_fwer = any_year_cnt / max(n_years, 1)
    per_hor_ci = v2.wilson_ci(tot_fa_hor, tot_horizons)
    ann_ci = v2.wilson_ci(any_year_cnt, n_years)
    return {
        "n_years_simulated": n_years,
        "horizons_per_year": n_horizons,
        "m_hypotheses": n_stores * n_cats,
        "total_horizon_evaluations": tot_horizons,
        "total_mc_draws": int(sum(r["sims"] for r in res)),
        "per_horizon_fwer": per_hor_fwer,
        "per_horizon_fwer_ci95": [per_hor_ci[0], per_hor_ci[1]],
        "annual_cumulative_fwer": ann_fwer,
        "annual_cumulative_fwer_ci95": [ann_ci[0], ann_ci[1]],
        "theoretical_indep_annual_fwer": 1.0 - (1.0 - per_hor_fwer) ** n_horizons,
        "mean_false_alert_horizons_per_year": float(tot_fa_hor / max(n_years, 1)),
        "mean_false_discoveries_per_year": float(sum(r["year_total_v"] for r in res) / max(n_years, 1)),
        "runtime_seconds": float(time.perf_counter() - t_s),
    }


def audit_scenario_matrix(quick: bool = False) -> list[AuditScenarioSpec]:
    """Full Quality Gate 2 scenario matrix covering reproduction, dose-response, M=100..1200, and mixed."""
    gn_1000 = 100 if quick else 1000
    gn_500 = 60 if quick else 500
    gn_2000 = 200 if quick else 2000
    mx_200 = 40 if quick else 200
    mx_300 = 50 if quick else 300

    return [
        # --- 1. EXACT REPRODUCTION + HIGH-PRECISION EXPANSION OF PHI = 2.0 ---
        AuditScenarioSpec(
            "AUD-REPRO-PHI2-500",
            "global_null",
            "Exact reproduction of Validation v2 GN-M300-DAILY-OVERDISP-MISSPEC (B=500, base_seed=31000)",
            10,
            30,
            100 if quick else 500,
            daily_overdisp_mode="nb2",
            daily_overdisp_phi=2.0,
            base_seed=31000,
        ),
        AuditScenarioSpec(
            "AUD-GN-M300-NB2-PHI2-2K",
            "global_null",
            "Independent B=2,000 high-precision check at NB2 phi=2.0 near nominal 0.05 boundary",
            10,
            30,
            gn_2000,
            daily_overdisp_mode="nb2",
            daily_overdisp_phi=2.0,
            base_seed=61001,
        ),
        # --- 2. WELL-SPECIFIED GP & OVERDISPERSION DOSE-RESPONSE AT M=300 ---
        AuditScenarioSpec(
            "AUD-GN-M300-GP",
            "global_null",
            "Well-specified Gamma-Poisson null reference (M=300, weekday + 17x sizes)",
            10,
            30,
            gn_1000,
            base_seed=61100,
        ),
        AuditScenarioSpec(
            "AUD-GN-M300-NB2-PHI5",
            "global_null",
            "Mild intra-day NB2 overdispersion (phi=5.0, Var=mu+mu^2/5)",
            10,
            30,
            gn_1000,
            daily_overdisp_mode="nb2",
            daily_overdisp_phi=5.0,
            base_seed=61200,
        ),
        AuditScenarioSpec(
            "AUD-GN-M300-NB2-PHI1.5",
            "global_null",
            "Moderate-heavy intra-day NB2 overdispersion (phi=1.5, Var=mu+mu^2/1.5)",
            10,
            30,
            gn_1000,
            daily_overdisp_mode="nb2",
            daily_overdisp_phi=1.5,
            base_seed=61300,
        ),
        AuditScenarioSpec(
            "AUD-GN-M300-NB2-PHI0.75",
            "global_null",
            "Strong intra-day NB2 overdispersion (phi=0.75, Var=mu+1.33*mu^2)",
            10,
            30,
            gn_1000,
            daily_overdisp_mode="nb2",
            daily_overdisp_phi=0.75,
            base_seed=61400,
        ),
        AuditScenarioSpec(
            "AUD-GN-M300-VMR-1.25",
            "global_null",
            "Mild linear VMR overdispersion (Var=1.25*mu uniformly across stores)",
            10,
            30,
            gn_1000,
            daily_overdisp_mode="vmr",
            daily_overdisp_phi=1.25,
            base_seed=61500,
        ),
        AuditScenarioSpec(
            "AUD-GN-M300-VMR-1.50",
            "global_null",
            "Moderate linear VMR overdispersion (Var=1.50*mu uniformly across stores)",
            10,
            30,
            gn_1000,
            daily_overdisp_mode="vmr",
            daily_overdisp_phi=1.50,
            base_seed=61600,
        ),
        AuditScenarioSpec(
            "AUD-GN-M300-VMR-2.00",
            "global_null",
            "Strong linear VMR overdispersion (Var=2.00*mu uniformly across stores)",
            10,
            30,
            gn_1000,
            daily_overdisp_mode="vmr",
            daily_overdisp_phi=2.00,
            base_seed=61700,
        ),
        # --- 3. CORRELATION, EXPOSURE, COLD-START, WEEKDAY, SPARSE/RICH AT M=300 ---
        AuditScenarioSpec(
            "AUD-GN-M300-SHARED-DAY-SHOCK",
            "global_null",
            "Contemporaneous same-day store shock (Gamma shape=4.0 shared across 30 categories per day)",
            10,
            30,
            gn_1000,
            shared_day_shock_shape=4.0,
            base_seed=61800,
        ),
        AuditScenarioSpec(
            "AUD-GN-M300-CORR-CELL",
            "global_null",
            "Cross-cell latent correlation (store Gamma=3.0, cat Gamma=4.0, GP marginals)",
            10,
            30,
            gn_1000,
            corr_store_shape=3.0,
            corr_cat_shape=4.0,
            base_seed=61900,
        ),
        AuditScenarioSpec(
            "AUD-GN-M300-FLAT-WD",
            "global_null",
            "Global null flat weekday curve control",
            10,
            30,
            gn_1000,
            weekday_variation=False,
            base_seed=62000,
        ),
        AuditScenarioSpec(
            "AUD-GN-M300-SMALLSTORE-COLD",
            "global_null",
            "60% small express stores (300-800 sqft, 17x max ratio) + 20% cold-start (2 hist days)",
            20,
            15,
            gn_1000,
            cold_start_fraction=0.20,
            cold_start_hist_days=2,
            store_size_profile="small_heavy",
            base_seed=62100,
        ),
        AuditScenarioSpec(
            "AUD-GN-M300-SPARSE",
            "global_null",
            "Sparse historical baseline Gamma(0.5, 40) (~0.0125/day/exp)",
            10,
            30,
            gn_1000,
            gamma_shape=0.5,
            gamma_rate=40.0,
            base_seed=62200,
        ),
        AuditScenarioSpec(
            "AUD-GN-M300-RICH-HIST60",
            "global_null",
            "Rich 60-day baseline history GP null",
            10,
            30,
            gn_1000,
            hist_days=60,
            base_seed=62300,
        ),
        # --- 4. FAMILY SIZE SCALING (M = 100, 750, 1200) UNDER GP NULL & NB2 PHI=2.0 ---
        AuditScenarioSpec("AUD-GN-M100-GP", "global_null", "GP null M=100", 10, 10, gn_1000, base_seed=62400),
        AuditScenarioSpec(
            "AUD-GN-M100-NB2-PHI2",
            "global_null",
            "NB2 phi=2.0 null M=100",
            10,
            10,
            gn_1000,
            daily_overdisp_mode="nb2",
            daily_overdisp_phi=2.0,
            base_seed=62450,
        ),
        AuditScenarioSpec(
            "AUD-GN-M100-HIGH-GP",
            "global_null",
            "High-rate GP null M=100 Gamma(6,6) (~1.0/day)",
            10,
            10,
            gn_1000,
            gamma_shape=6.0,
            gamma_rate=6.0,
            base_seed=62470,
        ),
        AuditScenarioSpec(
            "AUD-GN-M100-HIGH-NB2-PHI2",
            "global_null",
            "High-rate NB2 phi=2.0 null M=100 Gamma(6,6)",
            10,
            10,
            gn_1000,
            gamma_shape=6.0,
            gamma_rate=6.0,
            daily_overdisp_mode="nb2",
            daily_overdisp_phi=2.0,
            base_seed=62480,
        ),
        AuditScenarioSpec("AUD-GN-M750-GP", "global_null", "GP null M=750", 25, 30, gn_1000, base_seed=62500),
        AuditScenarioSpec(
            "AUD-GN-M750-NB2-PHI2",
            "global_null",
            "NB2 phi=2.0 null M=750",
            25,
            30,
            gn_500,
            daily_overdisp_mode="nb2",
            daily_overdisp_phi=2.0,
            base_seed=62550,
        ),
        AuditScenarioSpec(
            "AUD-GN-M1200-GP",
            "global_null",
            "GP null M=1,200 (B=1,000 independent check)",
            40,
            30,
            gn_1000,
            base_seed=62600,
        ),
        # --- 5. MIXED-ALTERNATIVE SUITE AT PRIMARY q_BY <= 0.05 (& 0.15 DIAGNOSTIC) ---
        AuditScenarioSpec(
            "AUD-MX-M100-MOD",
            "mixed",
            "Mixed M=100 k=10 (5 burst + 5 gradual)",
            10,
            10,
            mx_200,
            n_strong_burst=5,
            n_strong_gradual=5,
            base_seed=63100,
        ),
        AuditScenarioSpec(
            "AUD-MX-M300-SMALL",
            "mixed",
            "Mixed M=300 small prop k=5 (3 burst + 2 gradual)",
            10,
            30,
            mx_200,
            n_strong_burst=3,
            n_strong_gradual=2,
            base_seed=63200,
        ),
        AuditScenarioSpec(
            "AUD-MX-M300-MOD",
            "mixed",
            "Mixed M=300 mod prop k=30 (15 burst + 15 gradual)",
            10,
            30,
            mx_200,
            n_strong_burst=15,
            n_strong_gradual=15,
            base_seed=63250,
        ),
        AuditScenarioSpec(
            "AUD-MX-M300-DENSE",
            "mixed",
            "Mixed M=300 dense prop k=60 (30 burst + 30 gradual)",
            10,
            30,
            mx_200,
            n_strong_burst=30,
            n_strong_gradual=30,
            base_seed=63300,
        ),
        AuditScenarioSpec(
            "AUD-MX-M750-MOD",
            "mixed",
            "Mixed M=750 mod prop k=75 (38 burst + 37 gradual)",
            25,
            30,
            mx_200,
            n_strong_burst=38,
            n_strong_gradual=37,
            max_delay_samples_per_trial=12,
            base_seed=63350,
        ),
        AuditScenarioSpec(
            "AUD-MX-M1200-MOD",
            "mixed",
            "Mixed M=1,200 mod prop k=100 (50 burst + 50 gradual)",
            40,
            30,
            30 if quick else 100,
            n_strong_burst=50,
            n_strong_gradual=50,
            max_delay_samples_per_trial=10,
            base_seed=63400,
        ),
        AuditScenarioSpec(
            "AUD-MX-M300-STRONG-BURST",
            "mixed",
            "Mixed M=300 strong bursts only k=10",
            10,
            30,
            mx_200,
            n_strong_burst=10,
            base_seed=63450,
        ),
        AuditScenarioSpec(
            "AUD-MX-M300-STRONG-GRADUAL",
            "mixed",
            "Mixed M=300 gradual CUSUM drifts only k=10",
            10,
            30,
            mx_200,
            n_strong_gradual=10,
            base_seed=63500,
        ),
        AuditScenarioSpec(
            "AUD-MX-M300-WEAK",
            "mixed",
            "Mixed M=300 weak boundary shifts only k=10",
            10,
            30,
            mx_200,
            n_weak_boundary=10,
            base_seed=63550,
        ),
        AuditScenarioSpec(
            "AUD-MX-M300-CORR-CLUSTERS",
            "mixed",
            "Mixed M=300 same-day store shocks + 3-cat incident clusters k=15",
            10,
            30,
            mx_200,
            corr_store_shape=3.0,
            corr_cat_shape=4.0,
            shared_day_shock_shape=4.0,
            n_strong_burst=8,
            n_strong_gradual=7,
            correlated_cluster_shocks=3,
            base_seed=63600,
        ),
        AuditScenarioSpec(
            "AUD-MX-M300-ALL-NB2-PHI2",
            "mixed",
            "Mixed M=300 ALL cells NB2 phi=2.0 + 10 incidents",
            10,
            30,
            mx_300,
            daily_overdisp_mode="nb2",
            daily_overdisp_phi=2.0,
            n_strong_burst=5,
            n_strong_gradual=5,
            base_seed=63650,
        ),
        AuditScenarioSpec(
            "AUD-MX-M300-ALL-VMR-1.5",
            "mixed",
            "Mixed M=300 ALL cells VMR=1.50 + 10 incidents",
            10,
            30,
            mx_300,
            daily_overdisp_mode="vmr",
            daily_overdisp_phi=1.5,
            n_strong_burst=5,
            n_strong_gradual=5,
            base_seed=63675,
        ),
        AuditScenarioSpec(
            "AUD-MX-M300-OVERDISP-NULL-NB2-1.5",
            "mixed",
            "Mixed M=300: 50% categories noisy NB2 phi=1.5 nulls alongside GP incidents k=10",
            10,
            30,
            mx_300,
            daily_overdisp_mode="nb2",
            daily_overdisp_phi=1.5,
            overdisp_null_only_cat_fraction=0.5,
            n_strong_burst=5,
            n_strong_gradual=5,
            base_seed=63700,
        ),
        AuditScenarioSpec(
            "AUD-MX-M300-OVERDISP-NULL-VMR-2.0",
            "mixed",
            "Mixed M=300: 50% categories VMR=2.0 nulls alongside GP incidents k=10",
            10,
            30,
            mx_300,
            daily_overdisp_mode="vmr",
            daily_overdisp_phi=2.0,
            overdisp_null_only_cat_fraction=0.5,
            n_strong_burst=5,
            n_strong_gradual=5,
            base_seed=63750,
        ),
        AuditScenarioSpec(
            "AUD-MX-M300-SPARSE",
            "mixed",
            "Mixed M=300 sparse baseline Gamma(0.5, 40) + k=10 incidents",
            10,
            30,
            mx_200,
            gamma_shape=0.5,
            gamma_rate=40.0,
            n_strong_burst=5,
            n_strong_gradual=5,
            base_seed=63800,
        ),
        AuditScenarioSpec(
            "AUD-MX-M300-RICH-HIST60",
            "mixed",
            "Mixed M=300 rich 60-day history + k=10 incidents",
            10,
            30,
            mx_200,
            hist_days=60,
            n_strong_burst=5,
            n_strong_gradual=5,
            base_seed=63850,
        ),
        AuditScenarioSpec(
            "AUD-MX-M300-SMALLSTORE-COLD",
            "mixed",
            "Mixed M=300 small-heavy exposure + 20% cold-start + cold/small incidents k=10",
            20,
            15,
            mx_200,
            cold_start_fraction=0.20,
            cold_start_hist_days=2,
            store_size_profile="small_heavy",
            n_strong_burst=5,
            n_strong_gradual=5,
            plant_in_cold_start=True,
            base_seed=63900,
        ),
    ]


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Execute Quality Gate 2 Statistical Calibration & Overdispersion Audit."
    )
    parser.add_argument("--config-dir", default="configs")
    parser.add_argument("--out-dir", default="outputs/benchmarks/stat_qg2")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--only", nargs="*", default=None)
    parser.add_argument("--skip-marginal", action="store_true")
    parser.add_argument("--skip-repeated", action="store_true")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()

    cfg = load_configs(args.config_dir)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    env_meta = v2.collect_environment_metadata()

    t_all = time.perf_counter()

    # 1. Marginal & Oracle Null Calibration Diagnostics
    marginal_path = out_dir / "marginal_diagnostics.json"
    if args.skip_marginal:
        marginal_results = json.loads(marginal_path.read_text(encoding="utf-8")) if marginal_path.exists() else []
    elif args.resume and marginal_path.exists():
        marginal_results = json.loads(marginal_path.read_text(encoding="utf-8"))
        print(f"[qg2] Loaded {len(marginal_results)} marginal diagnostics from checkpoint", flush=True)
    else:
        print("[qg2] Running marginal detector & oracle diagnostics...", flush=True)
        marginal_results = run_oracle_and_marginal_diagnostics(cfg.stats, workers=args.workers, quick=args.quick)
        marginal_path.write_text(json.dumps(marginal_results, indent=2), encoding="utf-8")

    # 2. Full Scenario Matrix
    specs = audit_scenario_matrix(quick=args.quick)
    if args.only:
        prefixes = tuple(args.only)
        specs = [s for s in specs if s.scenario_id.startswith(prefixes)]

    scenario_results: list[dict[str, Any]] = []
    for spec in specs:
        ckpt = out_dir / f"{spec.scenario_id}.json"
        if args.resume and ckpt.exists():
            res = json.loads(ckpt.read_text(encoding="utf-8"))
            print(f"[qg2] Loaded checkpoint {spec.scenario_id} ({res['actual_repetitions']} reps)", flush=True)
        else:
            print(
                f"[qg2] Running {spec.scenario_id}: M={spec.n_stores * spec.n_categories}, B={spec.n_datasets}...",
                flush=True,
            )
            res = run_audit_scenario(spec, cfg.stats, workers=args.workers)
            ckpt.write_text(json.dumps(res, indent=2), encoding="utf-8")
            t05 = res["thresholds"]["0.05"]
            rec_str = f", Recall={t05['recall']:.4f}" if res["m1_alternatives"] > 0 else ""
            print(
                f"  -> {spec.scenario_id}: {res['runtime_seconds']:.1f}s | sims={res['total_mc_draws']:,} | "
                f"FDR@0.05={t05['empirical_fdr']:.4f} | FWER@0.05={t05['empirical_fwer']:.4f} | "
                f"PH_FAR={t05['per_hypothesis_false_alert_rate']:.6f}{rec_str}",
                flush=True,
            )
        scenario_results.append(res)

    # 3. Repeated Multi-Horizon Cumulative Annual FWER Check
    rep_path = out_dir / "repeated_horizon_fwer.json"
    if args.skip_repeated:
        repeated_res = json.loads(rep_path.read_text(encoding="utf-8")) if rep_path.exists() else {}
    elif args.resume and rep_path.exists():
        repeated_res = json.loads(rep_path.read_text(encoding="utf-8"))
        print("[qg2] Loaded repeated-horizon checkpoint", flush=True)
    else:
        print("[qg2] Running 26-horizon annual repeated-testing FWER simulation...", flush=True)
        repeated_res = run_repeated_horizon_simulation(
            cfg.stats,
            workers=args.workers,
            n_years=24 if args.quick else 120,
            n_horizons=26,
            n_stores=10,
            n_cats=10,
        )
        rep_path.write_text(json.dumps(repeated_res, indent=2), encoding="utf-8")

    bundle = {
        "provenance_tag": "SYNTHETIC_DEV_ONLY",
        "environment": env_meta,
        "production_stats_config": cfg.stats,
        "exposure_config": cfg.exposure,
        "total_runtime_seconds": float(time.perf_counter() - t_all),
        "marginal_diagnostics": marginal_results,
        "scenarios": scenario_results,
        "repeated_horizon_simulation": repeated_res,
    }
    summary_path = out_dir / "statistical_calibration_audit_summary.json"
    summary_path.write_text(json.dumps(bundle, indent=2), encoding="utf-8")
    print(f"[qg2] Audit complete in {bundle['total_runtime_seconds']:.1f}s -> {summary_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
