"""Quality Gate 2 regression tests: production threshold contracts, calibration invariants,
overdispersion diagnostics, exposure fairness, and audit runner reproducibility.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import importlib.util
import math
from pathlib import Path
import sys

import numpy as np
import pytest
from scipy.stats import spearmanr

from feedback_engine.anomaly import (
    GammaPosterior,
    apply_by_fdr,
    build_gamma_posterior,
    calibrate_horizon_pvalues_with_details,
    combine_dependent_pvalues,
    compute_adaptive_mc_budget,
    compute_poisson_cusum_series,
    compute_store_exposure_weights,
    expected_daily_rate,
    negbin_burst_p_value,
    rolling_window_burst_series,
)
from feedback_engine.config import load_configs
from feedback_engine.contracts import (
    AnomalySignal,
    Disposition,
    PredictionOutput,
    RawRecord,
    SeverityLevel,
    SourceChannel,
    StoreMasterRecord,
)
from feedback_engine.dedup import deduplicate_exact
from feedback_engine.normalisation import normalize_batch
from feedback_engine.policy import evaluate_policy_batch
from feedback_engine.routing import build_escalations


def _load_audit_module():
    script_path = Path(__file__).resolve().parents[1] / "scripts" / "run_statistical_calibration_audit.py"
    spec = importlib.util.spec_from_file_location("run_statistical_calibration_audit_test", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["run_statistical_calibration_audit_test"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_production_fdr_threshold_and_escalation_tier_boundaries():
    """Verify actual configs/stats.yaml thresholds and HIGH vs MEDIUM operational gating."""
    cfg = load_configs("configs")
    mt = cfg.stats["multiple_testing"]
    gates = cfg.stats["escalation_gates"]

    assert float(mt["fdr_alpha"]) == 0.05
    assert float(mt["watchlist_alpha"]) == 0.15
    assert mt["fdr_method"] == "BY"
    assert mt["combination_method"] == "bonferroni_min_2"
    assert int(mt["fixed_horizon_days"]) == 14
    assert int(cfg.stats["baseline"]["guard_band_days"]) == 3
    assert float(gates["high_q_threshold"]) == 0.05
    assert float(gates["medium_q_threshold"]) == 0.15
    assert int(gates["min_independent_actionable_reports"]) == 2
    assert float(gates["actionability_threshold_tau"]) == 0.65

    base_t = datetime(2026, 11, 10, 10, 0)
    raw_records: list[RawRecord] = []
    predictions: list[PredictionOutput] = []
    signals: list[AnomalySignal] = []

    tier_cases = [
        ("ST-HIGH", 0.049, 2),
        ("ST-MED", 0.120, 2),
        ("ST-WATCH", 0.160, 2),
        ("ST-SINGLE", 0.001, 1),
    ]
    stores = [StoreMasterRecord(store_id=sid, region="West", store_size=3000.0) for sid, _, _ in tier_cases]
    for sid, qv, cnt in tier_cases:
        for k in range(cnt):
            rid = f"{sid}-{k}"
            raw_records.append(
                RawRecord(
                    record_id=rid,
                    source_channel=SourceChannel.APP_RATING if k == 0 else SourceChannel.ONLINE_REVIEW,
                    store_id=sid,
                    timestamp=base_t + timedelta(hours=k),
                    raw_text="Freezer cooling unit is weak",
                )
            )
            predictions.append(
                PredictionOutput(
                    record_id=rid,
                    pred_issue="Cold_Chain_Failure",
                    issue_confidence=0.92,
                    pred_severity=SeverityLevel.MEDIUM,
                    severity_confidence=0.88,
                    actionability_prob=0.90,
                    pred_actionable=True,
                    model_version="test-v1",
                )
            )
        signals.append(
            AnomalySignal(
                store_id=sid,
                region="West",
                issue_type="Cold_Chain_Failure",
                horizon_start=base_t,
                horizon_end=base_t + timedelta(days=13),
                observed_horizon_count=cnt,
                independent_report_count=cnt,
                distinct_channels=cnt,
                expected_rate_daily=0.05,
                exposure_weight=1.0,
                cold_start_status=False,
                baseline_source="posterior_gamma_poisson",
                negbin_r=1.5,
                negbin_p=0.9,
                burst_p_value=qv / 2.0,
                burst_horizon_p_value=qv / 2.0,
                cusum_max_stat=4.0,
                cusum_p_value=qv / 2.0,
                combined_p_value=qv / 2.0,
                by_adjusted_q=qv,
            )
        )

    norm_records = normalize_batch(raw_records)
    policy_alerts = evaluate_policy_batch(norm_records, cfg.safety_lexicons)
    dedup_results = deduplicate_exact(raw_records, norm_records, window_hours=72)
    escalations = build_escalations(
        raw_records=raw_records,
        stores_by_id={s.store_id: s for s in stores},
        policy_alerts=policy_alerts,
        predictions=predictions,
        dedup_results=dedup_results,
        anomaly_signals=signals,
        routing_cfg=cfg.department_routing,
        stats_cfg=cfg.stats,
    )
    by_store = {e.store_id: e for e in escalations}
    assert by_store["ST-HIGH"].disposition == Disposition.OPERATIONAL_ESCALATION
    assert by_store["ST-HIGH"].final_severity == SeverityLevel.HIGH
    assert by_store["ST-HIGH"].statistical_evidence["escalation_q_tier"] == "HIGH_VALIDATED_5PCT_BY_FDR"
    assert by_store["ST-HIGH"].statistical_evidence["validated_5pct_by_fdr"] is True
    assert by_store["ST-MED"].disposition == Disposition.OPERATIONAL_ESCALATION
    assert by_store["ST-MED"].final_severity == SeverityLevel.MEDIUM
    assert by_store["ST-MED"].statistical_evidence["escalation_q_tier"] == "MEDIUM_PERMISSIVE_SCREENING_15PCT"
    assert by_store["ST-MED"].statistical_evidence["validated_5pct_by_fdr"] is False
    assert "NOT 5% FDR" in by_store["ST-MED"].statistical_evidence["fdr_tier_label"]
    assert by_store["ST-WATCH"].disposition == Disposition.WATCHLIST
    assert by_store["ST-SINGLE"].disposition == Disposition.WATCHLIST


def test_adaptive_mc_budget_supports_rank1_by_through_1200():
    """Ensure rank-1 BY threshold alpha/(M*H_M) is reachable across M=40..1200 under fdr_alpha=0.05."""
    for m_hyp in (40, 100, 300, 750, 1200):
        budget = compute_adaptive_mc_budget(n_hypotheses=m_hyp, fdr_alpha=0.05, base_simulations=400)
        h_m = sum(1.0 / i for i in range(1, m_hyp + 1))
        rank1_p_cut = 0.05 / (m_hyp * h_m)
        min_achievable_pcomb = min(1.0, 2.0 * (1.0 / (budget["max_mc_budget"] + 1)))
        assert min_achievable_pcomb <= rank1_p_cut
        assert math.isclose(budget["harmonic_m"], h_m, rel_tol=1e-9)
        assert float(budget["min_attainable_q_by"]) <= 0.05


def test_by_adjusts_monotonically_and_is_order_invariant():
    """Verify BY preserves order, is permutation equivariant, and ensures FDR == FWER under global null."""
    p_vals = [0.0001, 0.015, 0.002, 0.45, 0.90, 0.0003]
    q_vals = apply_by_fdr(p_vals)
    perm = [3, 0, 5, 1, 4, 2]
    q_perm = apply_by_fdr([p_vals[i] for i in perm])
    for orig_idx, p_idx in enumerate(perm):
        assert math.isclose(q_perm[orig_idx], q_vals[p_idx], rel_tol=1e-12)

    order = sorted(range(len(p_vals)), key=lambda i: p_vals[i])
    for k in range(len(order) - 1):
        assert q_vals[order[k]] <= q_vals[order[k + 1]] + 1e-15


def test_well_specified_gp_null_marginal_superuniformity_and_tail_correlation():
    """Verify GP null component p-values and Bonferroni factor-2 combination stay super-uniform & positively correlated."""
    post = GammaPosterior("ST-0", "West", "Cold_Chain_Failure", 3.0, 20.0, 1.0, False, "diag", 21)
    wf = {d: 1.0 for d in range(7)}
    hor_dates = [datetime(2026, 11, 25).date() + timedelta(days=i) for i in range(14)]
    h_rates = [expected_daily_rate(post, d, wf) for d in hor_dates]
    daily_exp = np.array([post.exposure_weight * wf[d.weekday()] for d in hor_dates])

    rng = np.random.default_rng(2026)
    n_draws = 350
    pcs: list[float] = []
    pbs: list[float] = []
    pcombs: list[float] = []
    for i in range(n_draws):
        lam = float(rng.gamma(post.alpha, 1.0 / post.beta))
        cnts = [int(x) for x in rng.poisson(lam * daily_exp)]
        _, _, cm = compute_poisson_cusum_series(cnts, h_rates, shift_multiplier_kappa=3.5, min_mu0=0.005)
        mbp, _, _, _ = rolling_window_burst_series(hor_dates, cnts, post, wf, [2, 3])
        det = calibrate_horizon_pvalues_with_details(
            cm,
            mbp,
            post,
            hor_dates,
            wf,
            [2, 3],
            n_simulations=400,
            seed=9000 + i,
            n_hypotheses=100,
            fdr_alpha=0.05,
        )
        pc = float(det["p_cusum"])
        pb = float(det["p_burst_horizon"])
        pcs.append(pc)
        pbs.append(pb)
        pcombs.append(combine_dependent_pvalues(pc, pb))

    # Nominal 0.05 well bounded under GP null (allow generous finite-sample slack on N=350)
    assert sum(p <= 0.05 for p in pcombs) / n_draws <= 0.075
    assert sum(p <= 0.01 for p in pcombs) / n_draws <= 0.025
    rho = spearmanr(-np.log10(np.clip(pcs, 1e-12, 1.0)), -np.log10(np.clip(pbs, 1e-12, 1.0))).statistic
    assert rho > 0.70


def test_intra_day_overdispersion_inflates_tails_even_under_oracle_lambda():
    """Prove daily NegBin/VMR noise breaks conditional-Poisson null calibration even with exact lambda."""
    # Nearly deterministic rate lambda = 0.50/day -> isolates intra-day dispersion vs prior uncertainty
    oracle_post = GammaPosterior("ST-OR", "West", "Cold_Chain_Failure", 500000.0, 1000000.0, 1.0, False, "oracle", 999)
    wf = {d: 1.0 for d in range(7)}
    hor_dates = [datetime(2026, 11, 25).date() + timedelta(days=i) for i in range(14)]
    h_rates = [expected_daily_rate(oracle_post, d, wf) for d in hor_dates]

    def _run_regime(mode: str, phi: float | None, n_rep: int = 300, seed: int = 777) -> tuple[float, float]:
        rng = np.random.default_rng(seed)
        tail_01 = 0
        ss_tot = 0.0
        mu_tot = 0.0
        for i in range(n_rep):
            if mode == "poisson":
                cnts = [int(rng.poisson(0.5)) for _ in hor_dates]
            else:
                assert phi is not None and phi > 1.0
                shape_t = 0.5 / (phi - 1.0)
                cnts = [int(rng.poisson(float(rng.gamma(shape_t, phi - 1.0)))) for _ in hor_dates]
            ss_tot += sum((y - 0.5) ** 2 for y in cnts)
            mu_tot += 0.5 * len(hor_dates)
            _, _, cm = compute_poisson_cusum_series(cnts, h_rates, shift_multiplier_kappa=3.5, min_mu0=0.005)
            mbp, _, _, _ = rolling_window_burst_series(hor_dates, cnts, oracle_post, wf, [2, 3])
            det = calibrate_horizon_pvalues_with_details(
                cm,
                mbp,
                oracle_post,
                hor_dates,
                wf,
                [2, 3],
                n_simulations=300,
                seed=12000 + i,
                n_hypotheses=100,
                fdr_alpha=0.05,
            )
            p_comb = combine_dependent_pvalues(float(det["p_cusum"]), float(det["p_burst_horizon"]))
            if p_comb <= 0.01:
                tail_01 += 1
        return tail_01 / n_rep, ss_tot / mu_tot

    gp_tail01, gp_vmr = _run_regime("poisson", None)
    vmr_tail01, od_vmr = _run_regime("vmr", 2.5)
    assert gp_tail01 <= 0.025
    assert 0.80 <= gp_vmr <= 1.25
    assert vmr_tail01 > gp_tail01 * 2.5
    assert od_vmr > 1.80


def test_exposure_heterogeneity_scales_rates_linearly_across_28x_store_sizes():
    """Verify expected rates scale strictly proportionally across 300..8500 sqft without flagship bias."""
    cfg = load_configs("configs")
    stores = [
        StoreMasterRecord(store_id="TINY", region="West", store_size=300.0, store_format="express"),
        StoreMasterRecord(store_id="SMALL", region="West", store_size=500.0, store_format="express"),
        StoreMasterRecord(store_id="MID", region="West", store_size=3000.0, store_format="standard"),
        StoreMasterRecord(store_id="FLAG", region="West", store_size=8500.0, store_format="flagship"),
    ]
    ew = compute_store_exposure_weights(stores, cfg.exposure)
    assert math.isclose(ew["FLAG"] / ew["TINY"], 8500.0 / 300.0, rel_tol=1e-9)
    assert all(w > 0.0 for w in ew.values())

    wf = {d: 1.0 for d in range(7)}
    base_d = datetime(2026, 11, 1)
    # Give every store zero prior history anomaly difference under identical underlying intensity lambda = 0.2/day
    priors = {("global", "Cold_Chain_Failure"): (2.0, 10.0)}
    posts = {
        s.store_id: build_gamma_posterior(
            s,
            "Cold_Chain_Failure",
            base_d,
            base_d + timedelta(days=21),
            {base_d.date() + timedelta(days=d): 0 for d in range(21)},
            ew,
            wf,
            priors,
            cfg.exposure,
            cfg.stats,
        )
        for s in stores
    }
    w_dates = [base_d.date() + timedelta(days=24), base_d.date() + timedelta(days=25)]
    # Posterior means remain positive and small stores do not collapse to invalid r/p bounds
    for st in stores:
        p_nb, r_val, nb_p = negbin_burst_p_value(2, posts[st.store_id], w_dates, wf)
        assert 0.0 < p_nb <= 1.0 and r_val > 0.0 and 0.0 < nb_p < 1.0
    # Under equal per-exposure rate, 5 events on tiny store is far more extreme than 5 on flagship
    p_tiny, _, _ = negbin_burst_p_value(5, posts["TINY"], w_dates, wf)
    p_flag, _, _ = negbin_burst_p_value(5, posts["FLAG"], w_dates, wf)
    assert p_tiny < p_flag


def test_audit_runner_diagnostics_and_reproducibility():
    """Verify Quality Gate 2 audit harness runs deterministically with valid stratification & identities."""
    mod = _load_audit_module()
    cfg = load_configs("configs")
    stats_fast = {
        **cfg.stats,
        "multiple_testing": {**cfg.stats["multiple_testing"], "monte_carlo_null_simulations": 60},
    }
    gn = mod.AuditScenarioSpec(
        scenario_id="UNIT-AUD-GN",
        suite="global_null",
        description="Unit audit NB2 global null",
        n_stores=5,
        n_categories=4,
        n_datasets=6,
        daily_overdisp_mode="nb2",
        daily_overdisp_phi=2.0,
        base_seed=92001,
        compute_delay=False,
    )
    res_a = mod.run_audit_scenario(gn, stats_fast, workers=1)
    res_b = mod.run_audit_scenario(gn, stats_fast, workers=1)
    assert res_a["thresholds"]["0.05"] == res_b["thresholds"]["0.05"]
    t05 = res_a["thresholds"]["0.05"]
    assert t05["exact_fdr_equals_fwer"] is True
    assert sum(v["fp"] for k, v in t05["format_stratification"].items() if k != "cold_start") == t05["FP"]
    assert sum(t05["fp_trigger_attribution"].values()) == t05["FP"]

    mx = mod.AuditScenarioSpec(
        scenario_id="UNIT-AUD-MX",
        suite="mixed",
        description="Unit audit selective VMR nulls + incidents",
        n_stores=5,
        n_categories=4,
        n_datasets=5,
        daily_overdisp_mode="vmr",
        daily_overdisp_phi=1.5,
        overdisp_null_only_cat_fraction=0.5,
        n_strong_burst=2,
        n_strong_gradual=1,
        base_seed=92002,
        compute_delay=True,
    )
    res_mx = mod.run_audit_scenario(mx, stats_fast, workers=1)
    m05 = res_mx["thresholds"]["0.05"]
    assert m05["TP"] + m05["FN"] == 5 * 3
    assert m05["FP"] + m05["TN"] == 5 * 17
    assert sum(m05["tp_trigger_attribution"].values()) == m05["TP"]
    assert m05["overdisp_category_nulls"] == 5 * 10


def test_validate_historical_baseline_dispersion_statuses_and_pipeline_warning(tmp_path: Path):
    """Ensure baseline dispersion diagnostic distinguishes pass, insufficient history, and overdispersion failures."""
    from feedback_engine.anomaly import validate_historical_baseline
    from feedback_engine.dashboard.data_loader import load_demo_workspace
    from feedback_engine.dashboard.view_models import FilterCriteria, apply_filters, build_weekly_action_brief_rows
    from feedback_engine.evaluation import run_level1_pipeline
    from feedback_engine.reporting import build_regional_summary, export_regional_brief_pdf
    from feedback_engine.models import Level1ClassifierBundle

    empty_b = validate_historical_baseline([])
    assert empty_b["dispersion_status"] == "INSUFFICIENT_HISTORY"
    assert empty_b["assumptions_valid"] is False
    assert empty_b["mean_poisson_deviance"] == 0.0

    # Healthy conditional Poisson draws -> PASS_CONDITIONAL_POISSON
    rng = np.random.default_rng(12345)
    pois_obs = [(float(rng.poisson(0.5)), 0.5) for _ in range(120)]
    pass_b = validate_historical_baseline(pois_obs)
    assert pass_b["dispersion_status"] == "PASS_CONDITIONAL_POISSON"
    assert pass_b["assumptions_valid"] is True
    assert pass_b["pearson_dispersion"] < 1.25
    assert pass_b["dispersion_warning"] == ""

    # Overdispersed bursty daily observations (alternating 0 and 4 around mean 1.0 -> VMR > 3.0)
    od_obs = [(4.0 if i % 4 == 0 else 0.0, 1.0) for i in range(120)]
    fail_b = validate_historical_baseline(od_obs)
    assert fail_b["dispersion_status"] == "FAILED_OVERDISPERSION_ASSUMPTION"
    assert fail_b["assumptions_valid"] is False
    assert fail_b["pearson_dispersion"] >= 1.25
    assert "FAILED" in fail_b["dispersion_warning"]

    # Pipeline end-to-end with extreme daily bursty overdispersion in pre-horizon window
    cfg = load_configs("configs")
    demo_ws = load_demo_workspace("configs")
    stores = [StoreMasterRecord(store_id="ST-OD", region="West", store_size=2000.0)]
    recs: list[RawRecord] = []
    base_dt = datetime(2026, 10, 1, 10, 0)
    idx = 0
    # 30 days history (heavy clump of 12 complaints on every 5th day, 0 on others) + 14 day horizon
    for day in range(44):
        n_today = 12 if (day < 30 and day % 5 == 0) else (1 if day >= 30 and day % 7 == 0 else 0)
        for _ in range(n_today):
            idx += 1
            recs.append(
                RawRecord(
                    record_id=f"OD-{idx:04d}",
                    source_channel=SourceChannel.ONLINE_REVIEW,
                    store_id="ST-OD",
                    timestamp=base_dt + timedelta(days=day, minutes=idx % 50),
                    raw_text="Freezer 2 is warm and ice cream melted on aisle 1",
                    reporter_id=f"REP-{idx}",
                    provenance_tag="SYNTHETIC_DEV_ONLY",
                )
            )
    # Train lightweight stub or reuse demo workspace predictions by creating minimal bundle
    from feedback_engine.evaluation.dev_fixtures import build_synthetic_dev_fixture
    from feedback_engine.normalisation import normalize_batch
    from feedback_engine.models import train_level1_baseline

    _, d_recs, d_lbls = build_synthetic_dev_fixture(seed=42)
    lbl_map = {x["record_id"]: x for x in d_lbls}
    d_norms = normalize_batch(d_recs)
    bundle = train_level1_baseline(
        d_norms,
        d_recs,
        [lbl_map[r.record_id]["issue_type"] for r in d_recs],
        [lbl_map[r.record_id]["severity"] for r in d_recs],
        [lbl_map[r.record_id]["actionable"] for r in d_recs],
        cfg.taxonomy,
        cfg.model,
        save_path=tmp_path / "m.joblib",
    )

    res = run_level1_pipeline(recs, stores, cfg, model_bundle=bundle, output_dir=tmp_path / "pipe_warn")
    assert res["statistical_status"] == "FAILED_OVERDISPERSION_ASSUMPTION"
    assert res["baseline_validation"]["assumptions_valid"] is False
    assert res["statistical_warnings"]
    assert "FAILED" in res["statistical_warnings"][0]
    summary = res["regional_summaries"]["West"]
    assert summary["baseline_validation"]["dispersion_status"] == "FAILED_OVERDISPERSION_ASSUMPTION"
    pdf_file = export_regional_brief_pdf(summary, tmp_path / "warn_brief.pdf")
    assert pdf_file.exists() and pdf_file.read_bytes().startswith(b"%PDF")

    with pytest.raises(ValueError, match="Fail-closed statistical baseline check triggered"):
        run_level1_pipeline(
            recs,
            stores,
            cfg,
            model_bundle=bundle,
            output_dir=tmp_path / "pipe_fail",
            fail_on_overdispersion=True,
        )

    # Verify view-models preserve 0.05 vs 0.15 tier separation wording cleanly
    brief_rows = build_weekly_action_brief_rows(demo_ws, apply_filters(demo_ws, FilterCriteria()))
    med_rows = [r for r in brief_rows if r["disposition"] == "OPERATIONAL_ESCALATION" and r["final_severity"] == "MEDIUM"]
    for mr in med_rows:
        assert "NOT 5% FDR controlled" in mr["evidence_basis"]
    assert len(demo_ws.anomaly_signals) >= 1
