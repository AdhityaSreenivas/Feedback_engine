"""Hardening regression tests for disk formats, LightGBM, WeakRuleRegistry, guards, and disabled stubs."""

from datetime import datetime, timedelta
from types import SimpleNamespace

import polars as pl
import pytest

from feedback_engine.annotation import WeakRuleRegistry
from feedback_engine.anomaly import (
    GammaPosterior,
    apply_by_fdr,
    calibrate_horizon_pvalues_monte_carlo,
    calibrate_horizon_pvalues_with_details,
    combine_dependent_pvalues,
    compute_adaptive_mc_budget,
    compute_poisson_cusum_series,
    compute_store_exposure_weights,
    expected_daily_rate,
    rolling_window_burst_series,
    simulate_in_control_false_alarm_rate,
)
from feedback_engine.config import EngineConfig, load_configs
from feedback_engine.contracts import DedupStatus, RawRecord, SeverityLevel, SourceChannel, StoreMasterRecord
from feedback_engine.dedup import deduplicate_exact
from feedback_engine.dedup.association import associate_incidents_level3
from feedback_engine.evaluation import build_leakage_free_splits, evaluate_classifier_metrics, run_level1_pipeline
from feedback_engine.evaluation.dev_fixtures import build_synthetic_dev_fixture
from feedback_engine.features.muril_encoder import encode_with_frozen_muril
from feedback_engine.ingestion import read_tabular_file, validate_raw_records
from feedback_engine.models import run_level1_inference, train_level1_baseline
from feedback_engine.normalisation import normalize_batch


def test_csv_parquet_and_ndjson_disk_loading(tmp_path):
    rows = [
        {
            "record_id": "DISK-1",
            "source_channel": "online_review",
            "store_id": "S-01",
            "timestamp": "2026-11-10T09:30:00",
            "raw_text": "  Freezer #2 warm  ",
        },
        {
            "record_id": "DISK-2",
            "source_channel": "app_rating",
            "store_id": "S-02",
            "timestamp": "2026-11-10T10:15:00",
            "raw_text": "UPI hang",
        },
    ]
    df = pl.DataFrame(rows)

    csv_path = tmp_path / "sample.csv"
    pq_path = tmp_path / "sample.parquet"
    ndjson_path = tmp_path / "sample.jsonl"
    bad_path = tmp_path / "sample.txt"

    df.write_csv(csv_path)
    df.write_parquet(pq_path)
    df.write_ndjson(ndjson_path)
    bad_path.write_text("bad", encoding="utf-8")

    for p in [csv_path, pq_path, ndjson_path]:
        loaded = read_tabular_file(p)
        validated = validate_raw_records(loaded)
        assert len(validated) == 2
        assert validated[0].raw_text == "  Freezer #2 warm  "

    with pytest.raises(FileNotFoundError):
        read_tabular_file(tmp_path / "missing.csv")
    with pytest.raises(ValueError, match="Unsupported file format"):
        read_tabular_file(bad_path)


def test_lightgbm_classifier_training_and_inference():
    cfg = load_configs("configs")
    lgb_model_cfg = {
        **cfg.model,
        "level1_baseline": {
            **cfg.model["level1_baseline"],
            "classifier_type": "lightgbm",
            "lightgbm": {
                "n_estimators": 25,
                "learning_rate": 0.1,
                "num_leaves": 7,
                "class_weight": "balanced",
            },
        },
    }
    stores, raw_records, labels = build_synthetic_dev_fixture(seed=42)
    lbl_map = {x["record_id"]: x for x in labels}
    norm_records = normalize_batch(raw_records)

    bundle = train_level1_baseline(
        norm_records=norm_records,
        raw_records=raw_records,
        issue_labels=[lbl_map[r.record_id]["issue_type"] for r in raw_records],
        severity_labels=[lbl_map[r.record_id]["severity"] for r in raw_records],
        actionable_labels=[lbl_map[r.record_id]["actionable"] for r in raw_records],
        taxonomy_cfg=cfg.taxonomy,
        model_cfg=lgb_model_cfg,
    )
    preds, telemetry = run_level1_inference(bundle, norm_records, raw_records)
    assert len(preds) == len(raw_records)
    assert telemetry["records_per_second"] > 0
    assert all(p.feature_provenance.endswith("lightgbm") for p in preds)
    assert all(0.0 <= p.actionability_prob <= 1.0 for p in preds)


