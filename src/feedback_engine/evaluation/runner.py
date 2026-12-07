"""End-to-end Level 1 pipeline orchestrator and Round 2 evaluate.py bridge."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
import time
from typing import Any, Optional

from feedback_engine.anomaly import (
    apply_by_fdr,
    build_gamma_posterior,
    calibrate_horizon_pvalues_monte_carlo,
    combine_dependent_pvalues,
    compute_poisson_cusum_series,
    compute_store_exposure_weights,
    estimate_empirical_bayes_priors,
    estimate_weekday_factors,
    expected_daily_rate,
    prepare_heldout_warmup_counts,
    resolve_exposure_weights_with_provenance,
    rolling_window_burst_series,
    validate_historical_baseline,
)
from feedback_engine.config import EngineConfig
from feedback_engine.contracts import (
    AnomalySignal,
    EscalationItem,
    RawRecord,
    StoreMasterRecord,
)
from feedback_engine.dedup import deduplicate_exact
from feedback_engine.logging_utils import get_logger, set_global_seed
from feedback_engine.models import Level1ClassifierBundle, ModelNotTrainedError, run_level1_inference
from feedback_engine.normalisation import normalize_batch
from feedback_engine.policy import evaluate_policy_batch
from feedback_engine.reporting import build_regional_summary, export_regional_brief_pdf
from feedback_engine.routing import build_escalations
from feedback_engine.security import safe_child_path, safe_filename_token

logger = get_logger(__name__)


def run_level1_pipeline(
    raw_records: list[RawRecord],
    stores: list[StoreMasterRecord],
    cfg: EngineConfig,
    model_bundle: Optional[Level1ClassifierBundle] = None,
    model_artifact_path: Optional[str | Path] = None,
    heldout_store_ids: Optional[set[str]] = None,
    output_dir: str | Path = "outputs",
    fail_on_overdispersion: bool = False,
) -> dict[str, Any]:
    """Execute the complete Level 1 pipeline from validated raw inputs to PDF briefs."""
    t_start = time.perf_counter()
    set_global_seed(int(cfg.eval.get("random_seed", 42)))

    if not raw_records or not stores:
        raise ValueError("Both raw_records and store_master must be non-empty.")

    if model_bundle is None:
        if model_artifact_path is not None and Path(model_artifact_path).exists():
            model_bundle = Level1ClassifierBundle.load(model_artifact_path)
        else:
            raise ModelNotTrainedError(
                "No trained Level 1 model artifact is available. Provide labelled RT-05 training "
                "data to train `Level1ClassifierBundle`, or run `--mode dev-fixture` for synthetic integration verification."
            )

    stores_by_id = {s.store_id: s for s in stores}
    unknown_stores = sorted({r.store_id for r in raw_records} - set(stores_by_id.keys()))
    if unknown_stores:
        raise ValueError(
            f"Feedback records reference store_id(s) missing from store_master: {unknown_stores}"
        )

    configured_issues = sorted({str(item["id"]) for item in cfg.taxonomy.get("issue_types", [])})
    if not configured_issues:
        raise ValueError("Taxonomy configuration must define at least one operational issue category.")
    configured_issue_set = set(configured_issues)

    model_classes = {str(c) for c in getattr(getattr(model_bundle, "issue_head", None), "classes_", [])}
    unmapped_model_issues = sorted(model_classes - configured_issue_set)
    if unmapped_model_issues:
        raise ValueError(
            f"Model issue_head predicts category(ies) missing from configured taxonomy: {unmapped_model_issues}"
        )

    heldout = heldout_store_ids or set()

    # Stage 1: Normalisation & exact identity-aware deduplication
    norm_records = normalize_batch(raw_records)
    dedup_results = deduplicate_exact(raw_records, norm_records, window_hours=72)

    # Stage 2: Parallel deterministic safety guardrail
    policy_alerts = evaluate_policy_batch(norm_records, cfg.safety_lexicons)

    # Stage 3: Independent 3-output baseline classifier
    tau_act = float(cfg.stats.get("escalation_gates", {}).get("actionability_threshold_tau", 0.65))
    predictions, infer_telemetry = run_level1_inference(
        bundle=model_bundle,
        norm_records=norm_records,
        raw_records=raw_records,
        actionability_threshold=tau_act,
        heldout_store_ids=heldout,
    )
    unmapped_pred_issues = sorted({p.pred_issue for p in predictions} - configured_issue_set)
    if unmapped_pred_issues:
        raise ValueError(
            f"Predicted issue category(ies) missing from configured taxonomy: {unmapped_pred_issues}"
        )

    # Pre-define complete fixed hypothesis family (store_master x configured taxonomy) before looking at horizon counts
    store_ids_sorted = sorted(stores_by_id.keys())
    active_pairs = [(sid, iss) for sid in store_ids_sorted for iss in configured_issues]
    n_hypotheses = len(active_pairs)
    fdr_alpha = float(cfg.stats.get("multiple_testing", {}).get("fdr_alpha", 0.05))

    # Stage 5: Gamma-Poisson baseline, NegBin burst, max-CUSUM, BY FDR over fixed horizon
    exposure_weights, exposure_provenance = resolve_exposure_weights_with_provenance(stores, cfg.exposure)
    eligible_events, warmup_audit = prepare_heldout_warmup_counts(
        records=raw_records,
        predictions=predictions,
        dedup_results=dedup_results,
        heldout_store_ids=heldout,
        actionability_threshold=tau_act,
    )

    min_ts = min(r.timestamp for r in raw_records)
    max_ts = max(r.timestamp for r in raw_records)
    horizon_days = int(cfg.stats.get("multiple_testing", {}).get("fixed_horizon_days", 14))
    guard_days = int(cfg.stats.get("baseline", {}).get("guard_band_days", 3))
    horizon_start = max(min_ts, max_ts - timedelta(days=horizon_days - 1))
    history_end_excl = horizon_start - timedelta(days=guard_days)

    # Build daily count tables for historical & horizon windows
    daily_store_issue: dict[tuple[str, str], dict] = defaultdict(lambda: defaultdict(int))
    daily_total_hist: list[tuple[datetime, float]] = []
    for rec, pred in eligible_events:
        daily_store_issue[(rec.store_id, pred.pred_issue)][rec.timestamp.date()] += 1
        if rec.timestamp.date() < history_end_excl.date():
            daily_total_hist.append((rec.timestamp, 1.0))

    weekday_factors = estimate_weekday_factors(
        daily_total_hist,
        min_factor=float(cfg.stats.get("baseline", {}).get("min_weekday_factor", 0.25)),
        max_factor=float(cfg.stats.get("baseline", {}).get("max_weekday_factor", 3.0)),
    )

    # Historical store-issue totals & exposures for empirical Bayes priors
    hist_dates_count = max((history_end_excl.date() - min_ts.date()).days, 0)
    hist_exp_by_store: dict[str, float] = {}
    for st in stores:
        cur = min_ts.date()
        tot_exp = 0.0
        while cur < history_end_excl.date():
            tot_exp += exposure_weights[st.store_id] * weekday_factors.get(cur.weekday(), 1.0)
            cur += timedelta(days=1)
        hist_exp_by_store[st.store_id] = tot_exp

    hist_stats: dict[tuple[str, str], tuple[float, float]] = {}
    for sid, iss in active_pairs:
        day_map = daily_store_issue.get((sid, iss), {})
        y_hist = sum(c for d, c in day_map.items() if min_ts.date() <= d < history_end_excl.date())
        hist_stats[(sid, iss)] = (float(y_hist), hist_exp_by_store.get(sid, 0.0))

    priors = estimate_empirical_bayes_priors(
        historical_store_issue_stats=hist_stats,
        stores_by_id=stores_by_id,
        default_alpha=float(cfg.stats.get("baseline", {}).get("default_prior_alpha", 0.5)),
        default_beta=float(cfg.stats.get("baseline", {}).get("default_prior_beta", 5.0)),
    )

    horizon_dates: list = []
    d_cur = horizon_start.date()
    while d_cur <= max_ts.date():
        horizon_dates.append(d_cur)
        d_cur += timedelta(days=1)

    window_sizes = list(cfg.stats.get("detectors", {}).get("burst", {}).get("rolling_window_days", [2, 3]))
    kappa = float(cfg.stats.get("detectors", {}).get("cusum", {}).get("shift_multiplier_kappa", 3.5))
    min_mu0 = float(cfg.stats.get("detectors", {}).get("cusum", {}).get("min_mu0", 0.005))
    n_mc = int(cfg.stats.get("multiple_testing", {}).get("monte_carlo_null_simulations", 400))
    seed = int(cfg.stats.get("random_seed", 42))

    # Out-of-sample baseline validation on the final 30% of pre-horizon history (over ALL store-issue pairs)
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
                float(sum(c for d, c in daily_store_issue[(sid, iss)].items() if min_ts.date() <= d < val_start_dt.date())),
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

    raw_signals: list[dict[str, Any]] = []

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
        p_cusum, p_burst_h = calibrate_horizon_pvalues_monte_carlo(
            observed_cusum_max=cusum_max,
            observed_min_burst_p=min_bp,
            posterior=posterior,
            horizon_dates=horizon_dates,
            weekday_factors=weekday_factors,
            window_sizes=window_sizes,
            shift_multiplier_kappa=kappa,
            min_mu0=min_mu0,
            n_simulations=n_mc,
            seed=seed + idx,
            n_hypotheses=n_hypotheses,
            fdr_alpha=fdr_alpha,
        )
        p_comb = combine_dependent_pvalues(p_cusum, p_burst_h)
        horizon_recs = [r for r, p in eligible_events if r.store_id == sid and p.pred_issue == iss and r.timestamp.date() in set(horizon_dates)]

        raw_signals.append(
            {
                "store_id": sid,
                "region": st.region,
                "issue_type": iss,
                "observed_horizon_count": int(sum(h_counts)),
                "independent_report_count": len(horizon_recs),
                "distinct_channels": len({r.source_channel for r in horizon_recs}),
                "expected_rate_daily": float(sum(h_rates) / max(len(h_rates), 1)),
                "posterior": posterior,
                "latest_r": latest_r,
                "latest_nb_p": latest_nb_p,
                "latest_bp": latest_bp,
                "p_burst_h": p_burst_h,
                "cusum_max": cusum_max,
                "p_cusum": p_cusum,
                "p_comb": p_comb,
            }
        )

    q_vals = apply_by_fdr([s["p_comb"] for s in raw_signals])
    anomaly_signals: list[AnomalySignal] = []
    for sig, qv in zip(raw_signals, q_vals):
        post = sig["posterior"]
        anomaly_signals.append(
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
                exposure_weight=post.exposure_weight,
                cold_start_status=post.cold_start_status,
                baseline_source=post.baseline_source,
                negbin_r=sig["latest_r"],
                negbin_p=sig["latest_nb_p"],
                burst_p_value=sig["latest_bp"],
                burst_horizon_p_value=sig["p_burst_h"],
                cusum_max_stat=sig["cusum_max"],
                cusum_p_value=sig["p_cusum"],
                combined_p_value=sig["p_comb"],
                by_adjusted_q=qv,
            )
        )

    baseline_validation = validate_historical_baseline(baseline_val_obs)
    statistical_status = str(baseline_validation.get("dispersion_status", "UNKNOWN"))
    statistical_warnings: list[str] = []
    disp_warn = str(baseline_validation.get("dispersion_warning", "")).strip()
    if disp_warn:
        statistical_warnings.append(disp_warn)
    if statistical_status == "FAILED_OVERDISPERSION_ASSUMPTION":
        logger.warning(disp_warn)
        if fail_on_overdispersion:
            raise ValueError(f"Fail-closed statistical baseline check triggered: {disp_warn}")
    elif statistical_status == "WARNING_ELEVATED_DISPERSION":
        logger.warning(disp_warn)

    # Stage 6: 4-way escalation & 5-team deterministic routing
    escalations: list[EscalationItem] = build_escalations(
        raw_records=raw_records,
        stores_by_id=stores_by_id,
        policy_alerts=policy_alerts,
        predictions=predictions,
        dedup_results=dedup_results,
        anomaly_signals=anomaly_signals,
        routing_cfg=cfg.department_routing,
        stats_cfg=cfg.stats,
        baseline_validation=baseline_validation,
    )

    # Stage 7: Regional 1-page PDF briefs
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    regions = sorted({s.region for s in stores})
    brief_paths: dict[str, Path] = {}
    regional_summaries: dict[str, dict] = {}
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
            baseline_validation=baseline_validation,
        )
        safe_reg_slug = safe_filename_token(reg, fallback="region")
        pdf_target = safe_child_path(out_path, f"regional_brief_{safe_reg_slug}.pdf")
        pdf_file = export_regional_brief_pdf(summary, pdf_target)
        brief_paths[reg] = pdf_file
        regional_summaries[reg] = summary

    total_runtime = time.perf_counter() - t_start
    return {
        "n_raw_records": len(raw_records),
        "n_normalized": len(norm_records),
        "n_dedup_eligible": sum(d.eligible_for_counting for d in dedup_results),
        "n_policy_alerts": sum(p.policy_flag for p in policy_alerts),
        "n_anomaly_hypotheses": len(anomaly_signals),
        "n_escalations": len(escalations),
        "baseline_validation": baseline_validation,
        "statistical_status": statistical_status,
        "statistical_warnings": statistical_warnings,
        "exposure_provenance": exposure_provenance,
        "inference_telemetry": infer_telemetry,
        "total_runtime_seconds": float(total_runtime),
        "brief_paths": {k: str(v) for k, v in brief_paths.items()},
        "regional_summaries": regional_summaries,
        "escalations": escalations,
        "anomaly_signals": anomaly_signals,
        "policy_alerts": policy_alerts,
        "predictions": predictions,
        "dedup_results": dedup_results,
        "warmup_audit_count": len(warmup_audit),
    }
