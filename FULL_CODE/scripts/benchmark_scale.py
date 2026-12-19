#!/usr/bin/env python3
"""Reproducible end-to-end scale, throughput, and memory benchmark (Workstream 1.3).

Measures every Feedback Engine stage on deterministic SYNTHETIC_DEV_ONLY datasets
spanning 1,000 / 10,000 / 40,000 records and 10x10 / 25x30 / stress store-category
hypothesis families while leaving `monte_carlo_null_simulations` unreduced.

Does NOT claim that synthetic speed or scaling establishes hidden RT-05 model accuracy.
"""

from __future__ import annotations

import argparse
import importlib.metadata as md
import json
import platform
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

from generate_scale_test_data import build_scale_dataset, write_scale_dataset

from feedback_engine.anomaly import (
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
from feedback_engine.contracts import AnomalySignal, EscalationItem
from feedback_engine.dashboard.data_loader import _workspace_from_pipeline_result
from feedback_engine.dashboard.view_models import (
    FilterCriteria,
    apply_filters,
    build_all_team_queues,
    build_issue_evidence_rows,
    build_safety_centre_rows,
    build_store_issue_trend_tables,
    build_weekly_action_brief_rows,
    compute_overview_metrics,
)
from feedback_engine.dedup import deduplicate_exact
from feedback_engine.evaluation import build_leakage_free_splits, run_level1_pipeline
from feedback_engine.ingestion import (
    read_tabular_file,
    validate_raw_records,
    validate_round2_dataset,
    validate_store_master,
)
from feedback_engine.logging_utils import set_global_seed
from feedback_engine.models import run_level1_inference, train_level1_baseline
from feedback_engine.normalisation import normalize_batch
from feedback_engine.policy import evaluate_policy_batch
from feedback_engine.reporting import build_regional_summary, export_regional_brief_pdf
from feedback_engine.routing import build_escalations


def _peak_rss_mb() -> float:
    rss = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    if sys.platform == "darwin":
        return rss / (1024.0 * 1024.0)
    return rss / 1024.0


def _sysctl_str(key: str) -> str | None:
    if sys.platform != "darwin":
        return None
    try:
        out = subprocess.run(["sysctl", "-n", key], capture_output=True, text=True, check=True)
        return out.stdout.strip() or None
    except Exception:
        return None


def collect_environment_info() -> dict[str, Any]:
    mem_bytes = _sysctl_str("hw.memsize")
    ram_gb = round(int(mem_bytes) / (1024.0**3), 2) if mem_bytes and mem_bytes.isdigit() else None
    pkg_versions: dict[str, str] = {}
    for pkg in (
        "numpy",
        "scipy",
        "pandas",
        "polars",
        "scikit-learn",
        "lightgbm",
        "pydantic",
        "rapidfuzz",
        "reportlab",
        "streamlit",
    ):
        try:
            pkg_versions[pkg] = md.version(pkg)
        except md.PackageNotFoundError:
            pkg_versions[pkg] = "not_installed"

    return {
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu_brand": _sysctl_str("machdep.cpu.brand_string") or platform.processor() or "unknown",
        "cpu_logical_cores": _sysctl_str("hw.ncpu"),
        "cpu_physical_cores": _sysctl_str("hw.physicalcpu"),
        "ram_gb": ram_gb,
        "packages": pkg_versions,
    }


def run_single_benchmark_trial(
    *,
    n_records: int,
    n_stores: int,
    n_categories: int,
    seed: int,
    inject_incidents: bool = False,
    run_full_pipeline_verify: bool = False,
) -> dict[str, Any]:
    """Execute one staged end-to-end scale run and measure wall time, RSS, and counts."""
    set_global_seed(seed)
    timings: dict[str, float] = {}
    tracemalloc.start()

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        t0 = time.perf_counter()
        bundle = build_scale_dataset(
            n_records=n_records,
            n_stores=n_stores,
            n_categories=n_categories,
            seed=seed,
            inject_incidents=inject_incidents,
            include_invalid_rows=False,
        )
        paths = write_scale_dataset(bundle, tmp_path / "inputs")
        timings["synthetic_generation_and_io_write"] = round(time.perf_counter() - t0, 4)

        cfg = bundle["cfg"]
        labels_by_id = {x["record_id"]: x for x in bundle["labels"]}

        # 1. Ingestion (Parquet + CSV read)
        t_stage = time.perf_counter()
        raw_fb_rows = read_tabular_file(paths["feedback_parquet"])
        raw_st_rows = read_tabular_file(paths["store_master_csv"])
        timings["ingestion"] = round(time.perf_counter() - t_stage, 4)

        # 2. Schema validation (contract models + Round 2 readiness check)
        t_stage = time.perf_counter()
        raw_records = validate_raw_records(raw_fb_rows)
        stores = validate_store_master(raw_st_rows)
        val_res = validate_round2_dataset(
            feedback_path=paths["feedback_parquet"],
            store_master_path=paths["store_master_csv"],
            cfg=cfg,
            allow_synthetic=True,
        )
        timings["schema_validation"] = round(time.perf_counter() - t_stage, 4)

        stores_by_id = {s.store_id: s for s in stores}
        configured_issues = sorted({str(item["id"]) for item in cfg.taxonomy["issue_types"]})
        n_hypotheses = len(stores) * len(configured_issues)

        # 3. Normalisation
        t_stage = time.perf_counter()
        norm_records = normalize_batch(raw_records)
        timings["normalisation"] = round(time.perf_counter() - t_stage, 4)

        # 4. Deduplication
        t_stage = time.perf_counter()
        dedup_results = deduplicate_exact(raw_records, norm_records, window_hours=72)
        timings["deduplication"] = round(time.perf_counter() - t_stage, 4)

        # 5. Deterministic safety policy guardrail
        t_stage = time.perf_counter()
        policy_alerts = evaluate_policy_batch(norm_records, cfg.safety_lexicons)
        timings["policy_checks"] = round(time.perf_counter() - t_stage, 4)

        # 6. Classification (leakage-free split train + full inference)
        t_stage = time.perf_counter()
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
        t_infer = time.perf_counter()
        tau_act = float(cfg.stats.get("escalation_gates", {}).get("actionability_threshold_tau", 0.65))
        predictions, infer_telemetry = run_level1_inference(
            bundle=clf_bundle,
            norm_records=norm_records,
            raw_records=raw_records,
            actionability_threshold=tau_act,
            heldout_store_ids=splits.heldout_store_ids,
        )
        t_clf_end = time.perf_counter()
        timings["classification_train"] = round(t_infer - t_stage, 4)
        timings["classification"] = round(t_clf_end - t_infer, 4)

        # 7. Statistical detection (exact Stage 5 math + unreduced MC budget)
        t_stage = time.perf_counter()
        exposure_weights = compute_store_exposure_weights(stores, cfg.exposure)
        eligible_events, _ = prepare_heldout_warmup_counts(
            records=raw_records,
            predictions=predictions,
            dedup_results=dedup_results,
            heldout_store_ids=splits.heldout_store_ids,
            actionability_threshold=tau_act,
        )
        store_ids_sorted = sorted(stores_by_id.keys())
        active_pairs = [(sid, iss) for sid in store_ids_sorted for iss in configured_issues]
        assert len(active_pairs) == len(stores) * len(configured_issues)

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
            if rec.timestamp < history_end_excl:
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
                    sum(
                        c
                        for d, c in daily_store_issue[(sid, iss)].items()
                        if min_ts.date() <= d < history_end_excl.date()
                    )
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
                        sum(
                            c
                            for d, c in daily_store_issue[(sid, iss)].items()
                            if min_ts.date() <= d < val_start_dt.date()
                        )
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
            _, _, cusum_max = compute_poisson_cusum_series(
                h_counts, h_rates, shift_multiplier_kappa=kappa, min_mu0=min_mu0
            )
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
        timings["statistical_detection"] = round(time.perf_counter() - t_stage, 4)

        # 8. Routing & escalation engine
        t_stage = time.perf_counter()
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
        timings["routing"] = round(time.perf_counter() - t_stage, 4)

        # 9. PDF generation
        t_stage = time.perf_counter()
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
        timings["pdf_generation"] = round(time.perf_counter() - t_stage, 4)

        # 10. Dashboard workspace & view-model preparation
        t_stage = time.perf_counter()
        pipe_dict = {
            "dedup_results": dedup_results,
            "policy_alerts": policy_alerts,
            "predictions": predictions,
            "anomaly_signals": anomaly_signals,
            "escalations": escalations,
            "regional_summaries": regional_summaries,
            "baseline_validation": baseline_val,
            "inference_telemetry": infer_telemetry,
            "total_runtime_seconds": sum(timings.values()),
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
            data_source_label="SYNTHETIC_DEV_ONLY scale benchmark",
        )
        fv = apply_filters(ws, FilterCriteria())
        _ = compute_overview_metrics(ws, fv)
        _ = build_weekly_action_brief_rows(ws, fv)
        _ = build_all_team_queues(ws, fv)
        _ = build_safety_centre_rows(ws, fv)
        _ = build_issue_evidence_rows(ws, fv)
        _ = build_store_issue_trend_tables(ws, fv)
        timings["dashboard_preparation"] = round(time.perf_counter() - t_stage, 4)

        # Optional parity check on actual run_level1_pipeline() if requested
        pipeline_direct_seconds = None
        if run_full_pipeline_verify:
            t_dir = time.perf_counter()
            res_direct = run_level1_pipeline(
                raw_records=raw_records,
                stores=stores,
                cfg=cfg,
                model_bundle=clf_bundle,
                heldout_store_ids=splits.heldout_store_ids,
                output_dir=tmp_path / "direct_out",
            )
            pipeline_direct_seconds = round(time.perf_counter() - t_dir, 4)
            assert res_direct["n_anomaly_hypotheses"] == n_hypotheses
            assert res_direct["n_escalations"] == len(escalations)

    _, traced_peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    stage_keys = (
        "ingestion",
        "schema_validation",
        "normalisation",
        "deduplication",
        "policy_checks",
        "classification_train",
        "classification",
        "statistical_detection",
        "routing",
        "dashboard_preparation",
        "pdf_generation",
    )
    end_to_end_scoring_seconds = round(
        sum(timings[k] for k in stage_keys if k != "classification_train"),
        4,
    )
    total_with_train_seconds = round(sum(timings[k] for k in stage_keys), 4)

    return {
        "scenario": {
            "n_records": n_records,
            "n_stores": n_stores,
            "n_categories": n_categories,
            "seed": seed,
            "inject_incidents": inject_incidents,
        },
        "stage_seconds": timings,
        "end_to_end_scoring_seconds": end_to_end_scoring_seconds,
        "total_with_train_seconds": total_with_train_seconds,
        "run_level1_pipeline_direct_seconds": pipeline_direct_seconds,
        "records_per_second_scoring": round(n_records / max(end_to_end_scoring_seconds, 1e-6), 1),
        "records_per_second_with_train": round(n_records / max(total_with_train_seconds, 1e-6), 1),
        "peak_rss_mb": round(_peak_rss_mb(), 2),
        "python_traced_peak_mb": round(traced_peak_bytes / (1024.0 * 1024.0), 2),
        "n_hypotheses": n_hypotheses,
        "total_mc_simulations": total_mc_sims,
        "records_accepted": val_res.report["schema_validation"]["accepted_feedback_rows"],
        "records_rejected": val_res.report["schema_validation"]["rejected_feedback_rows"],
        "n_policy_alerts": sum(1 for p in policy_alerts if p.policy_flag),
        "n_escalations": len(escalations),
    }


def _aggregate_trials(trials: list[dict[str, Any]]) -> dict[str, Any]:
    stage_names = list(trials[0]["stage_seconds"].keys())
    stage_summary = {}
    for k in stage_names:
        vals = sorted(t["stage_seconds"][k] for t in trials)
        mid = vals[len(vals) // 2] if len(vals) % 2 == 1 else (vals[len(vals) // 2 - 1] + vals[len(vals) // 2]) / 2.0
        stage_summary[k] = {"median_s": round(mid, 4), "min_s": vals[0], "max_s": vals[-1]}

    def _agg(field: str) -> dict[str, float]:
        vals = sorted(float(t[field]) for t in trials)
        mid = vals[len(vals) // 2] if len(vals) % 2 == 1 else (vals[len(vals) // 2 - 1] + vals[len(vals) // 2]) / 2.0
        return {"median": round(mid, 4), "min": vals[0], "max": vals[-1]}

    first = trials[0]
    return {
        "scenario": first["scenario"],
        "repeats": len(trials),
        "stage_seconds": stage_summary,
        "end_to_end_scoring_seconds": _agg("end_to_end_scoring_seconds"),
        "total_with_train_seconds": _agg("total_with_train_seconds"),
        "records_per_second_scoring": _agg("records_per_second_scoring"),
        "peak_rss_mb": max(t["peak_rss_mb"] for t in trials),
        "python_traced_peak_mb": max(t["python_traced_peak_mb"] for t in trials),
        "n_hypotheses": first["n_hypotheses"],
        "total_mc_simulations": first["total_mc_simulations"],
        "records_accepted": first["records_accepted"],
        "records_rejected": first["records_rejected"],
        "n_policy_alerts": first["n_policy_alerts"],
        "n_escalations": first["n_escalations"],
        "direct_runner_check_seconds": [
            t["run_level1_pipeline_direct_seconds"]
            for t in trials
            if t["run_level1_pipeline_direct_seconds"] is not None
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark Feedback Engine scaling up to 40,000+ records.")
    parser.add_argument(
        "--matrix",
        nargs="+",
        default=["1000x10x10", "10000x10x10", "40000x10x10", "40000x25x30"],
        help="List of `<n_records>x<n_stores>x<n_categories>` specs.",
    )
    parser.add_argument("--repeats", type=int, default=3, help="Number of repeated runs per matrix spec.")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--inject-incidents", action="store_true")
    parser.add_argument("--verify-direct-runner", action="store_true")
    parser.add_argument("--json-out", default=None)
    args = parser.parse_args()

    results = []
    for spec in args.matrix:
        parts = spec.lower().split("x")
        if len(parts) != 3:
            raise ValueError(f"Invalid matrix spec {spec!r}; expected <records>x<stores>x<categories>.")
        n_rec, n_st, n_cat = int(parts[0]), int(parts[1]), int(parts[2])
        trials = []
        for rep in range(args.repeats):
            trials.append(
                run_single_benchmark_trial(
                    n_records=n_rec,
                    n_stores=n_st,
                    n_categories=n_cat,
                    seed=args.seed + rep,
                    inject_incidents=args.inject_incidents,
                    run_full_pipeline_verify=(args.verify_direct_runner and rep == 0),
                )
            )
        results.append(_aggregate_trials(trials))

    report = {
        "provenance_note": "SYNTHETIC_DEV_ONLY performance benchmark (NOT RT-05 model accuracy)",
        "environment": collect_environment_info(),
        "benchmarks": results,
    }
    if args.json_out:
        out = Path(args.json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