def test_weak_rule_registry_apply():
    reg = WeakRuleRegistry()
    reg.register("cold_chain", lambda t: "Cold_Chain_Failure" if "freezer" in t.lower() else None)
    reg.register("billing", lambda t: "Billing_POS_Failure" if "upi" in t.lower() else None)

    votes = reg.apply(["Freezer warm", "UPI hang", "Nice store"])
    assert votes[0] == {"cold_chain": "Cold_Chain_Failure", "billing": None}
    assert votes[1] == {"cold_chain": None, "billing": "Billing_POS_Failure"}
    assert votes[2] == {"cold_chain": None, "billing": None}


def test_empty_input_and_invalid_configuration_cases(tmp_path):
    cfg = load_configs("configs")

    with pytest.raises(FileNotFoundError):
        load_configs(tmp_path / "no_such_configs")

    bad_cfg_dir = tmp_path / "bad_configs"
    bad_cfg_dir.mkdir()
    for name in [
        "taxonomy.yaml",
        "department_routing.yaml",
        "safety_lexicons.yaml",
        "exposure.yaml",
        "model.yaml",
        "stats.yaml",
        "eval.yaml",
    ]:
        (bad_cfg_dir / name).write_text("- not_a_mapping\n", encoding="utf-8")
    with pytest.raises(ValueError, match="YAML mapping"):
        load_configs(bad_cfg_dir)

    with pytest.raises(ValueError, match="cannot be empty"):
        compute_store_exposure_weights([], cfg.exposure)

    with pytest.raises(ValueError, match="must be non-empty"):
        run_level1_pipeline([], [], cfg)

    with pytest.raises(ValueError, match="empty prediction list"):
        evaluate_classifier_metrics([], [], [], [])

    with pytest.raises(ValueError, match="shift_multiplier_kappa"):
        compute_poisson_cusum_series([1, 0], [0.2, 0.2], shift_multiplier_kappa=1.0)

    with pytest.raises(ValueError, match="equal length"):
        compute_poisson_cusum_series([1], [0.2, 0.2], shift_multiplier_kappa=3.5)

    post = GammaPosterior("S1", "West", "Cold_Chain_Failure", 1.0, 10.0, 1.0, False, "test", 10)
    with pytest.raises(ValueError, match="n_simulations"):
        calibrate_horizon_pvalues_monte_carlo(
            1.0, 0.5, post, [datetime(2026, 11, 1).date()], {d: 1.0 for d in range(7)}, [2], n_simulations=0
        )


