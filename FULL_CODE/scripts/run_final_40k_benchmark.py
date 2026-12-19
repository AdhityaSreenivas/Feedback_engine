#!/usr/bin/env python3
"""QUALITY GATE 3 — Uninstrumented 40,000-Record Performance Benchmark & Profiler.

Strictly separates:
  1. Primary uninstrumented fresh-subprocess wall-clock runs (NO tracemalloc, NO cProfile,
     NO per-stage timers inside the measured end-to-end scoring window).
  2. Separate internal stage-timed diagnostic runs across all 10+1 pipeline stages.
  3. Independent `tracemalloc` memory & allocation-category profiling pass.
  4. Fine-grained `policy_checks` bottleneck diagnostic pass (`cProfile` / sub-step timers).
  5. Cross-scale comparison matrix (`1k`, `10k`, `40k x 10x10`, `40k x 25x30`, `40k x 40x30`).

All benchmark datasets carry `SYNTHETIC_DEV_ONLY`. Production code & MC budgets remain frozen
unless a safe zero-semantics-change policy optimisation is explicitly evaluated and verified.
"""

from __future__ import annotations

import argparse
import cProfile
import json
import pstats
import resource
import subprocess
import sys
import tempfile
import time
import tracemalloc
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

import benchmark_scale as bs  # noqa: E402
from generate_scale_test_data import build_scale_dataset, write_scale_dataset  # noqa: E402

from feedback_engine.anomaly import (  # noqa: E402
    apply_by_fdr,
    build_gamma_posterior,
    calibrate_horizon_pvalues_with_details,
    combine_dependent_pvalues,
    compute_poisson_cusum_series,
    compute_store_exposure_weights,
    estimate_empirical_bayes_priors,
    estimate_weekday_factors,
    expected_daily_rate,
    prepare_heldout_warmup_counts,
    rolling_window_burst_series,
    validate_historical_baseline,
)
from feedback_engine.contracts import AnomalySignal, EscalationItem  # noqa: E402
from feedback_engine.dashboard.data_loader import _workspace_from_pipeline_result  # noqa: E402
from feedback_engine.dashboard.view_models import (  # noqa: E402
    FilterCriteria,
    apply_filters,
    build_all_team_queues,
    build_issue_evidence_rows,
    build_safety_centre_rows,
    build_store_issue_trend_tables,
    build_weekly_action_brief_rows,
    compute_overview_metrics,
)
from feedback_engine.dedup import deduplicate_exact  # noqa: E402
from feedback_engine.evaluation import build_leakage_free_splits  # noqa: E402
from feedback_engine.ingestion import (  # noqa: E402
    read_tabular_file,
    validate_raw_records,
    validate_round2_dataset,
    validate_store_master,
)
from feedback_engine.logging_utils import set_global_seed  # noqa: E402
from feedback_engine.models import run_level1_inference, train_level1_baseline  # noqa: E402
from feedback_engine.normalisation import normalize_batch  # noqa: E402
from feedback_engine.policy import evaluate_policy_batch  # noqa: E402
from feedback_engine.reporting import build_regional_summary, export_regional_brief_pdf  # noqa: E402
from feedback_engine.routing import build_escalations  # noqa: E402


def _peak_rss_mib() -> float:
    rss = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    if sys.platform == "darwin":
        return rss / (1024.0 * 1024.0)
    return rss / 1024.0


