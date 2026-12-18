"""Synthetic incident challenge suite covering Scenarios A through H (Workstream 2).

All generated records are strictly `SYNTHETIC_DEV_ONLY` controlled experiments designed
to test statistical surveillance, provenance preservation, exposure scaling, and policy context
handling. Results MUST NOT be presented as hidden Round 2 RT-05 organiser accuracy.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any

import numpy as np

from feedback_engine.anomaly import (
    apply_by_fdr,
    build_gamma_posterior,
    calibrate_horizon_pvalues_with_details,
    combine_dependent_pvalues,
    compute_poisson_cusum_series,
    compute_store_exposure_weights,
    estimate_empirical_bayes_priors,
    expected_daily_rate,
    rolling_window_burst_series,
)
from feedback_engine.config import EngineConfig, load_configs
from feedback_engine.contracts import (
    DedupStatus,
    Disposition,
    PredictionOutput,
    RawRecord,
    SeverityLevel,
    SourceChannel,
    StoreMasterRecord,
    VerificationStatus,
)
from feedback_engine.dashboard.data_loader import _workspace_from_pipeline_result
from feedback_engine.dashboard.view_models import (
    FilterCriteria,
    apply_filters,
    build_issue_evidence_rows,
    build_weekly_action_brief_rows,
)
from feedback_engine.evaluation import run_level1_pipeline
from feedback_engine.normalisation import normalize_batch

CHALLENGE_TAG = "SYNTHETIC_DEV_ONLY"


class MetadataDrivenModelStub:
    """Controlled classifier stub allowing deterministic separation of statistical vs ML tests."""

    def __init__(self, taxonomy_cfg: dict[str, Any]) -> None:
        classes = [str(item["id"]) for item in taxonomy_cfg.get("issue_types", [])]
        self.issue_head = SimpleNamespace(classes_=classes)

    def predict(
        self,
        norm_records: list[Any],
        raw_records: list[RawRecord],
        actionability_threshold: float = 0.65,
        heldout_store_ids: set[str] | None = None,
    ) -> list[PredictionOutput]:
        held = heldout_store_ids or set()
        outputs: list[PredictionOutput] = []
        for r in raw_records:
            iss = str(r.metadata.get("issue", "General_Praise_Noise"))
            sev = SeverityLevel(str(r.metadata.get("sev", "MEDIUM")))
            act_prob = float(r.metadata.get("act_prob", 0.90))
            outputs.append(
                PredictionOutput(
                    record_id=r.record_id,
                    pred_issue=iss,
                    issue_confidence=0.93,
                    pred_severity=sev,
                    severity_confidence=0.88,
                    actionability_prob=act_prob,
                    pred_actionable=act_prob >= actionability_threshold,
                    model_version="challenge-stub-v1",
                    feature_provenance="controlled_synthetic_metadata",
                    is_heldout_store_warmup=(r.store_id in held),
                )
            )
        return outputs


def _default_challenge_stores() -> list[StoreMasterRecord]:
    return [
        StoreMasterRecord(
            store_id="CH-FLAG", region="West", store_size=12000.0, store_format="flagship", city_tier="tier_1"
        ),
        StoreMasterRecord(
            store_id="CH-STD1", region="West", store_size=3000.0, store_format="standard", city_tier="tier_1"
        ),
        StoreMasterRecord(
            store_id="CH-STD2", region="South", store_size=2800.0, store_format="standard", city_tier="tier_2"
        ),
        StoreMasterRecord(
            store_id="CH-EXP1", region="South", store_size=500.0, store_format="express", city_tier="tier_2"
        ),
    ]


def _rec(
    rid: str,
    *,
    store_id: str,
    ts: datetime,
    channel: SourceChannel,
    text: str,
    issue: str,
    sev: str = "MEDIUM",
    act_prob: float = 0.90,
    reporter_id: str | None = None,
    message_id: str | None = None,
    copy_provenance_id: str | None = None,
) -> RawRecord:
    return RawRecord(
        record_id=rid,
        source_record_id=f"SRC-{rid}" if (reporter_id or message_id) else None,
        source_channel=channel,
        store_id=store_id,
        timestamp=ts,
        raw_text=text,
        reporter_id=reporter_id,
        message_id=message_id,
        copy_provenance_id=copy_provenance_id,
        provenance_tag=CHALLENGE_TAG,
        metadata={"issue": issue, "sev": sev, "act_prob": act_prob},
    )


def _baseline_background(stores: list[StoreMasterRecord], start_ts: datetime) -> list[RawRecord]:
    """Generate quiet proportional pre-horizon and horizon background across stores."""
    recs: list[RawRecord] = []
    idx = 0
    # 17 pre-horizon days (days 0..16, guard=14..16, horizon=14..27 -> horizon starts day 14 of 28)
    for st in stores:
        # Proportional daily rate (~0.10 * exposure_weight) so large stores do not trigger false bursts
        rel = st.store_size / 3000.0
        n_hist = max(1, int(round(12 * rel)))
        for k in range(n_hist):
            idx += 1
            recs.append(
                _rec(
                    f"BG-HIST-{st.store_id}-{k}",
                    store_id=st.store_id,
                    ts=start_ts + timedelta(days=k % 11, hours=(k * 3) % 12),
                    channel=SourceChannel.ONLINE_REVIEW if k % 2 == 0 else SourceChannel.APP_RATING,
                    text=f"Minor billing queue delay check #{idx}",
                    issue="Billing_POS_Failure" if st.store_id != "CH-STD1" else "Delivery_Packaging_Damage",
                    sev="MEDIUM",
                    act_prob=0.80,
                    reporter_id=f"BG-REP-{st.store_id}-{k}",
                    message_id=f"BG-MSG-{idx}",
                )
            )
    return recs


def evaluate_all_scenarios(tmp_dir: Any, cfg: EngineConfig | None = None) -> dict[str, Any]:
    """Execute Scenarios A–H end-to-end and return detailed pass/fail outcomes."""
    cfg = cfg or load_configs("configs")
    stub = MetadataDrivenModelStub(cfg.taxonomy)
    stores = _default_challenge_stores()
    t0 = datetime(2026, 11, 1, 8, 0)

    recs = _baseline_background(stores, t0)

    # --- Scenario F background vs horizon at large store CH-FLAG (proportional normal traffic) ---
    # 16 days pre-horizon (~1.5/day across Billing_POS_Failure) + steady horizon (~1.5/day, no spike)
    for d in range(11):
        for rep in range(2):
            recs.append(
                _rec(
                    f"F-PRE-{d}-{rep}",
                    store_id="CH-FLAG",
                    ts=t0 + timedelta(days=d, hours=rep * 4),
                    channel=SourceChannel.ONLINE_REVIEW if rep == 0 else SourceChannel.APP_RATING,
                    text=f"Large store normal pricing check {d}-{rep}",
                    issue="Pricing_Promotion_Error",
                    act_prob=0.85,
                    reporter_id=f"F-PRE-U-{d}-{rep}",
                    message_id=f"F-PRE-M-{d}-{rep}",
                )
            )
    for d in range(14, 28):
        recs.append(
            _rec(
                f"F-HOR-{d}",
                store_id="CH-FLAG",
                ts=t0 + timedelta(days=d, hours=5),
                channel=SourceChannel.ONLINE_REVIEW,
                text=f"Large store steady normal pricing volume day {d}",
                issue="Pricing_Promotion_Error",
                act_prob=0.85,
                reporter_id=f"F-HOR-U-{d}",
                message_id=f"F-HOR-M-{d}",
            )
        )

    # --- Scenario A: Sudden burst in CH-STD2 on Cold_Chain_Failure (6 distinct reports over 36h) ---
    for k in range(6):
        recs.append(
            _rec(
                f"SCENA-{k}",
                store_id="CH-STD2",
                ts=t0 + timedelta(days=26 + (k // 3), hours=k * 3),
                channel=SourceChannel.STAFF_WHATSAPP if k % 2 == 0 else SourceChannel.ONLINE_REVIEW,
                text=f"Dairy chiller warm +10C spoiled yogurt pack {k}",
                issue="Cold_Chain_Failure",
                sev="HIGH",
                act_prob=0.95,
                reporter_id=f"SA-U-{k}",
                message_id=f"SA-M-{k}",
            )
        )

    # --- Scenario B: Gradual multi-day ramp in CH-EXP1 on Stock_Availability_Mismatch (no big 1-day jump) ---
    # Daily ramp across 7 horizon days: [1, 1, 1, 2, 2, 2, 3] = 12 distinct reports in small store
    gradual_counts = [1, 1, 1, 2, 2, 2, 3]
    seq_b = 0
    for day_off, n_day in enumerate(gradual_counts):
        for c in range(n_day):
            seq_b += 1
            recs.append(
                _rec(
                    f"SCENB-{seq_b}",
                    store_id="CH-EXP1",
                    ts=t0 + timedelta(days=21 + day_off, hours=1 + c * 3),
                    channel=SourceChannel.STAFF_WHATSAPP if c % 2 == 0 else SourceChannel.APP_RATING,
                    text=f"Staple atta shelf empty restock lag day {day_off} #{c}",
                    issue="Stock_Availability_Mismatch",
                    sev="MEDIUM",
                    act_prob=0.92,
                    reporter_id=f"SB-U-{seq_b}",
                    message_id=f"SB-M-{seq_b}",
                )
            )

    # --- Scenario C: Multi-channel App_Digital_Ordering incident + cross-channel copy at CH-STD1 ---
    channels_c = [
        SourceChannel.ONLINE_REVIEW,
        SourceChannel.APP_RATING,
        SourceChannel.STAFF_WHATSAPP,
        SourceChannel.CALL_TRANSCRIPT,
    ]
    for k, ch in enumerate(channels_c):
        recs.append(
            _rec(
                f"SCENC-{k}",
                store_id="CH-STD1",
                ts=t0 + timedelta(days=26, hours=k * 2),
                channel=ch,
                text=f"Mobile app checkout OTP crash across channels report #{k}",
                issue="App_Digital_Ordering",
                sev="MEDIUM",
                act_prob=0.94,
                reporter_id=f"SC-U-{k}",
                message_id=f"SC-M-{k}",
            )
        )
    recs.append(
        _rec(
            "SCENC-COPY",
            store_id="CH-STD1",
            ts=t0 + timedelta(days=26, hours=10),
            channel=SourceChannel.CALL_TRANSCRIPT,
            text="Agent note copied from online review SCENC-0",
            issue="App_Digital_Ordering",
            sev="MEDIUM",
            act_prob=0.94,
            reporter_id=None,
            message_id=None,
            copy_provenance_id="SCENC-0",
        )
    )

    # --- Scenario D: Isolated single angry review (non-policy) in CH-FLAG ---
    recs.append(
        _rec(
            "SCEND-SINGLE",
            store_id="CH-FLAG",
            ts=t0 + timedelta(days=27, hours=2),
            channel=SourceChannel.APP_RATING,
            text="Worst crushed box ever, terribly annoyed!!",
            issue="Delivery_Packaging_Damage",
            sev="HIGH",
            act_prob=0.80,
            reporter_id="SD-U-1",
            message_id="SD-M-1",
        )
    )

    # --- Scenario E: Low-volume safety incident (vol=1) misclassified by ML as Stock_Availability_Mismatch ---
    recs.append(
        _rec(
            "SCENE-WIRE",
            store_id="CH-STD1",
            ts=t0 + timedelta(days=27, hours=4),
            channel=SourceChannel.STAFF_WHATSAPP,
            text="exposed wire near freezer 3 panel causing electric shock hazard",
            issue="Stock_Availability_Mismatch",
            sev="LOW",
            act_prob=0.90,
            reporter_id="SE-U-1",
            message_id="SE-M-1",
        )
    )

    # --- Scenario G: Duplicate inflation (unverified candidates + confirmed identical reporter duplicate) ---
    for k in range(3):
        recs.append(
            _rec(
                f"SCENG-CAND-{k}",
                store_id="CH-STD2",
                ts=t0 + timedelta(days=27, hours=k * 2),
                channel=SourceChannel.ONLINE_REVIEW,
                text="POS counter 4 screen freezing repeatedly on card tap",
                issue="Billing_POS_Failure",
                sev="MEDIUM",
                act_prob=0.88,
                reporter_id=None,
                message_id=None,
            )
        )
    for k in range(2):
        recs.append(
            _rec(
                f"SCENG-SAME-{k}",
                store_id="CH-STD2",
                ts=t0 + timedelta(days=27, hours=8 + k),
                channel=SourceChannel.APP_RATING,
                text="Same customer resubmitting receipt issue",
                issue="Pricing_Promotion_Error",
                sev="MEDIUM",
                act_prob=0.85,
                reporter_id="SG-SAME-USER",
                message_id=f"SG-SAME-M-{k}",
            )
        )

    # --- Scenario H: False policy contexts (clean negations / hypothetical benign) vs quoted denial ---
    recs.append(
        _rec(
            "SCENH-NEG",
            store_id="CH-FLAG",
            ts=t0 + timedelta(days=27, hours=6),
            channel=SourceChannel.ONLINE_REVIEW,
            text="Store is spotless: no broken glass, no allergens, no rude staff anywhere.",
            issue="General_Praise_Noise",
            sev="LOW",
            act_prob=0.10,
            reporter_id="SH-U-1",
            message_id="SH-M-1",
        )
    )
    recs.append(
        _rec(
            "SCENH-HYPO",
            store_id="CH-FLAG",
            ts=t0 + timedelta(days=27, hours=7),
            channel=SourceChannel.ONLINE_REVIEW,
            text="What if a wire transfer takes longer, billing desk helped politely.",
            issue="General_Praise_Noise",
            sev="LOW",
            act_prob=0.10,
            reporter_id="SH-U-2",
            message_id="SH-M-2",
        )
    )
    recs.append(
        _rec(
            "SCENH-QUOTED",
            store_id="CH-EXP1",
            ts=t0 + timedelta(days=27, hours=8),
            channel=SourceChannel.ONLINE_REVIEW,
            text="Shop claimed no allergen risk, but biscuit pack had peanuts inside",
            issue="Food_Safety_Allergen",
            sev="LOW",
            act_prob=0.92,
            reporter_id="SH-U-3",
            message_id="SH-M-3",
        )
    )

    res = run_level1_pipeline(recs, stores, cfg, model_bundle=stub, output_dir=tmp_dir)
    norms = normalize_batch(recs)
    ws = _workspace_from_pipeline_result(
        mode="demo",
        is_synthetic_demo=True,
        raw_records=recs,
        norm_records=norms,
        stores=stores,
        exposure_weights=compute_store_exposure_weights(stores, cfg.exposure),
        res=res,
        cfg=cfg,
        validation_warnings=[],
        data_source_label="SYNTHETIC_DEV_ONLY Incident Challenge",
    )
    fv = apply_filters(ws, FilterCriteria())

    esc_by_key = {(e.store_id, e.issue_type): e for e in res["escalations"] if not e.policy_flag}
    pol_by_rec = {e.supporting_record_ids[0]: e for e in res["escalations"] if e.policy_flag}
    alert_by_rec = {p.record_id: p for p in res["policy_alerts"]}
    dedup_by_rec = {d.record_id: d for d in res["dedup_results"]}
    ev_rows = {r["record_id"]: r for r in build_issue_evidence_rows(ws, fv)}
    brief_by_esc = {r["escalation_id"]: r for r in build_weekly_action_brief_rows(ws, fv)}

    scen_a = esc_by_key.get(("CH-STD2", "Cold_Chain_Failure"))
    scen_b = esc_by_key.get(("CH-EXP1", "Stock_Availability_Mismatch"))
    scen_c = esc_by_key.get(("CH-STD1", "App_Digital_Ordering"))
    scen_d = esc_by_key.get(("CH-FLAG", "Delivery_Packaging_Damage"))
    scen_e = pol_by_rec.get("SCENE-WIRE")
    scen_f = esc_by_key.get(("CH-FLAG", "Pricing_Promotion_Error"))

    checks = {
        "scenario_a_sudden_burst": bool(
            scen_a is not None
            and scen_a.disposition == Disposition.OPERATIONAL_ESCALATION
            and scen_a.owning_function == "Supply Chain"
            and len(scen_a.supporting_record_ids) == 6
        ),
        "scenario_b_gradual_cusum": bool(
            scen_b is not None
            and scen_b.disposition == Disposition.OPERATIONAL_ESCALATION
            and scen_b.owning_function == "Supply Chain"
            and scen_b.statistical_evidence.get("cusum_max_stat", 0.0) > 2.0
        ),
        "scenario_c_multichannel": bool(
            scen_c is not None
            and scen_c.disposition == Disposition.OPERATIONAL_ESCALATION
            and len(scen_c.supporting_record_ids) == 4
            and dedup_by_rec["SCENC-COPY"].dedup_status == DedupStatus.CROSS_CHANNEL_COPY
            and dedup_by_rec["SCENC-COPY"].eligible_for_counting is False
            and dedup_by_rec["SCENC-COPY"].canonical_record_id == "SCENC-0"
        ),
        "scenario_d_isolated_review_not_escalated": bool(
            scen_d is not None and scen_d.disposition == Disposition.WATCHLIST
        ),
        "scenario_e_policy_vol1_override": bool(
            scen_e is not None
            and scen_e.disposition == Disposition.HIGH_SAFETY_REVIEW
            and scen_e.verification_status == VerificationStatus.UNVERIFIED
            and scen_e.owning_function == "Store Ops"
            and scen_e.pred_issue == "Stock_Availability_Mismatch"
        ),
        "scenario_f_large_store_no_false_positive": bool(
            scen_f is not None and scen_f.disposition != Disposition.OPERATIONAL_ESCALATION
        ),
        "scenario_g_duplicate_inflation_semantics": bool(
            ev_rows["SCENG-CAND-0"]["confirmed_independent_corroboration"] is True
            and ev_rows["SCENG-CAND-1"]["volume_eligible"] is True
            and ev_rows["SCENG-CAND-1"]["confirmed_independent_corroboration"] is False
            and ev_rows["SCENG-SAME-1"]["volume_eligible"] is False
            and dedup_by_rec["SCENG-SAME-1"].dedup_status == DedupStatus.CONFIRMED_DUPLICATE
        ),
        "scenario_h_policy_context": bool(
            alert_by_rec["SCENH-NEG"].policy_flag is False
            and alert_by_rec["SCENH-NEG"].negation_suppressed is True
            and alert_by_rec["SCENH-HYPO"].policy_flag is False
            and alert_by_rec["SCENH-QUOTED"].policy_flag is True
            and alert_by_rec["SCENH-QUOTED"].is_quoted_or_denial is True
        ),
    }

    return {
        "provenance_tag": CHALLENGE_TAG,
        "checks": checks,
        "all_passed": all(checks.values()),
        "details": {
            "A_sudden": {
                "disposition": scen_a.disposition.value if scen_a else None,
                "owner": scen_a.owning_function if scen_a else None,
                "q_by": scen_a.statistical_evidence.get("by_adjusted_q") if scen_a else None,
                "cusum_max": scen_a.statistical_evidence.get("cusum_max_stat") if scen_a else None,
            },
            "B_gradual": {
                "disposition": scen_b.disposition.value if scen_b else None,
                "owner": scen_b.owning_function if scen_b else None,
                "q_by": scen_b.statistical_evidence.get("by_adjusted_q") if scen_b else None,
                "cusum_max": scen_b.statistical_evidence.get("cusum_max_stat") if scen_b else None,
            },
            "C_multichannel": {
                "disposition": scen_c.disposition.value if scen_c else None,
                "counted_ids": scen_c.supporting_record_ids if scen_c else [],
                "copy_status": dedup_by_rec["SCENC-COPY"].dedup_status.value,
                "brief_origin": brief_by_esc[scen_c.escalation_id]["signal_origin"] if scen_c else None,
            },
            "D_isolated": {"disposition": scen_d.disposition.value if scen_d else None},
            "E_safety_vol1": {
                "disposition": scen_e.disposition.value if scen_e else None,
                "verification": scen_e.verification_status.value if scen_e else None,
                "owner": scen_e.owning_function if scen_e else None,
                "preserved_pred_issue": scen_e.pred_issue if scen_e else None,
            },
            "F_store_size": {"flagship_disposition": scen_f.disposition.value if scen_f else None},
            "G_duplicates": {
                "cand1_volume_eligible": ev_rows["SCENG-CAND-1"]["volume_eligible"],
                "cand1_confirmed_indep": ev_rows["SCENG-CAND-1"]["confirmed_independent_corroboration"],
                "same1_dedup_status": dedup_by_rec["SCENG-SAME-1"].dedup_status.value,
            },
            "H_context": {
                "negated_triggered": alert_by_rec["SCENH-NEG"].policy_flag,
                "hypo_triggered": alert_by_rec["SCENH-HYPO"].policy_flag,
                "quoted_denial_triggered": alert_by_rec["SCENH-QUOTED"].policy_flag,
            },
        },
    }


def run_stochastic_statistical_benchmark(
    *,
    n_seeds: int = 20,
    n_stores: int = 8,
    n_categories: int = 5,
    n_mc: int = 400,
    seed: int = 42,
    cfg: EngineConfig | None = None,
) -> dict[str, Any]:
    """Evaluate statistical detection power, FWER, FDR, precision/recall, and delay over stochastic seeds.

    IMPORTANT: Evaluates Stage 5 statistical anomaly detection cleanly against known injected
    Gamma-Poisson burst and CUSUM-ramp count signals (distinct from ML text classification accuracy).
    """
    cfg = cfg or load_configs("configs")
    cat_ids = [f"Stat_Cat_{i:02d}" for i in range(1, n_categories + 1)]
    stores = [
        StoreMasterRecord(
            store_id=f"ST-{i:02d}",
            region="West" if i <= n_stores // 2 else "South",
            store_size=500.0 if i % 4 == 1 else (3000.0 if i % 2 == 0 else 8500.0),
        )
        for i in range(1, n_stores + 1)
    ]
    stores_by_id = {s.store_id: s for s in stores}
    exposure_weights = compute_store_exposure_weights(stores, cfg.exposure)

    t_start = datetime(2026, 11, 1, 0, 0)
    hist_days = 14
    guard_days = 3
    horizon_days = 14
    horizon_start = t_start + timedelta(days=hist_days + guard_days)
    history_end_excl = horizon_start - timedelta(days=guard_days)

    all_dates = [t_start.date() + timedelta(days=d) for d in range(hist_days + guard_days + horizon_days)]
    hist_dates = all_dates[:hist_days]
    horizon_dates = all_dates[hist_days + guard_days :]
    wf = {w: 1.0 for w in range(7)}

    window_sizes = list(cfg.stats.get("detectors", {}).get("burst", {}).get("rolling_window_days", [2, 3]))
    kappa = float(cfg.stats.get("detectors", {}).get("cusum", {}).get("shift_multiplier_kappa", 3.5))
    min_mu0 = float(cfg.stats.get("detectors", {}).get("cusum", {}).get("min_mu0", 0.005))
    fdr_alpha = float(cfg.stats.get("multiple_testing", {}).get("fdr_alpha", 0.05))
    med_q = float(cfg.stats.get("escalation_gates", {}).get("medium_q_threshold", 0.15))

    active_pairs = [(s.store_id, c) for s in stores for c in cat_ids]
    n_hypotheses = len(active_pairs)

    injected_total = 0
    injected_detected = 0
    null_total = 0
    null_false_positives = 0
    trials_with_false_positive = 0
    fdr_values: list[float] = []
    delays_days: list[float] = []
    missed_records: list[dict[str, Any]] = []

    for trial_i in range(n_seeds):
        rng = np.random.default_rng(seed + trial_i * 97)
        daily_counts: dict[tuple[str, str], dict[Any, int]] = {}
        for sid, iss in active_pairs:
            w_s = exposure_weights[sid]
            lam = float(rng.gamma(shape=1.2, scale=1.0 / 8.0))
            daily_counts[(sid, iss)] = {d: int(rng.poisson(lam * w_s)) for d in all_dates}

        # Inject 2 distinct ground-truth incidents per seed:
        # 1) Sudden 2-day burst in express store on day index 11..12 of horizon
        # 2) Gradual 6-day CUSUM drift in standard store starting horizon day index 7
        burst_pair = (stores[0].store_id, cat_ids[0])
        gradual_pair = (stores[1].store_id, cat_ids[min(1, n_categories - 1)])
        injected_onsets = {
            burst_pair: {"type": "sudden_burst", "onset_idx": 11},
            gradual_pair: {"type": "gradual_cusum", "onset_idx": 7},
        }
        burst_w = max(exposure_weights[burst_pair[0]], 0.25)
        for off, extra in ((11, max(4, int(round(5 * burst_w)))), (12, max(4, int(round(6 * burst_w))))):
            daily_counts[burst_pair][horizon_dates[off]] += extra

        grad_w = max(exposure_weights[gradual_pair[0]], 0.4)
        for idx_d, add_base in enumerate([1, 1, 2, 2, 3, 4, 4]):
            daily_counts[gradual_pair][horizon_dates[7 + idx_d]] += max(1, int(round(add_base * grad_w)))

        hist_exp = {s.store_id: exposure_weights[s.store_id] * len(hist_dates) for s in stores}
        hist_stats = {
            pair: (float(sum(daily_counts[pair][d] for d in hist_dates)), hist_exp[pair[0]]) for pair in active_pairs
        }
        priors = estimate_empirical_bayes_priors(hist_stats, stores_by_id)

        posteriors: dict[tuple[str, str], Any] = {}
        p_combs: list[float] = []
        for idx_p, pair in enumerate(active_pairs):
            sid, iss = pair
            post = build_gamma_posterior(
                store=stores_by_id[sid],
                issue_type=iss,
                history_start=t_start,
                history_end_exclusive=history_end_excl,
                daily_counts=daily_counts[pair],
                exposure_weights=exposure_weights,
                weekday_factors=wf,
                priors=priors,
                exposure_cfg=cfg.exposure,
                stats_cfg=cfg.stats,
            )
            posteriors[pair] = post
            h_cnts = [daily_counts[pair][d] for d in horizon_dates]
            h_rates = [expected_daily_rate(post, d, wf) for d in horizon_dates]
            _, _, cusum_max = compute_poisson_cusum_series(
                h_cnts, h_rates, shift_multiplier_kappa=kappa, min_mu0=min_mu0
            )
            min_bp, _, _, _ = rolling_window_burst_series(horizon_dates, h_cnts, post, wf, window_sizes)
            det = calibrate_horizon_pvalues_with_details(
                observed_cusum_max=cusum_max,
                observed_min_burst_p=min_bp,
                posterior=post,
                horizon_dates=horizon_dates,
                weekday_factors=wf,
                window_sizes=window_sizes,
                shift_multiplier_kappa=kappa,
                min_mu0=min_mu0,
                n_simulations=n_mc,
                seed=seed + trial_i * 1000 + idx_p,
                n_hypotheses=n_hypotheses,
                fdr_alpha=fdr_alpha,
            )
            p_combs.append(combine_dependent_pvalues(float(det["p_cusum"]), float(det["p_burst_horizon"])))

        q_vals = apply_by_fdr(p_combs)
        false_disc_this_trial = 0
        total_disc_this_trial = 0
        for pair, qv in zip(active_pairs, q_vals):
            total_cnt = sum(daily_counts[pair][d] for d in horizon_dates)
            rejected = (qv <= med_q) and (total_cnt >= 2)
            if rejected:
                total_disc_this_trial += 1
            if pair in injected_onsets:
                injected_total += 1
                if rejected:
                    injected_detected += 1
                    # Approximate first crossing day of local S_t >= 2.0 or rolling burst <= 0.01 after onset
                    onset = injected_onsets[pair]["onset_idx"]
                    post = posteriors[pair]
                    h_cnts = [daily_counts[pair][d] for d in horizon_dates]
                    h_rates = [expected_daily_rate(post, d, wf) for d in horizon_dates]
                    _, s_series, _ = compute_poisson_cusum_series(
                        h_cnts, h_rates, shift_multiplier_kappa=kappa, min_mu0=min_mu0
                    )
                    cross_day = next(
                        (di for di in range(onset, len(horizon_dates)) if s_series[di] >= 1.5), len(horizon_dates) - 1
                    )
                    delays_days.append(float(cross_day - onset))
                else:
                    missed_records.append(
                        {
                            "seed": trial_i,
                            "pair": list(pair),
                            "type": injected_onsets[pair]["type"],
                            "by_q": round(qv, 5),
                        }
                    )
            else:
                null_total += 1
                if rejected:
                    null_false_positives += 1
                    false_disc_this_trial += 1

        if false_disc_this_trial > 0:
            trials_with_false_positive += 1
        fdr_values.append(false_disc_this_trial / max(total_disc_this_trial, 1))

    tp = injected_detected
    fp = null_false_positives
    fn = injected_total - injected_detected
    precision = tp / max(tp + fp, 1)
    recall = tp / max(tp + fn, 1)

    return {
        "provenance_tag": CHALLENGE_TAG,
        "scope_note": (
            "Controlled Gamma-Poisson synthetic statistical evaluation ONLY; "
            "NOT classifier accuracy and NOT hidden Round 2 RT-05 organiser performance."
        ),
        "n_seeds": n_seeds,
        "n_hypotheses_per_seed": n_hypotheses,
        "total_injected_incidents": injected_total,
        "detected_incidents": injected_detected,
        "missed_incidents_count": len(missed_records),
        "missed_incidents": missed_records[:20],
        "detection_rate": round(injected_detected / max(injected_total, 1), 4),
        "recall": round(recall, 4),
        "precision": round(precision, 4),
        "total_null_hypotheses": null_total,
        "null_false_positives": null_false_positives,
        "false_positive_rate": round(null_false_positives / max(null_total, 1), 5),
        "per_hypothesis_false_alert_rate": round(null_false_positives / max(null_total, 1), 5),
        "empirical_fwer": round(trials_with_false_positive / max(n_seeds, 1), 4),
        "empirical_fdr": round(float(np.mean(fdr_values)), 4),
        "mean_detection_delay_days": round(float(np.mean(delays_days)), 2) if delays_days else None,
        "median_detection_delay_days": round(float(np.median(delays_days)), 2) if delays_days else None,
    }