def test_confirmed_cross_channel_copy_via_source_id_and_ingestion_provenance():
    t0 = datetime(2026, 11, 10, 10, 0)
    r_orig = RawRecord(
        record_id="REC-ORIG",
        source_record_id="TICKET-777",
        source_channel=SourceChannel.CALL_TRANSCRIPT,
        store_id="S-01",
        timestamp=t0,
        raw_text="Freezer 2 warm",
        reporter_id="CUST-ORIGINAL",
        message_id="MSG-ORIG-1",
        ingestion_provenance="batch_a",
    )
    # Same source_record_id + ingestion_provenance (with distinct message_id) -> confirmed ingestion duplicate
    r_ing_dup = RawRecord(
        record_id="REC-ING-DUP",
        source_record_id="TICKET-777",
        source_channel=SourceChannel.CALL_TRANSCRIPT,
        store_id="S-01",
        timestamp=t0 + timedelta(minutes=2),
        raw_text="Freezer 2 warm",
        reporter_id="CUST-ORIGINAL",
        message_id="MSG-REINGEST-1",
        ingestion_provenance="batch_a",
    )
    # Different channel explicitly referencing source_record_id in copy_provenance_id
    r_cc_copy = RawRecord(
        record_id="REC-WA-COPY",
        source_channel=SourceChannel.STAFF_WHATSAPP,
        store_id="S-01",
        timestamp=t0 + timedelta(minutes=15),
        raw_text="Copied from call log: Freezer 2 warm",
        copy_provenance_id="TICKET-777",
    )
    # Independent identical complaint on same channel by different reporter & ticket
    r_indep = RawRecord(
        record_id="REC-INDEP",
        source_record_id="TICKET-888",
        source_channel=SourceChannel.CALL_TRANSCRIPT,
        store_id="S-01",
        timestamp=t0 + timedelta(minutes=20),
        raw_text="Freezer 2 warm",
        reporter_id="CUST-DIFFERENT",
        message_id="MSG-UNIQUE-2",
    )
    # Independent identical complaint distinguished solely by distinct message_id (reporter_id=None)
    r_msg1 = RawRecord(
        record_id="REC-MSG-A",
        source_channel=SourceChannel.APP_RATING,
        store_id="S-02",
        timestamp=t0,
        raw_text="UPI slow",
        message_id="APP-M1",
    )
    r_msg2 = RawRecord(
        record_id="REC-MSG-B",
        source_channel=SourceChannel.APP_RATING,
        store_id="S-02",
        timestamp=t0 + timedelta(minutes=10),
        raw_text="UPI slow",
        message_id="APP-M2",
    )

    recs = [r_orig, r_ing_dup, r_cc_copy, r_indep, r_msg1, r_msg2]
    res = {x.record_id: x for x in deduplicate_exact(recs, normalize_batch(recs))}

    assert res["REC-ORIG"].eligible_for_counting is True
    assert res["REC-ING-DUP"].dedup_status == DedupStatus.CONFIRMED_DUPLICATE
    assert res["REC-ING-DUP"].eligible_for_counting is False
    assert res["REC-WA-COPY"].dedup_status == DedupStatus.CROSS_CHANNEL_COPY
    assert res["REC-WA-COPY"].canonical_record_id == "REC-ORIG"
    assert res["REC-WA-COPY"].eligible_for_counting is False
    assert res["REC-INDEP"].dedup_status == DedupStatus.INDEPENDENT_IDENTICAL
    assert res["REC-INDEP"].eligible_for_counting is True
    assert res["REC-MSG-B"].dedup_status == DedupStatus.INDEPENDENT_IDENTICAL
    assert res["REC-MSG-B"].eligible_for_counting is True


def test_optional_level2_and_level3_stubs_explicitly_disabled():
    with pytest.raises(RuntimeError, match="Level 2"):
        encode_with_frozen_muril(["test"])
    with pytest.raises(RuntimeError, match="Level 3"):
        associate_incidents_level3([], enabled=False)


def test_adaptive_mc_scales_with_large_families_and_detects_gradual_cusum():
    for m in [20, 100, 300, 750]:
        budget = compute_adaptive_mc_budget(n_hypotheses=m, fdr_alpha=0.05, base_simulations=400, safety_multiplier=2)
        assert budget["min_attainable_q_by"] <= 0.05

    wf = {d: 1.0 for d in range(7)}
    h_dates = [datetime(2026, 11, 1).date() + timedelta(days=i) for i in range(14)]
    post = GammaPosterior("ST-G", "West", "Cold_Chain_Failure", 2.7, 90.0, 1.0, False, "posterior", 90)
    hc_grad = [0] * 4 + [1] * 10
    hr = [expected_daily_rate(post, d, wf) for d in h_dates]
    _, _, cm = compute_poisson_cusum_series(hc_grad, hr, shift_multiplier_kappa=3.5)
    mbp, _, _, _ = rolling_window_burst_series(h_dates, hc_grad, post, wf, [2, 3])

    for m in [300, 750]:
        det = calibrate_horizon_pvalues_with_details(
            cm, mbp, post, h_dates, wf, [2, 3], n_simulations=400, seed=42, n_hypotheses=m, fdr_alpha=0.05
        )
        q_comb = apply_by_fdr([combine_dependent_pvalues(det["p_cusum"], det["p_burst_horizon"])] + [0.5] * (m - 1))[0]
        assert q_comb <= 0.05
        assert det["cusum_sims_used"] > 400

    # Non-tail null exits via Besag-Clifford within Stage 1 (400 sims) instead of burning full budget
    det_null = calibrate_horizon_pvalues_with_details(
        0.5, 0.8, post, h_dates, wf, [2, 3], n_simulations=400, seed=42, n_hypotheses=750, fdr_alpha=0.05
    )
    assert det_null["cusum_sims_used"] == 400
    assert det_null["besag_clifford_stopped"] is True