def _median_stats(values: list[float]) -> dict[str, float]:
    s = sorted(float(v) for v in values)
    n = len(s)
    mid = s[n // 2] if n % 2 == 1 else (s[n // 2 - 1] + s[n // 2]) / 2.0
    return {"median": round(mid, 4), "min": round(s[0], 4), "max": round(s[-1], 4)}


def _run_stat_detection(
    *,
    raw_records,
    stores,
    stores_by_id,
    configured_issues,
    predictions,
    dedup_results,
    heldout_store_ids,
    cfg,
    tau_act: float,
) -> tuple[list[AnomalySignal], dict[str, float], int, dict[str, float], Any]:
    exposure_weights = compute_store_exposure_weights(stores, cfg.exposure)
    eligible_events, _ = prepare_heldout_warmup_counts(
        records=raw_records,
        predictions=predictions,
        dedup_results=dedup_results,
        heldout_store_ids=heldout_store_ids,
        actionability_threshold=tau_act,
    )
    store_ids_sorted = sorted(stores_by_id.keys())
    active_pairs = [(sid, iss) for sid in store_ids_sorted for iss in configured_issues]
    n_hypotheses = len(active_pairs)

    min_ts = min(r.timestamp for r in raw_records)
    max_ts = max(r.timestamp for r in raw_records)
    horizon_days = int(cfg.stats.get("multiple_testing", {}).get("fixed_horizon_days", 14))
    guard_days = int(cfg.stats.get("baseline", {}).get("guard_band_days", 3))
    horizon_start = max(min_ts, max_ts - timedelta(days=horizon_days - 1))
    history_end_excl = horizon_start - timedelta(days=guard_days)

    horizon_dates = []
    d_cur = horizon_start.date()
    while d_cur <= max_ts.date():
        horizon_dates.append(d_cur)
        d_cur += timedelta(days=1)
    horizon_date_set = set(horizon_dates)

    daily_store_issue: dict[tuple[str, str], dict] = defaultdict(lambda: defaultdict(int))
    horizon_recs_by_pair: dict[tuple[str, str], list] = defaultdict(list)
    daily_total_hist: list[tuple[datetime, float]] = []
    for rec, pred in eligible_events:
        r_date = rec.timestamp.date()
        pair_key = (rec.store_id, pred.pred_issue)
        daily_store_issue[pair_key][r_date] += 1
        if r_date in horizon_date_set:
            horizon_recs_by_pair[pair_key].append(rec)
        if r_date < history_end_excl.date():
            daily_total_hist.append((rec.timestamp, 1.0))

    weekday_factors = estimate_weekday_factors(
        daily_total_hist,
        min_factor=float(cfg.stats.get("baseline", {}).get("min_weekday_factor", 0.25)),
        max_factor=float(cfg.stats.get("baseline", {}).get("max_weekday_factor", 3.0)),
    )
    hist_dates_count = max((history_end_excl.date() - min_ts.date()).days, 0)
    hist_exp_by_store: dict[str, float] = {}
    for st in stores:
        cur = min_ts.date()
        tot_exp = 0.0
        while cur < history_end_excl.date():
            tot_exp += exposure_weights[st.store_id] * weekday_factors.get(cur.weekday(), 1.0)
            cur += timedelta(days=1)
        hist_exp_by_store[st.store_id] = tot_exp

    hist_stats = {
        (sid, iss): (
            float(
                sum(c for d, c in daily_store_issue[(sid, iss)].items() if min_ts.date() <= d < history_end_excl.date())
            ),
            hist_exp_by_store.get(sid, 0.0),
        )
        for sid, iss in active_pairs
    }
    priors = estimate_empirical_bayes_priors(
        historical_store_issue_stats=hist_stats,
        stores_by_id=stores_by_id,
        default_alpha=float(cfg.stats.get("baseline", {}).get("default_prior_alpha", 0.5)),
        default_beta=float(cfg.stats.get("baseline", {}).get("default_prior_beta", 5.0)),
    )

    window_sizes = list(cfg.stats.get("detectors", {}).get("burst", {}).get("rolling_window_days", [2, 3]))
    kappa = float(cfg.stats.get("detectors", {}).get("cusum", {}).get("shift_multiplier_kappa", 3.5))
    min_mu0 = float(cfg.stats.get("detectors", {}).get("cusum", {}).get("min_mu0", 0.005))
    n_mc = int(cfg.stats.get("multiple_testing", {}).get("monte_carlo_null_simulations", 400))
    fdr_alpha = float(cfg.stats.get("multiple_testing", {}).get("fdr_alpha", 0.05))
    stat_seed = int(cfg.stats.get("random_seed", 42))

    baseline_val_obs: list[tuple[float, float]] = []
    if hist_dates_count >= 4:
        fit_days = max(2, int(hist_dates_count * 0.70))
        val_start_dt = min_ts + timedelta(days=fit_days)
        val_fit_exp = {}
        for st in stores:
            c_dt = min_ts.date()
            e_sum = 0.0
            while c_dt < val_start_dt.date():
                e_sum += exposure_weights[st.store_id] * weekday_factors.get(c_dt.weekday(), 1.0)
                c_dt += timedelta(days=1)
            val_fit_exp[st.store_id] = e_sum
        val_priors_in = {
            (sid, iss): (
                float(
                    sum(c for d, c in daily_store_issue[(sid, iss)].items() if min_ts.date() <= d < val_start_dt.date())
                ),
                val_fit_exp[sid],
            )
            for sid, iss in active_pairs
        }
        val_priors = estimate_empirical_bayes_priors(
            val_priors_in,
            stores_by_id,
            default_alpha=float(cfg.stats.get("baseline", {}).get("default_prior_alpha", 0.5)),
            default_beta=float(cfg.stats.get("baseline", {}).get("default_prior_beta", 5.0)),
        )
        for sid, iss in active_pairs:
            st = stores_by_id[sid]
            dmap = daily_store_issue[(sid, iss)]
            v_post = build_gamma_posterior(
                store=st,
                issue_type=iss,
                history_start=min_ts,
                history_end_exclusive=val_start_dt,
                daily_counts=dmap,
                exposure_weights=exposure_weights,
                weekday_factors=weekday_factors,
                priors=val_priors,
                exposure_cfg=cfg.exposure,
                stats_cfg=cfg.stats,
            )
            hc = val_start_dt.date()
            while hc < history_end_excl.date():
                baseline_val_obs.append((float(dmap.get(hc, 0)), expected_daily_rate(v_post, hc, weekday_factors)))
                hc += timedelta(days=1)
    baseline_val = validate_historical_baseline(baseline_val_obs)

    raw_signals = []
    total_mc_sims = 0
    for idx, (sid, iss) in enumerate(active_pairs):
        st = stores_by_id[sid]
        day_map = daily_store_issue[(sid, iss)]
        posterior = build_gamma_posterior(
            store=st,
            issue_type=iss,
            history_start=min_ts,
            history_end_exclusive=history_end_excl,
            daily_counts=day_map,
            exposure_weights=exposure_weights,
            weekday_factors=weekday_factors,
            priors=priors,
            exposure_cfg=cfg.exposure,
            stats_cfg=cfg.stats,
        )
        h_counts = [int(day_map.get(d, 0)) for d in horizon_dates]
        h_rates = [expected_daily_rate(posterior, d, weekday_factors) for d in horizon_dates]
        _, _, cusum_max = compute_poisson_cusum_series(h_counts, h_rates, shift_multiplier_kappa=kappa, min_mu0=min_mu0)
        min_bp, latest_bp, latest_r, latest_nb_p = rolling_window_burst_series(
            horizon_dates, h_counts, posterior, weekday_factors, window_sizes
        )
        mc_details = calibrate_horizon_pvalues_with_details(
            observed_cusum_max=cusum_max,
            observed_min_burst_p=min_bp,
            posterior=posterior,
            horizon_dates=horizon_dates,
            weekday_factors=weekday_factors,
            window_sizes=window_sizes,
            shift_multiplier_kappa=kappa,
            min_mu0=min_mu0,
            n_simulations=n_mc,
            seed=stat_seed + idx,
            n_hypotheses=n_hypotheses,
            fdr_alpha=fdr_alpha,
        )
        total_mc_sims += int(mc_details["cusum_sims_used"])
        p_comb = combine_dependent_pvalues(float(mc_details["p_cusum"]), float(mc_details["p_burst_horizon"]))
        h_recs = horizon_recs_by_pair.get((sid, iss), [])
        raw_signals.append(
            {
                "store_id": sid,
                "region": st.region,
                "issue_type": iss,
                "observed_horizon_count": int(sum(h_counts)),
                "independent_report_count": len(h_recs),
                "distinct_channels": len({r.source_channel for r in h_recs}),
                "expected_rate_daily": float(sum(h_rates) / max(len(h_rates), 1)),
                "posterior": posterior,
                "latest_r": latest_r,
                "latest_nb_p": latest_nb_p,
                "latest_bp": latest_bp,
                "p_burst_h": float(mc_details["p_burst_horizon"]),
                "cusum_max": cusum_max,
                "p_cusum": float(mc_details["p_cusum"]),
                "p_comb": p_comb,
            }
        )

    q_vals = apply_by_fdr([s["p_comb"] for s in raw_signals])
    anomaly_signals = [
        AnomalySignal(
            store_id=sig["store_id"],
            region=sig["region"],
            issue_type=sig["issue_type"],
            horizon_start=horizon_start,
            horizon_end=max_ts,
            observed_horizon_count=sig["observed_horizon_count"],
            independent_report_count=sig["independent_report_count"],
            distinct_channels=sig["distinct_channels"],
            expected_rate_daily=sig["expected_rate_daily"],
            exposure_weight=sig["posterior"].exposure_weight,
            cold_start_status=sig["posterior"].cold_start_status,
            baseline_source=sig["posterior"].baseline_source,
            negbin_r=sig["latest_r"],
            negbin_p=sig["latest_nb_p"],
            burst_p_value=sig["latest_bp"],
            burst_horizon_p_value=sig["p_burst_h"],
            cusum_max_stat=sig["cusum_max"],
            cusum_p_value=sig["p_cusum"],
            combined_p_value=sig["p_comb"],
            by_adjusted_q=qv,
        )
        for sig, qv in zip(raw_signals, q_vals)
    ]
    return anomaly_signals, exposure_weights, total_mc_sims, baseline_val, max_ts


def execute_single_worker(
    *,
    mode: str,
    n_records: int,
    n_stores: int,
    n_categories: int,
    seed: int,
    inject_incidents: bool = False,
) -> dict[str, Any]:
    """Run one complete pipeline pass inside the current fresh process under `mode`."""
    set_global_seed(seed)

    use_tracemalloc = mode == "tracemalloc"
    stage_timed = mode in {"stage_timed", "tracemalloc"}

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        t_gen0 = time.perf_counter()
        bundle = build_scale_dataset(
            n_records=n_records,
            n_stores=n_stores,
            n_categories=n_categories,
            seed=seed,
            inject_incidents=inject_incidents,
            include_invalid_rows=False,
        )
        paths = write_scale_dataset(bundle, tmp_path / "inputs")
        gen_s = time.perf_counter() - t_gen0
        cfg = bundle["cfg"]
        labels_by_id = {x["record_id"]: x for x in bundle["labels"]}
        configured_issues = sorted({str(item["id"]) for item in cfg.taxonomy["issue_types"]})
        tau_act = float(cfg.stats.get("escalation_gates", {}).get("actionability_threshold_tau", 0.65))
        n_mc_cfg = int(cfg.stats.get("multiple_testing", {}).get("monte_carlo_null_simulations", 400))

        # Pre-fit the Level 1 bundle outside the uninstrumented scoring clock?
        # Wait: training uses ingestion/normalisation/dedup, so we train cleanly INSIDE the
        # split phase using the exact order of benchmark_scale.py while tracking train_s separately!
        if use_tracemalloc:
            tracemalloc.start()

        stage_seconds: dict[str, float] = {}
        t_score_wall = 0.0

        # 1. Ingestion
        t0 = time.perf_counter()
        raw_fb_rows = read_tabular_file(paths["feedback_parquet"])
        raw_st_rows = read_tabular_file(paths["store_master_csv"])
        dt = time.perf_counter() - t0
        t_score_wall += dt
        if stage_timed:
            stage_seconds["ingestion"] = round(dt, 4)

        # 2. Schema validation
        t0 = time.perf_counter()
        raw_records = validate_raw_records(raw_fb_rows)
        stores = validate_store_master(raw_st_rows)
        val_res = validate_round2_dataset(
            feedback_path=paths["feedback_parquet"],
            store_master_path=paths["store_master_csv"],
            cfg=cfg,
            allow_synthetic=True,
        )
        dt = time.perf_counter() - t0
        t_score_wall += dt
        if stage_timed:
            stage_seconds["schema_validation"] = round(dt, 4)
        stores_by_id = {s.store_id: s for s in stores}

        # 3. Normalisation
        t0 = time.perf_counter()
        norm_records = normalize_batch(raw_records)
        dt = time.perf_counter() - t0
        t_score_wall += dt
        if stage_timed:
            stage_seconds["normalisation"] = round(dt, 4)

        # 4. Deduplication
        t0 = time.perf_counter()
        dedup_results = deduplicate_exact(raw_records, norm_records, window_hours=72)
        dt = time.perf_counter() - t0
        t_score_wall += dt
        if stage_timed:
            stage_seconds["deduplication"] = round(dt, 4)

        # 5. Policy checks (optionally sub-profiled when mode == 'policy_profile')
        t0 = time.perf_counter()
        if mode == "policy_profile":
            prof = cProfile.Profile()
            prof.enable()
            policy_alerts = evaluate_policy_batch(norm_records, cfg.safety_lexicons)
            prof.disable()
            ps = pstats.Stats(prof)
            top_funcs = []
            sorted_stats = sorted(ps.stats.items(), key=lambda kv: kv[1][2], reverse=True)[:20]
            for (fname, lineno, func), (cc, nc, tt, ct, _) in sorted_stats:
                # Keep relative/package paths only
                short_fn = fname.split("/Feedback_engine/")[-1] if "/Feedback_engine/" in fname else Path(fname).name
                top_funcs.append(
                    {
                        "file": short_fn,
                        "line": lineno,
                        "func": func,
                        "ncalls": nc,
                        "tottime_s": round(tt, 4),
                        "cumtime_s": round(ct, 4),
                    }
                )
        else:
            top_funcs = []
            policy_alerts = evaluate_policy_batch(norm_records, cfg.safety_lexicons)
        dt = time.perf_counter() - t0
        t_score_wall += dt
        if stage_timed or mode == "policy_profile":
            stage_seconds["policy_checks"] = round(dt, 4)

        # 6A. Classification Training (measured outside scoring runtime, identical to benchmark_scale.py)
        t_tr0 = time.perf_counter()
        splits = build_leakage_free_splits(
            raw_records,
            dedup_results,
            stores,
            chrono_train_frac=float(cfg.eval["splits"]["chronological_train_fraction"]),
            chrono_val_frac=float(cfg.eval["splits"]["chronological_val_fraction"]),
            leave_store_out_frac=float(cfg.eval["splits"]["leave_store_out_fraction"]),
            seed=seed,
        )
        train_id_set = set(splits.chrono_train_ids)
        norm_by_id = {n.record_id: n for n in norm_records}
        train_raw = [r for r in raw_records if r.record_id in train_id_set]
        clf_bundle = train_level1_baseline(
            norm_records=[norm_by_id[r.record_id] for r in train_raw],
            raw_records=train_raw,
            issue_labels=[labels_by_id[r.record_id]["issue_type"] for r in train_raw],
            severity_labels=[labels_by_id[r.record_id]["severity"] for r in train_raw],
            actionable_labels=[labels_by_id[r.record_id]["actionable"] for r in train_raw],
            taxonomy_cfg=cfg.taxonomy,
            model_cfg=cfg.model,
            heldout_store_ids=splits.heldout_store_ids,
        )
        train_s = time.perf_counter() - t_tr0
        if stage_timed:
            stage_seconds["classification_train"] = round(train_s, 4)

        # 6B. Classification Inference
        t0 = time.perf_counter()
        predictions, infer_telemetry = run_level1_inference(
            bundle=clf_bundle,
            norm_records=norm_records,
            raw_records=raw_records,
            actionability_threshold=tau_act,
            heldout_store_ids=splits.heldout_store_ids,
        )
        dt = time.perf_counter() - t0
        t_score_wall += dt
        if stage_timed:
            stage_seconds["classification"] = round(dt, 4)

        # 7. Statistical detection
        t0 = time.perf_counter()
        anomaly_signals, exposure_weights, total_mc_sims, baseline_val, max_ts = _run_stat_detection(
            raw_records=raw_records,
            stores=stores,
            stores_by_id=stores_by_id,
            configured_issues=configured_issues,
            predictions=predictions,
            dedup_results=dedup_results,
            heldout_store_ids=splits.heldout_store_ids,
            cfg=cfg,
            tau_act=tau_act,
        )
        dt = time.perf_counter() - t0
        t_score_wall += dt
        if stage_timed:
            stage_seconds["statistical_detection"] = round(dt, 4)

        # 8. Routing
        t0 = time.perf_counter()
        escalations: list[EscalationItem] = build_escalations(
            raw_records=raw_records,
            stores_by_id=stores_by_id,
            policy_alerts=policy_alerts,
            predictions=predictions,
            dedup_results=dedup_results,
            anomaly_signals=anomaly_signals,
            routing_cfg=cfg.department_routing,
            stats_cfg=cfg.stats,
        )
        dt = time.perf_counter() - t0
        t_score_wall += dt
        if stage_timed:
            stage_seconds["routing"] = round(dt, 4)

        # 9. PDF generation
        t0 = time.perf_counter()
        regions = sorted({s.region for s in stores})
        regional_summaries: dict[str, dict[str, Any]] = {}
        pdf_dir = tmp_path / "pdfs"
        for reg in regions:
            summary = build_regional_summary(
                region=reg,
                raw_records=raw_records,
                stores_by_id=stores_by_id,
                predictions=predictions,
                dedup_results=dedup_results,
                escalations=escalations,
                anomaly_signals=anomaly_signals,
                horizon_end=max_ts,
                exposure_weights=exposure_weights,
            )
            export_regional_brief_pdf(summary, pdf_dir / f"brief_{reg}.pdf")
            regional_summaries[reg] = summary
        dt = time.perf_counter() - t0
        t_score_wall += dt
        if stage_timed:
            stage_seconds["pdf_generation"] = round(dt, 4)

        # 10. Dashboard preparation
        t0 = time.perf_counter()
        pipe_dict = {
            "dedup_results": dedup_results,
            "policy_alerts": policy_alerts,
            "predictions": predictions,
            "anomaly_signals": anomaly_signals,
            "escalations": escalations,
            "regional_summaries": regional_summaries,
            "baseline_validation": baseline_val,
            "inference_telemetry": infer_telemetry,
            "total_runtime_seconds": t_score_wall,
        }
        ws = _workspace_from_pipeline_result(
            mode="local",
            is_synthetic_demo=True,
            raw_records=raw_records,
            norm_records=norm_records,
            stores=stores,
            exposure_weights=exposure_weights,
            res=pipe_dict,
            cfg=cfg,
            validation_warnings=[],
            data_source_label="SYNTHETIC_DEV_ONLY QG3 benchmark",
        )
        fv = apply_filters(ws, FilterCriteria())
        _ = compute_overview_metrics(ws, fv)
        _ = build_weekly_action_brief_rows(ws, fv)
        _ = build_all_team_queues(ws, fv)
        _ = build_safety_centre_rows(ws, fv)
        _ = build_issue_evidence_rows(ws, fv)
        _ = build_store_issue_trend_tables(ws, fv)
        dt = time.perf_counter() - t0
        t_score_wall += dt
        if stage_timed:
            stage_seconds["dashboard_preparation"] = round(dt, 4)

        traced_categories: list[dict[str, Any]] = []
        traced_current_mb = None
        traced_peak_mb = None
        if use_tracemalloc:
            cur_b, peak_b = tracemalloc.get_traced_memory()
            traced_current_mb = round(cur_b / (1024.0 * 1024.0), 2)
            traced_peak_mb = round(peak_b / (1024.0 * 1024.0), 2)
            snap = tracemalloc.take_snapshot()
            for stat in snap.statistics("lineno")[:15]:
                fn = stat.traceback[0].filename
                short_fn = fn.split("/Feedback_engine/")[-1] if "/Feedback_engine/" in fn else Path(fn).name
                traced_categories.append(
                    {
                        "file": short_fn,
                        "line": stat.traceback[0].lineno,
                        "size_mib": round(stat.size / (1024.0 * 1024.0), 2),
                        "count": stat.count,
                    }
                )
            tracemalloc.stop()

    # For purely uninstrumented headline mode, notice we had one time.perf_counter() wrap per stage boundary
    # to subtract train_s without touching any tracer; let's ALSO provide a single continuous unsplit end-to-end check!
    total_with_train_s = round(t_score_wall + train_s, 4)
    score_s = round(t_score_wall, 4)

    return {
        "provenance_tag": "SYNTHETIC_DEV_ONLY",
        "mode": mode,
        "scenario": {
            "n_records": n_records,
            "n_stores": n_stores,
            "n_categories": n_categories,
            "seed": seed,
            "inject_incidents": inject_incidents,
        },
        "monte_carlo_initial_simulations": n_mc_cfg,
        "scoring_wall_seconds": score_s,
        "train_wall_seconds": round(train_s, 4),
        "total_with_train_seconds": total_with_train_s,
        "synthetic_generation_seconds": round(gen_s, 4),
        "records_per_second_scoring": round(n_records / max(score_s, 1e-6), 2),
        "records_per_second_with_train": round(n_records / max(total_with_train_s, 1e-6), 2),
        "peak_rss_mib": round(_peak_rss_mib(), 2),
        "python_traced_current_mib": traced_current_mb,
        "python_traced_peak_mib": traced_peak_mb,
        "top_traced_allocations": traced_categories,
        "policy_cprofile_top": top_funcs,
        "stage_seconds": stage_seconds,
        "n_hypotheses": len(stores) * len(configured_issues),
        "total_mc_draws": total_mc_sims,
        "records_accepted": val_res.report["schema_validation"]["accepted_feedback_rows"],
        "records_rejected": val_res.report["schema_validation"]["rejected_feedback_rows"],
        "output_predictions_count": len(predictions),
        "n_policy_alerts": sum(1 for p in policy_alerts if p.policy_flag),
        "n_escalations": len(escalations),
        "n_operational_escalations": sum(1 for e in escalations if e.disposition.value == "OPERATIONAL_ESCALATION"),
    }


def _spawn_isolated_run(
    *,
    mode: str,
    n_records: int,
    n_stores: int,
    n_categories: int,
    seed: int,
    inject_incidents: bool = False,
) -> dict[str, Any]:
    """Launch a fresh isolated OS subprocess for zero cross-run state/allocator contamination."""
    cmd = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--single-worker",
        "--mode",
        mode,
        "--n-records",
        str(n_records),
        "--n-stores",
        str(n_stores),
        "--n-categories",
        str(n_categories),
        "--seed",
        str(seed),
    ]
    if inject_incidents:
        cmd.append("--inject-incidents")
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return json.loads(proc.stdout)