def test_chronological_platt_calibration_default_and_separation():
    cfg = load_configs("configs")
    assert cfg.model["level1_baseline"]["calibration"]["preferred_method"] == "sigmoid"
    assert cfg.model["level1_baseline"]["calibration"]["allow_isotonic"] is False

    stores, raw_records, labels = build_synthetic_dev_fixture(seed=42)
    lbl_map = {x["record_id"]: x for x in labels}
    norms = normalize_batch(raw_records)
    dedups = deduplicate_exact(raw_records, norms)
    splits = build_leakage_free_splits(raw_records, dedups, stores, seed=42)

    norm_by_id = {n.record_id: n for n in norms}
    train_raw = [r for r in raw_records if r.record_id in set(splits.chrono_train_ids)]
    bundle = train_level1_baseline(
        [norm_by_id[r.record_id] for r in train_raw],
        train_raw,
        [lbl_map[r.record_id]["issue_type"] for r in train_raw],
        [lbl_map[r.record_id]["severity"] for r in train_raw],
        [lbl_map[r.record_id]["actionable"] for r in train_raw],
        cfg.taxonomy,
        cfg.model,
        heldout_store_ids=splits.heldout_store_ids,
    )
    assert "chronological_sigmoid" in bundle.calibration_notes["action_head"]
    assert bundle.chronological_split_info["max_base_ts"] <= bundle.chronological_split_info["min_cal_ts"]

    val_raw = [r for r in raw_records if r.record_id in set(splits.chrono_val_ids)]
    preds, _ = run_level1_inference(bundle, [norm_by_id[r.record_id] for r in val_raw], val_raw)
    metrics = evaluate_classifier_metrics(
        preds,
        [lbl_map[r.record_id]["issue_type"] for r in val_raw],
        [SeverityLevel(lbl_map[r.record_id]["severity"]) for r in val_raw],
        [lbl_map[r.record_id]["actionable"] for r in val_raw],
    )
    assert "actionability_brier" in metrics and "actionability_ece" in metrics
    assert 0.0 <= metrics["actionability_brier"] <= 1.0


def test_simulate_in_control_reports_distinct_fdr_fwer_and_per_hypothesis_rates():
    post = GammaPosterior("S1", "West", "Cold_Chain_Failure", 1.5, 15.0, 0.5, False, "posterior", 30)
    post2 = GammaPosterior("S2", "West", "Billing_POS_Failure", 1.5, 15.0, 0.5, False, "posterior", 30)
    wf = {d: 1.0 for d in range(7)}
    h_dates = [datetime(2026, 11, 10).date() + timedelta(days=i) for i in range(10)]
    rep = simulate_in_control_false_alarm_rate(
        [post, post2], h_dates, wf, [2, 3], n_outer_trials=12, n_inner_mc=100, fdr_alpha=0.05, seed=42
    )
    assert rep["total_hypotheses_evaluated"] == 24.0
    assert rep["empirical_fdr"] == rep["empirical_family_wise_error_rate"]
    assert rep["per_hypothesis_false_alert_rate"] <= rep["empirical_fdr"] + 1e-12