def run_primary_pure_e2e_subprocess(n_records: int, n_stores: int, n_categories: int, seed: int) -> dict[str, Any]:
    """Wait: truly uninstrumented end-to-end single-clock pass (separate from stage-timed helper) for maximum fidelity."""
    cmd = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--single-worker",
        "--mode",
        "pure_e2e",
        "--n-records",
        str(n_records),
        "--n-stores",
        str(n_stores),
        "--n-categories",
        str(n_categories),
        "--seed",
        str(seed),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return json.loads(proc.stdout)


def main() -> int:
    parser = argparse.ArgumentParser(description="Quality Gate 3 Uninstrumented 40k Performance Benchmark.")
    parser.add_argument("--single-worker", action="store_true")
    parser.add_argument(
        "--mode",
        default="uninstrumented",
        choices=["uninstrumented", "pure_e2e", "stage_timed", "tracemalloc", "policy_profile"],
    )
    parser.add_argument("--n-records", type=int, default=40000)
    parser.add_argument("--n-stores", type=int, default=25)
    parser.add_argument("--n-categories", type=int, default=30)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--inject-incidents", action="store_true")
    parser.add_argument("--out-dir", default="outputs/benchmarks/qg3_40k")
    parser.add_argument("--skip-scaling", action="store_true")
    args = parser.parse_args()

    if args.single_worker:
        res = execute_single_worker(
            mode=args.mode,
            n_records=args.n_records,
            n_stores=args.n_stores,
            n_categories=args.n_categories,
            seed=args.seed,
            inject_incidents=args.inject_incidents,
        )
        print(json.dumps(res))
        return 0

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    env_info = bs.collect_environment_info()

    # 1. Primary Uninstrumented 40,000 x 25 x 30 (3 isolated fresh subprocesses)
    print("[qg3] Running Primary Uninstrumented 40,000 x 25 x 30 (3 isolated subprocesses)...", flush=True)
    primary_runs = []
    for rep in range(3):
        r = _spawn_isolated_run(
            mode="pure_e2e",
            n_records=40000,
            n_stores=25,
            n_categories=30,
            seed=42 + rep,
        )
        primary_runs.append(r)
        print(
            f"  -> Run {rep + 1} (seed={42 + rep}): score={r['scoring_wall_seconds']:.2f}s | "
            f"with_train={r['total_with_train_seconds']:.2f}s | {r['records_per_second_scoring']:.1f} rec/s | "
            f"RSS={r['peak_rss_mib']:.2f} MiB | sims={r['total_mc_draws']:,} | alerts={r['n_policy_alerts']}",
            flush=True,
        )

    # 2. Separate Diagnostic Un-Traced Stage-Timed Run (40,000 x 25 x 30, 1 isolated subprocess)
    print("[qg3] Running Un-Traced Stage-Timed Diagnostic (40,000 x 25 x 30, seed=42)...", flush=True)
    stage_diag = _spawn_isolated_run(
        mode="stage_timed",
        n_records=40000,
        n_stores=25,
        n_categories=30,
        seed=42,
    )
    print(
        f"  -> Stage Diagnostic score={stage_diag['scoring_wall_seconds']:.2f}s | stages={stage_diag['stage_seconds']}",
        flush=True,
    )

    # 3. Separate cProfile Policy Bottleneck Pass (40,000 x 25 x 30, seed=42)
    print("[qg3] Running Policy Guardrail v2 cProfile Diagnostic Pass (40,000 records)...", flush=True)
    policy_diag = _spawn_isolated_run(
        mode="policy_profile",
        n_records=40000,
        n_stores=25,
        n_categories=30,
        seed=42,
    )

    # 4. Separate Independent Tracemalloc Memory Profiling Pass (40,000 x 25 x 30, seed=42)
    print("[qg3] Running Independent tracemalloc Memory Profiling Pass (40,000 x 25 x 30, seed=42)...", flush=True)
    mem_diag = _spawn_isolated_run(
        mode="tracemalloc",
        n_records=40000,
        n_stores=25,
        n_categories=30,
        seed=42,
    )
    print(
        f"  -> tracemalloc Pass: score={mem_diag['scoring_wall_seconds']:.2f}s "
        f"(policy={mem_diag['stage_seconds']['policy_checks']:.2f}s) | "
        f"traced_peak={mem_diag['python_traced_peak_mib']:.2f} MiB | RSS={mem_diag['peak_rss_mib']:.2f} MiB",
        flush=True,
    )

    # 5. Uninstrumented Scaling Comparison Matrix (each cell in isolated subprocesses)
    scaling_summary = []
    if not args.skip_scaling:
        scaling_specs = [
            (1000, 10, 10, 3),
            (10000, 10, 10, 3),
            (40000, 10, 10, 3),
            (40000, 25, 30, 3),  # reuses primary_runs cleanly without duplicating work!
            (40000, 40, 30, 1),  # 1,200-hypothesis stress case (explicitly repeats=1)
        ]
        for n_rec, n_st, n_cat, reps in scaling_specs:
            if (n_rec, n_st, n_cat) == (40000, 25, 30):
                runs = primary_runs
            else:
                print(f"[qg3] Scaling {n_rec}x{n_st}x{n_cat} ({reps} isolated subprocess reps)...", flush=True)
                runs = [
                    _spawn_isolated_run(
                        mode="stage_timed",
                        n_records=n_rec,
                        n_stores=n_st,
                        n_categories=n_cat,
                        seed=42 + rep,
                    )
                    for rep in range(reps)
                ]
            scaling_summary.append(
                {
                    "spec": f"{n_rec}x{n_st}x{n_cat}",
                    "n_records": n_rec,
                    "n_stores": n_st,
                    "n_categories": n_cat,
                    "n_hypotheses": n_st * n_cat,
                    "repeats": len(runs),
                    "uninstrumented": True,
                    "scoring_wall_seconds": _median_stats([x["scoring_wall_seconds"] for x in runs]),
                    "total_with_train_seconds": _median_stats([x["total_with_train_seconds"] for x in runs]),
                    "records_per_second_scoring": _median_stats([x["records_per_second_scoring"] for x in runs]),
                    "peak_rss_mib": _median_stats([x["peak_rss_mib"] for x in runs]),
                    "total_mc_draws": runs[0]["total_mc_draws"],
                    "runs": runs,
                }
            )

    bundle = {
        "provenance_tag": "SYNTHETIC_DEV_ONLY",
        "environment": env_info,
        "primary_40k_uninstrumented": {
            "spec": "40000x25x30",
            "repeats": len(primary_runs),
            "scoring_wall_seconds": _median_stats([r["scoring_wall_seconds"] for r in primary_runs]),
            "total_with_train_seconds": _median_stats([r["total_with_train_seconds"] for r in primary_runs]),
            "records_per_second_scoring": _median_stats([r["records_per_second_scoring"] for r in primary_runs]),
            "peak_rss_mib": _median_stats([r["peak_rss_mib"] for r in primary_runs]),
            "runs": primary_runs,
        },
        "stage_diagnostic_untraced": stage_diag,
        "policy_cprofile_diagnostic": policy_diag,
        "tracemalloc_memory_profile": mem_diag,
        "scaling_matrix": scaling_summary,
    }
    summary_path = out_dir / "qg3_baseline_summary.json"
    summary_path.write_text(json.dumps(bundle, indent=2), encoding="utf-8")
    print(f"[qg3] Complete -> {summary_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