def test_multiple_testing_family_complete_and_unmapped_category_rejected(tmp_path):
    base_cfg = load_configs("configs")
    tax_30 = {
        **base_cfg.taxonomy,
        "issue_types": [
            {"id": f"Issue_Cat_{i:02d}", "description": f"Cat {i}", "default_severity_prior": "MEDIUM"}
            for i in range(1, 31)
        ],
    }
    stats_fast = {
        **base_cfg.stats,
        "multiple_testing": {**base_cfg.stats["multiple_testing"], "monte_carlo_null_simulations": 40},
    }
    cfg30 = EngineConfig(
        root_dir=base_cfg.root_dir,
        taxonomy=tax_30,
        department_routing=base_cfg.department_routing,
        safety_lexicons=base_cfg.safety_lexicons,
        exposure=base_cfg.exposure,
        model=base_cfg.model,
        stats=stats_fast,
        eval=base_cfg.eval,
    )
    stores = [
        StoreMasterRecord(store_id=f"ST-{i:02d}", region="West" if i <= 5 else "South", store_size=1000.0 + i * 200.0)
        for i in range(1, 11)
    ]

    # Deterministic mock classifier bundle predicting configured categories on ST-01..ST-05 only
    # (leaving most store-category pairs with zero observations)
    class _FixedCatBundle:
        def __init__(self, classes):
            self.issue_head = SimpleNamespace(classes_=classes)
            self._mapping = {}

        def predict(self, norm_records, raw_records, actionability_threshold=0.65, heldout_store_ids=None):
            from feedback_engine.contracts import PredictionOutput

            held = heldout_store_ids or set()
            outs = []
            for r in raw_records:
                iss = r.metadata["cat"]
                outs.append(
                    PredictionOutput(
                        record_id=r.record_id,
                        pred_issue=iss,
                        issue_confidence=0.95,
                        pred_severity=SeverityLevel.MEDIUM,
                        severity_confidence=0.90,
                        actionability_prob=0.90,
                        pred_actionable=True,
                        model_version="fixed-test-v1",
                        is_heldout_store_warmup=(r.store_id in held),
                    )
                )
            return outs

    bundle30 = _FixedCatBundle([f"Issue_Cat_{i:02d}" for i in range(1, 31)])
    t0 = datetime(2026, 11, 1, 10, 0)
    recs_base = [
        RawRecord(
            record_id=f"H-{i}",
            source_channel=SourceChannel.APP_RATING,
            store_id="ST-01" if i <= 15 else "ST-02",
            timestamp=t0 + timedelta(days=i % 10),
            raw_text="fault reported",
            metadata={"cat": f"Issue_Cat_{i:02d}"},
        )
        for i in range(1, 31)
    ]
    res_a = run_level1_pipeline(recs_base, stores, cfg30, model_bundle=bundle30, output_dir=tmp_path / "run_a")
    assert res_a["n_anomaly_hypotheses"] == 300

    # Adding current-period observations to previously empty pairs leaves family size invariant at 300
    extra_cur = [
        RawRecord(
            record_id=f"CUR-{k}",
            source_channel=SourceChannel.ONLINE_REVIEW,
            store_id=f"ST-{6 + (k % 5):02d}",
            timestamp=t0 + timedelta(days=25, hours=k),
            raw_text="new current period fault",
            metadata={"cat": f"Issue_Cat_{11 + k:02d}"},
        )
        for k in range(12)
    ]
    res_b = run_level1_pipeline(
        recs_base + extra_cur, stores, cfg30, model_bundle=bundle30, output_dir=tmp_path / "run_b"
    )
    assert res_b["n_anomaly_hypotheses"] == 300
    assert {("ST-09", "Issue_Cat_29")} <= {(s.store_id, s.issue_type) for s in res_b["anomaly_signals"]}

    # Model predicting categories outside runtime taxonomy.yaml must fail explicitly
    bad_bundle = _FixedCatBundle(["Unmapped_Category_X"])
    with pytest.raises(ValueError, match="missing from configured taxonomy"):
        run_level1_pipeline(recs_base, stores, cfg30, model_bundle=bad_bundle, output_dir=tmp_path / "run_bad")
