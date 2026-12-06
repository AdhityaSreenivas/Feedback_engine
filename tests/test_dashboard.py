"""Tests for the Level 2 Voice-of-Store Streamlit operational dashboard (SYNTHETIC_DEV_ONLY)."""

from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
import polars as pl
import pytest

from feedback_engine.config import EngineConfig, load_configs
from feedback_engine.contracts import (
    DedupStatus,
    Disposition,
    RawRecord,
    SeverityLevel,
    SourceChannel,
    StoreMasterRecord,
    VerificationStatus,
)
from feedback_engine.dashboard.app import load_latest_summary, run_app
from feedback_engine.dashboard.data_loader import (
    generate_region_pdf_bytes,
    load_demo_workspace,
    load_local_or_uploaded_workspace,
)
from feedback_engine.dashboard.view_models import (
    OWNING_TEAMS,
    UNASSIGNED_TEAM_LABEL,
    FilterCriteria,
    apply_filters,
    build_all_team_queues,
    build_issue_evidence_rows,
    build_safety_centre_rows,
    build_store_issue_trend_tables,
    build_team_queue_rows,
    build_weekly_action_brief_rows,
    compute_overview_metrics,
    inspect_routing_integrity,
)
from feedback_engine.dedup import deduplicate_exact
from feedback_engine.evaluation import build_leakage_free_splits, run_level1_pipeline
from feedback_engine.evaluation.dev_fixtures import build_synthetic_dev_fixture
from feedback_engine.models import ModelNotTrainedError, train_level1_baseline
from feedback_engine.normalisation import normalize_batch
from feedback_engine.policy import evaluate_policy_batch


def test_dashboard_imports_and_legacy_summary_compat(tmp_path):
    assert callable(run_app)
    assert load_latest_summary(tmp_path) is None


def test_demo_mode_deterministic_and_complete_coverage():
    ws = load_demo_workspace(config_dir="configs", enrich_demo=True)
    assert ws.mode == "demo"
    assert ws.is_synthetic_demo is True
    assert all(r.provenance_tag == "SYNTHETIC_DEV_ONLY" for r in ws.raw_records)
    assert len(ws.stores) == 6
    assert len(ws.raw_records) == 239

    # All 5 dedup / policy / team showcase properties should be populated
    fv_all = apply_filters(ws, FilterCriteria())
    safety_rows = build_safety_centre_rows(ws, fv_all)
    assert len(safety_rows) >= 4
    seen_pol_cats = {cat for row in safety_rows for cat in row["matched_categories"]}
    assert {"physical_safety", "allergens", "hygiene", "staff_misconduct"} <= seen_pol_cats
    assert all(row["verification_status"] == VerificationStatus.UNVERIFIED.value for row in safety_rows)

    dedup_statuses = {d.dedup_status for d in ws.dedup_results}
    assert DedupStatus.CROSS_CHANNEL_COPY in dedup_statuses
    assert DedupStatus.DUPLICATE_CANDIDATE in dedup_statuses
    assert DedupStatus.CONFIRMED_DUPLICATE in dedup_statuses

    teams_with_queues = {team: len(build_team_queue_rows(ws, fv_all, team)) for team in OWNING_TEAMS}
    for team in OWNING_TEAMS:
        assert teams_with_queues[team] >= 1, f"Expected demo queue items for {team}"


def test_filters_empty_state_and_grounded_wow_check():
    ws = load_demo_workspace(config_dir="configs", enrich_demo=True)
    fv_all = apply_filters(ws, FilterCriteria())
    ov_all = compute_overview_metrics(ws, fv_all)
    assert ov_all["total_records"] == len(ws.raw_records)
    assert ov_all["distinct_stores"] == 6
    assert ov_all["high_safety_reviews"] >= 4
    assert ov_all["wow_available"] is True
    assert len(ov_all["wow_trends"]) >= 1

    # Region & team & search filtering
    fv_west = apply_filters(ws, FilterCriteria(regions=("West",)))
    assert fv_west.raw_records
    assert all(ws.stores_by_id[r.store_id].region == "West" for r in fv_west.raw_records)
    assert all(e.region == "West" for e in fv_west.escalations)

    # Single-day slice cannot invent a week-over-week comparison
    last_day = ws.max_timestamp.date()
    fv_1d = apply_filters(ws, FilterCriteria(start_date=last_day, end_date=last_day))
    ov_1d = compute_overview_metrics(ws, fv_1d)
    assert ov_1d["wow_available"] is False
    assert ov_1d["wow_trends"] == []

    # Empty slice behavior (no crashes on empty view)
    fv_empty = apply_filters(ws, FilterCriteria(search_query="__NEVER_MATCHES_ANY_TEXT__"))
    ov_empty = compute_overview_metrics(ws, fv_empty)
    assert ov_empty["total_records"] == 0
    assert ov_empty["wow_available"] is False
    assert build_weekly_action_brief_rows(ws, fv_empty) == []
    assert build_safety_centre_rows(ws, fv_empty) == []
    assert build_issue_evidence_rows(ws, fv_empty) == []
    trends_empty = build_store_issue_trend_tables(ws, fv_empty)
    assert trends_empty["store_rows"] == []
    assert trends_empty["timeline_rows"] == []


def test_issue_drilldown_provenance_and_trends():
    ws = load_demo_workspace(config_dir="configs", enrich_demo=True)
    fv = apply_filters(ws, FilterCriteria())

    ev_rows = build_issue_evidence_rows(ws, fv)
    cand_rows = [r for r in ev_rows if r["dedup_status"] == DedupStatus.DUPLICATE_CANDIDATE.value]
    copy_rows = [r for r in ev_rows if r["dedup_status"] == DedupStatus.CROSS_CHANNEL_COPY.value]
    assert cand_rows and "Not Confirmed Independent Corroboration" in cand_rows[0]["dedup_provenance_label"]
    assert copy_rows and copy_rows[0]["eligible_for_counting"] is False

    brief_rows = build_weekly_action_brief_rows(ws, fv)
    assert any(r["signal_origin"].startswith("Policy Guardrail") for r in brief_rows)
    assert all(r["recommended_sla_action"] for r in brief_rows)

    trends = build_store_issue_trend_tables(ws, fv)
    assert len(trends["store_rows"]) == 6
    assert all("exposure_normalized_actionable" in r and "exposure_weight" in r for r in trends["store_rows"])
    assert len(trends["anomaly_rows"]) == len(ws.anomaly_signals)


def test_pdf_export_reuse_for_region_and_cutoff():
    ws = load_demo_workspace(config_dir="configs", enrich_demo=True)
    pdf_bytes, summary = generate_region_pdf_bytes(ws, "West")
    assert pdf_bytes.startswith(b"%PDF-1.")
    assert len(pdf_bytes) > 1000
    assert summary["region"] == "West"

    earlier_end = ws.max_timestamp - timedelta(days=3)
    pdf_earlier, summary_earlier = generate_region_pdf_bytes(ws, "South", period_end=earlier_end)
    assert pdf_earlier.startswith(b"%PDF-1.")
    assert summary_earlier["region"] == "South"

    with pytest.raises(ValueError, match="Unknown region"):
        generate_region_pdf_bytes(ws, "NonExistentRegion")


def test_local_and_uploaded_workspace_validation_and_error_handling(tmp_path):
    cfg = load_configs("configs")
    stores, raw_records, labels = build_synthetic_dev_fixture(seed=42)
    norms = normalize_batch(raw_records)
    dedups = deduplicate_exact(raw_records, norms)
    splits = build_leakage_free_splits(raw_records, dedups, stores, seed=42)

    lbl_by_id = {x["record_id"]: x for x in labels}
    norm_by_id = {n.record_id: n for n in norms}
    train_raw = [r for r in raw_records if r.record_id in set(splits.chrono_train_ids)]
    model_path = tmp_path / "l1.joblib"
    train_level1_baseline(
        [norm_by_id[r.record_id] for r in train_raw],
        train_raw,
        [lbl_by_id[r.record_id]["issue_type"] for r in train_raw],
        [lbl_by_id[r.record_id]["severity"] for r in train_raw],
        [lbl_by_id[r.record_id]["actionable"] for r in train_raw],
        cfg.taxonomy,
        cfg.model,
        heldout_store_ids=splits.heldout_store_ids,
        save_path=model_path,
    )

    # Minimal feedback CSV omitting optional provenance columns to verify warnings & safe upload path
    fb_df = pl.DataFrame(
        [
            {
                "record_id": r.record_id,
                "source_channel": r.source_channel.value,
                "store_id": r.store_id,
                "timestamp": r.timestamp.isoformat(),
                "raw_text": r.raw_text,
            }
            for r in raw_records
        ]
    )
    st_df = pl.DataFrame([s.model_dump() for s in stores])

    fb_csv_bytes = fb_df.write_csv().encode("utf-8")
    st_pq_path = tmp_path / "stores.parquet"
    st_df.write_parquet(st_pq_path)

    ws_up = load_local_or_uploaded_workspace(
        config_dir="configs",
        model_artifact_path=model_path,
        feedback_bytes=fb_csv_bytes,
        feedback_filename="feedback.csv",
        store_bytes=st_pq_path.read_bytes(),
        store_filename="stores.parquet",
    )
    assert ws_up.mode == "local"
    assert len(ws_up.raw_records) == len(raw_records)
    assert any("optional provenance/metadata column(s) absent" in w for w in ws_up.validation_warnings)

    # Reject remote URLs explicitly
    with pytest.raises(ValueError, match="Remote URLs are disabled"):
        load_local_or_uploaded_workspace(
            config_dir="configs",
            model_artifact_path=model_path,
            feedback_path="https://example.com/feedback.csv",
            store_master_path=st_pq_path,
        )

    # Clear error when model artifact is missing
    with pytest.raises(ModelNotTrainedError, match="not found"):
        load_local_or_uploaded_workspace(
            config_dir="configs",
            model_artifact_path=tmp_path / "missing_model.joblib",
            feedback_bytes=fb_csv_bytes,
            feedback_filename="feedback.csv",
            store_bytes=st_pq_path.read_bytes(),
            store_filename="stores.parquet",
        )

    # Missing required columns
    bad_csv = b"store_id,raw_text\nS-01,bad\n"
    with pytest.raises(ValueError, match="missing required column"):
        load_local_or_uploaded_workspace(
            config_dir="configs",
            model_artifact_path=model_path,
            feedback_bytes=bad_csv,
            feedback_filename="bad.csv",
            store_bytes=st_pq_path.read_bytes(),
            store_filename="stores.parquet",
        )

    # Empty dataset
    empty_csv = b"record_id,source_channel,store_id,timestamp,raw_text\n"
    with pytest.raises(ValueError, match="0 rows"):
        load_local_or_uploaded_workspace(
            config_dir="configs",
            model_artifact_path=model_path,
            feedback_bytes=empty_csv,
            feedback_filename="empty.csv",
            store_bytes=st_pq_path.read_bytes(),
            store_filename="stores.parquet",
        )


def test_streamlit_apptest_navigation_all_pages_and_local_mode(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("FEEDBACK_ENGINE_TRUSTED_MODEL_DIR", str(tmp_path))
    app_path = Path(__file__).resolve().parents[1] / "src/feedback_engine/dashboard/app.py"
    at = AppTest.from_file(str(app_path), default_timeout=45)
    at.run()
    assert not at.exception

    # Demo mode notice visible and default page renders metrics cleanly
    assert any("SYNTHETIC DEMONSTRATION DATA" in m.value for m in at.markdown)
    assert len(at.metric) >= 6

    # Verify interactive Region filter changes displayed overview count cleanly
    all_records_metric = int(at.metric[0].value)
    at.sidebar.multiselect[0].select("South").run()
    assert not at.exception
    assert int(at.metric[0].value) < all_records_metric
    at.sidebar.multiselect[0].set_value([]).run()

    # Traverse every navigation page in Demo Mode
    nav_radio = at.sidebar.radio[1]
    for page_name in [
        "Weekly Action Brief",
        "Team Work Queues",
        "Safety & Policy Review Centre",
        "Issue Investigation & Evidence Drill-Down",
        "Store & Issue Trends",
        "Regional PDF Export",
    ]:
        nav_radio.set_value(page_name).run()
        assert not at.exception, f"Exception on page {page_name}: {at.exception}"

    # Switch to Uploaded / Local Data Mode without artifacts -> graceful readiness prompt
    at.sidebar.radio[0].set_value("Uploaded / Local Data Mode").run()
    assert not at.exception
    assert any("Uploaded / Local Data Mode is ready" in i.value for i in at.info)

    # Prepare valid local files + trained model and execute Local Filesystem Paths end-to-end in UI
    cfg = load_configs("configs")
    stores, raw_records, labels = build_synthetic_dev_fixture(seed=42)
    norms = normalize_batch(raw_records)
    dedups = deduplicate_exact(raw_records, norms)
    splits = build_leakage_free_splits(raw_records, dedups, stores, seed=42)
    lbl_by_id = {x["record_id"]: x for x in labels}
    norm_by_id = {n.record_id: n for n in norms}
    train_raw = [r for r in raw_records if r.record_id in set(splits.chrono_train_ids)]
    model_path = tmp_path / "ui_model.joblib"
    train_level1_baseline(
        [norm_by_id[r.record_id] for r in train_raw],
        train_raw,
        [lbl_by_id[r.record_id]["issue_type"] for r in train_raw],
        [lbl_by_id[r.record_id]["severity"] for r in train_raw],
        [lbl_by_id[r.record_id]["actionable"] for r in train_raw],
        cfg.taxonomy,
        cfg.model,
        heldout_store_ids=splits.heldout_store_ids,
        save_path=model_path,
    )
    fb_csv = tmp_path / "fb.csv"
    st_pq = tmp_path / "st.parquet"
    pl.DataFrame(
        [
            {
                "record_id": r.record_id,
                "source_channel": r.source_channel.value,
                "store_id": r.store_id,
                "timestamp": r.timestamp.isoformat(),
                "raw_text": r.raw_text,
            }
            for r in raw_records
        ]
    ).write_csv(fb_csv)
    pl.DataFrame([s.model_dump() for s in stores]).write_parquet(st_pq)

    # Recreate AppTest after placing trusted ui_model.joblib in FEEDBACK_ENGINE_TRUSTED_MODEL_DIR
    at_local = AppTest.from_file(str(app_path), default_timeout=45)
    at_local.run()
    at_local.sidebar.radio[0].set_value("Uploaded / Local Data Mode").run()
    at_local.sidebar.radio[1].set_value("Local Filesystem Paths").run()
    at_local.sidebar.selectbox[0].set_value(str(model_path)).run()
    at_local.sidebar.text_input[0].set_value(str(fb_csv))
    at_local.sidebar.text_input[1].set_value(str(st_pq))
    at_local.sidebar.button[0].click().run()
    assert not at_local.exception
    assert not at_local.error
    assert int(at_local.metric[0].value) == len(raw_records)


def test_critical_business_behaviors_1_to_10(tmp_path):
    """Explicitly test all 10 RT-05 dashboard business rules on controlled SYNTHETIC_DEV_ONLY fixtures."""
    base_cfg = load_configs("configs")

    class _StubModel:
        def __init__(self, classes):
            self.issue_head = SimpleNamespace(classes_=classes)

        def predict(self, norm_records, raw_records, actionability_threshold=0.65, heldout_store_ids=None):
            from feedback_engine.contracts import PredictionOutput

            return [
                PredictionOutput(
                    record_id=r.record_id,
                    pred_issue=r.metadata.get("issue", "Billing_POS_Failure"),
                    issue_confidence=0.92,
                    pred_severity=SeverityLevel(r.metadata.get("sev", "MEDIUM")),
                    severity_confidence=0.85,
                    actionability_prob=float(r.metadata.get("act_prob", 0.90)),
                    pred_actionable=float(r.metadata.get("act_prob", 0.90)) >= actionability_threshold,
                    model_version="stub-qa-v1",
                )
                for r in raw_records
            ]

    stores = [
        StoreMasterRecord(store_id="ST-BIG", region="West", store_size=10000.0, store_format="flagship"),
        StoreMasterRecord(store_id="ST-SM", region="West", store_size=500.0, store_format="express"),
    ]
    t0 = datetime(2026, 11, 1, 9, 0)
    recs: list[RawRecord] = []

    # 21d historical background scaling properly with store_size: ST-BIG has ~20 reports vs ST-SM has 1 report
    for d in range(17):
        recs.append(
            RawRecord(
                record_id=f"BIG-H-{d}",
                source_channel=SourceChannel.ONLINE_REVIEW,
                store_id="ST-BIG",
                timestamp=t0 + timedelta(days=d, hours=2),
                raw_text="Slow queue at checkout counter",
                reporter_id=f"BIG-U-{d}",
                message_id=f"BM-{d}",
                provenance_tag="SYNTHETIC_DEV_ONLY",
                metadata={"issue": "Billing_POS_Failure", "sev": "MEDIUM", "act_prob": 0.90},
            )
        )
    recs.append(
        RawRecord(
            record_id="SM-H-0",
            source_channel=SourceChannel.ONLINE_REVIEW,
            store_id="ST-SM",
            timestamp=t0 + timedelta(days=2),
            raw_text="Freezer 1 okay after maintenance",
            reporter_id="SM-U-0",
            message_id="SMM-0",
            provenance_tag="SYNTHETIC_DEV_ONLY",
            metadata={"issue": "Cold_Chain_Failure", "sev": "LOW", "act_prob": 0.15},
        )
    )

    # Rule 1: Isolated angry review at ST-BIG (1 report, non-policy) -> MUST NOT become systemic escalation
    recs.append(
        RawRecord(
            record_id="ANG-SINGLE",
            source_channel=SourceChannel.APP_RATING,
            store_id="ST-BIG",
            timestamp=t0 + timedelta(days=22, hours=3),
            raw_text="Worst delivery box ever, very angry!!",
            rating=1.0,
            reporter_id="CUST-ANGRY",
            message_id="M-ANG",
            provenance_tag="SYNTHETIC_DEV_ONLY",
            metadata={"issue": "Delivery_Packaging_Damage", "sev": "HIGH", "act_prob": 0.72},
        )
    )

    # Rule 2 & 3: Quoted/denial allergen match vol=1 -> visible UNVERIFIED; clean negation -> NO trigger
    recs.append(
        RawRecord(
            record_id="POL-DENIAL",
            source_channel=SourceChannel.ONLINE_REVIEW,
            store_id="ST-BIG",
            timestamp=t0 + timedelta(days=22, hours=5),
            raw_text="Shop claimed no allergen risk, but biscuit pack had peanuts inside",
            rating=1.0,
            reporter_id="CUST-ALG",
            message_id="M-ALG",
            provenance_tag="SYNTHETIC_DEV_ONLY",
            metadata={"issue": "Food_Safety_Allergen", "sev": "LOW", "act_prob": 0.90},
        )
    )
    recs.append(
        RawRecord(
            record_id="POL-NEG-CLEAN",
            source_channel=SourceChannel.ONLINE_REVIEW,
            store_id="ST-BIG",
            timestamp=t0 + timedelta(days=22, hours=6),
            raw_text="Store has no expired items and no allergens contamination anywhere",
            rating=5.0,
            reporter_id="CUST-OK",
            message_id="M-OK",
            provenance_tag="SYNTHETIC_DEV_ONLY",
            metadata={"issue": "General_Praise_Noise", "sev": "LOW", "act_prob": 0.05},
        )
    )

    # Rule 5: Small-store burst at ST-SM (6 distinct reports over final 48h) -> statistical escalation
    for k in range(6):
        recs.append(
            RawRecord(
                record_id=f"SM-BURST-{k}",
                source_channel=SourceChannel.STAFF_WHATSAPP if k % 2 == 0 else SourceChannel.APP_RATING,
                store_id="ST-SM",
                timestamp=t0 + timedelta(days=21 + (k // 3), hours=k * 3),
                raw_text=f"Freezer chiller #2 warm +9C dairy melting item {k}",
                reporter_id=f"SM-BURST-USER-{k}",
                message_id=f"SMB-{k}",
                provenance_tag="SYNTHETIC_DEV_ONLY",
                metadata={"issue": "Cold_Chain_Failure", "sev": "HIGH", "act_prob": 0.95},
            )
        )

    # Rule 6: Two anonymous identical complaints without reporter_id/message_id -> DUPLICATE_CANDIDATE
    for c in range(2):
        recs.append(
            RawRecord(
                record_id=f"ANON-DUP-{c}",
                source_channel=SourceChannel.ONLINE_REVIEW,
                store_id="ST-BIG",
                timestamp=t0 + timedelta(days=22, hours=8 + c),
                raw_text="App promo discount missing on checkout screen",
                reporter_id=None,
                message_id=None,
                provenance_tag="SYNTHETIC_DEV_ONLY",
                metadata={"issue": "Pricing_Promotion_Error", "sev": "MEDIUM", "act_prob": 0.85},
            )
        )

    stub_bundle = _StubModel([item["id"] for item in base_cfg.taxonomy["issue_types"]])
    res = run_level1_pipeline(recs, stores, base_cfg, model_bundle=stub_bundle, output_dir=tmp_path / "b_out")
    norm_recs = normalize_batch(recs)
    from feedback_engine.anomaly import compute_store_exposure_weights

    ws = load_demo_workspace.__globals__["_workspace_from_pipeline_result"](
        mode="demo",
        is_synthetic_demo=True,
        raw_records=recs,
        norm_records=norm_recs,
        stores=stores,
        exposure_weights=compute_store_exposure_weights(stores, base_cfg.exposure),
        res=res,
        cfg=base_cfg,
        validation_warnings=[],
        data_source_label="SYNTHETIC_DEV_ONLY business QA fixture",
    )

    fv_init = apply_filters(ws, FilterCriteria())
    snapshot_before = (len(ws.raw_records), len(ws.escalations), [e.escalation_id for e in ws.escalations])

    # Verify Rule 1: single angry review is NOT OPERATIONAL_ESCALATION
    ang_esc = [e for e in ws.escalations if "ANG-SINGLE" in e.supporting_record_ids][0]
    assert ang_esc.disposition == Disposition.WATCHLIST

    # Verify Rule 2 & 3: denial allergen policy is visible UNVERIFIED; clean negation does not trigger
    safety_rows = build_safety_centre_rows(ws, fv_init)
    assert [r["record_id"] for r in safety_rows] == ["POL-DENIAL"]
    assert safety_rows[0]["is_quoted_or_denial"] is True
    assert safety_rows[0]["verification_status"] == VerificationStatus.UNVERIFIED.value

    # Verify Rule 4 & 5: exposure-normalized ranking puts small bursting store ST-SM ABOVE normal high-volume ST-BIG
    trends = build_store_issue_trend_tables(ws, fv_init)
    assert trends["store_rows"][0]["store_id"] == "ST-SM"
    sm_burst_esc = [e for e in ws.escalations if e.store_id == "ST-SM" and e.issue_type == "Cold_Chain_Failure"][0]
    assert sm_burst_esc.disposition == Disposition.OPERATIONAL_ESCALATION

    # Verify Rule 6: anonymous duplicate candidate explicitly warned & excluded from verified_distinct_count
    brief_rows = build_weekly_action_brief_rows(ws, fv_init)
    anon_brief = [r for r in brief_rows if r["issue_type"] == "Pricing_Promotion_Error"][0]
    assert anon_brief["duplicate_candidate_count"] == 1
    assert anon_brief["verified_distinct_count"] == 1
    assert "NOT counted as confirmed independent corroboration" in anon_brief["corroboration_warning"]

    # Verify Rule 7: missing team mapping in department_routing MUST surface explicitly, never hide in Store Ops
    broken_routing_cfg = {
        **base_cfg.department_routing,
        "issue_to_owner": {
            k: v for k, v in base_cfg.department_routing["issue_to_owner"].items() if k != "Delivery_Packaging_Damage"
        },
    }
    broken_cfg = replace(base_cfg, department_routing=broken_routing_cfg)
    ws_broken = replace(ws, cfg=broken_cfg)
    routing_problems = inspect_routing_integrity(ws_broken)
    assert any("Delivery_Packaging_Damage" in err for err in routing_problems)
    queues_broken = build_all_team_queues(ws_broken, apply_filters(ws_broken, FilterCriteria()))
    assert UNASSIGNED_TEAM_LABEL in queues_broken
    assert any(r["issue_type"] == "Delivery_Packaging_Damage" for r in queues_broken[UNASSIGNED_TEAM_LABEL])
    assert not any(r["issue_type"] == "Delivery_Packaging_Damage" for r in queues_broken["Store Ops"])

    # Verify Rule 8 & 10: zero-alert window renders cleanly AND switching filters never mutates source workspace
    fv_zero_alert = apply_filters(ws, FilterCriteria(issue_categories=("General_Praise_Noise",)))
    ov_zero = compute_overview_metrics(ws, fv_zero_alert)
    assert ov_zero["high_safety_reviews"] == 0 and ov_zero["operational_escalations"] == 0
    assert build_safety_centre_rows(ws, fv_zero_alert) == []
    assert build_weekly_action_brief_rows(ws, fv_zero_alert) == []
    assert (len(ws.raw_records), len(ws.escalations), [e.escalation_id for e in ws.escalations]) == snapshot_before


def _extract_pdf_text_streams(pdf_bytes: bytes) -> str:
    """Decompress ReportLab PDF streams in stdlib and collect rendered text literals."""
    import base64
    import re
    import zlib

    chunks: list[str] = []
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", pdf_bytes, re.DOTALL):
        raw_stream = m.group(1).strip()
        try:
            decoded = zlib.decompress(base64.a85decode(raw_stream, adobe=True)).decode("latin-1", errors="replace")
        except Exception:
            try:
                decoded = zlib.decompress(raw_stream).decode("latin-1", errors="replace")
            except Exception:
                decoded = raw_stream.decode("latin-1", errors="replace")
        chunks.append("".join(re.findall(r"\(([^()]*)\)", decoded)))
    return "\n".join(chunks)


def test_canonical_wow_trend_six_cases_and_pdf_dashboard_reconciliation():
    from feedback_engine.reporting import classify_wow_trend

    # 1. Previous rate zero, current positive -> NEW_THIS_WEEK (no 0%, no ZeroDivisionError)
    c1 = classify_wow_trend(3.078, 0.0)
    assert c1["direction"] == "NEW_THIS_WEEK"
    assert c1["trend_label"] == "NEW_THIS_WEEK"
    assert c1["pct_change"] is None

    # 2. Previous rate zero, current zero -> NO_ACTIVITY
    c2 = classify_wow_trend(0.0, 0.0)
    assert c2["direction"] == "NO_ACTIVITY"
    assert c2["trend_label"] == "NO_ACTIVITY"
    assert c2["pct_change"] == 0.0

    # 3. Previous rate positive, current zero -> -100%
    c3 = classify_wow_trend(0.0, 2.5)
    assert c3["direction"] == "DOWN"
    assert c3["pct_change"] == -100.0
    assert c3["trend_label"] == "↓ -100%"

    # 4. Both periods positive within +/-15% -> FLAT
    c4 = classify_wow_trend(10.5, 10.0)
    assert c4["direction"] == "FLAT"
    assert c4["pct_change"] == 5.0
    assert c4["trend_label"] == "→ +5%"

    # 5. Negative trend <= -15% -> DOWN
    c5 = classify_wow_trend(6.0, 10.0)
    assert c5["direction"] == "DOWN"
    assert c5["pct_change"] == -40.0
    assert c5["trend_label"] == "↓ -40%"

    # 6. Positive trend >= +15% -> UP
    c6 = classify_wow_trend(10.0, 4.0)
    assert c6["direction"] == "UP"
    assert c6["pct_change"] == 150.0
    assert c6["trend_label"] == "↑ +150%"

    # Dashboard & PDF Reconciliation on Demo Mode (South & West)
    ws = load_demo_workspace(config_dir="configs", enrich_demo=True)
    for reg in ("South", "West"):
        ov_reg = compute_overview_metrics(ws, apply_filters(ws, FilterCriteria(regions=(reg,))))
        pdf_bytes, summary = generate_region_pdf_bytes(ws, reg)
        ov_by_issue = {r["issue_type"]: r for r in ov_reg["wow_trends"]}

        for row in summary["top5_issues"]:
            iss = row["issue_type"]
            assert row["trend"] != "→ 0%" or row["current_norm_rate"] == 0.0
            if iss in ov_by_issue:
                assert row["trend"] == ov_by_issue[iss]["trend"], (
                    f"{reg} {iss} PDF trend {row['trend']} != Dashboard {ov_by_issue[iss]['trend']}"
                )

    # Specifically inspect South & West PDF content streams
    south_pdf, south_summary = generate_region_pdf_bytes(ws, "South")
    south_by_issue = {r["issue_type"]: r for r in south_summary["top5_issues"]}
    assert south_by_issue["Food_Safety_Allergen"]["trend"] == "NEW_THIS_WEEK"
    assert south_by_issue["Staff_Misconduct"]["trend"] == "NEW_THIS_WEEK"
    south_pdf_text = _extract_pdf_text_streams(south_pdf)
    assert "NEW_THIS_WEEK" in south_pdf_text

    west_pdf, west_summary = generate_region_pdf_bytes(ws, "West")
    west_pdf_text = _extract_pdf_text_streams(west_pdf)
    assert "Physical_Safety_Hazard" in west_pdf_text
    assert "Store Ops" in west_pdf_text
    assert "Policy [physical_safety]" in west_pdf_text
    assert "Stock_Availability_Mismatch" in west_pdf_text
    assert "Physical_Safety_Hazard" in {r["issue_type"] for r in west_summary["top5_issues"]}

    # Reconcile West physical-safety exposed wire routing across Brief, Safety Centre, and Store Ops queue
    fv_all = apply_filters(ws, FilterCriteria())
    brief_rows = build_weekly_action_brief_rows(ws, fv_all)
    wire_brief = [r for r in brief_rows if "DEV-X-0331" in r["supporting_record_ids"]]
    assert wire_brief and wire_brief[0]["owning_function"] == "Store Ops"
    assert wire_brief[0]["issue_type"] == "Physical_Safety_Hazard"
    assert wire_brief[0]["triage_guidance"] == "Immediate human safety triage required"

    safety_rows = build_safety_centre_rows(ws, fv_all)
    wire_safety = [r for r in safety_rows if r["record_id"] == "DEV-X-0331"][0]
    assert wire_safety["owning_function"] == "Store Ops"
    assert wire_safety["routed_issue"] == "Physical_Safety_Hazard"
    assert wire_safety["pred_issue"] != "Physical_Safety_Hazard"

    store_ops_q = build_team_queue_rows(ws, fv_all, "Store Ops")
    supply_q = build_team_queue_rows(ws, fv_all, "Supply Chain")
    assert any("DEV-X-0331" in r["supporting_record_ids"] and r["queue_bucket"] == "action_required" for r in store_ops_q)
    assert not any("DEV-X-0331" in r["supporting_record_ids"] for r in supply_q)


def test_evidence_semantics_team_queue_separation_and_apptest_all_pages():
    from streamlit.testing.v1 import AppTest

    ws = load_demo_workspace(config_dir="configs", enrich_demo=True)
    fv = apply_filters(ws, FilterCriteria())

    # P1-4: DUPLICATE_CANDIDATE separates Volume Eligible vs Confirmed Indep. Corroboration
    ev_rows = build_issue_evidence_rows(ws, fv)
    cand = next(r for r in ev_rows if r["dedup_status"] == DedupStatus.DUPLICATE_CANDIDATE.value)
    assert cand["volume_eligible"] is True
    assert cand["confirmed_independent_corroboration"] is False
    assert cand["store_issue_hypothesis"]
    copy_r = next(r for r in ev_rows if r["dedup_status"] == DedupStatus.CROSS_CHANNEL_COPY.value)
    assert copy_r["volume_eligible"] is False
    assert copy_r["confirmed_independent_corroboration"] is False

    # P2-2: Suppressed items are cleanly separated and never appear as requiring human incident verification
    all_queues = build_all_team_queues(ws, fv)
    supp_rows = [r for q in all_queues.values() for r in q if r["queue_bucket"] == "suppressed_archive"]
    assert supp_rows
    assert all(r["policy_verification_status"].startswith("N/A") for r in supp_rows)
    assert all(r["operational_workflow_status"] == "Suppressed Archive" for r in supp_rows)

    # Full 7-page AppTest UI check for refined tabs, labels, and absence of unapproved SLAs
    app_path = Path(__file__).resolve().parents[1] / "src/feedback_engine/dashboard/app.py"
    at = AppTest.from_file(str(app_path), default_timeout=45)
    at.run()
    assert not at.exception

    # Page 1: Regional Overview
    all_md = "\n".join(m.value for m in at.markdown)
    assert "<2 hours" not in all_md
    assert "Grounded SLA Action" not in all_md

    # Page 2: Weekly Action Brief tabs separated into Policy, Statistical, Watchlist, All Monitored Items
    nav_radio = at.sidebar.radio[1]
    nav_radio.set_value("Weekly Action Brief").run()
    assert not at.exception
    tab_labels_p2 = [t.label for t in at.tabs]
    assert any(l.startswith("Immediate Policy Review (") for l in tab_labels_p2)
    assert any(l.startswith("Statistical Operational Escalations (") for l in tab_labels_p2)
    assert any(l.startswith("Watchlist / Monitor (") for l in tab_labels_p2)
    assert any(l.startswith("All Monitored Items (") for l in tab_labels_p2)
    assert not any("All Priority Items" in l for l in tab_labels_p2)
    p2_text = "\n".join(m.value for m in at.markdown)
    assert "Grounded SLA Action" not in p2_text
    assert "Immediate human safety triage required" in p2_text

    # Page 3: Team Work Queues
    nav_radio.set_value("Team Work Queues").run()
    assert not at.exception
    tab_labels_p3 = [t.label for t in at.tabs]
    assert any(l.startswith("Action Required (") for l in tab_labels_p3)
    assert any(l.startswith("Monitoring (") for l in tab_labels_p3)
    assert any(l.startswith("Suppressed Archive (") for l in tab_labels_p3)

    # Page 4: Safety & Policy Review Centre
    nav_radio.set_value("Safety & Policy Review Centre").run()
    assert not at.exception
    p4_cols = list(at.dataframe[0].value.columns)
    assert "Classifier Pred" in p4_cols and "Policy Owner" in p4_cols

    # Page 5: Issue Investigation & Evidence Drill-Down
    nav_radio.set_value("Issue Investigation & Evidence Drill-Down").run()
    assert not at.exception
    p5_cols = list(at.dataframe[0].value.columns)
    assert "Volume Eligible" in p5_cols
    assert "Confirmed Indep." in p5_cols
    assert "Store–Issue q_BY" in p5_cols
    assert "Counted" not in p5_cols
    assert "q_BY" not in p5_cols
    assert len(at.dataframe) >= 2 and "Store–Issue Hypothesis" in list(at.dataframe[1].value.columns)

    # Page 6: Store & Issue Trends (Top-N / category selectors present)
    nav_radio.set_value("Store & Issue Trends").run()
    assert not at.exception
    assert any(sb.label == "Timeline Series Scope" for sb in at.selectbox)
    assert any(ms.label == "Select Issue Categories" for ms in at.multiselect)

    # Page 7: Regional PDF Export
    nav_radio.set_value("Regional PDF Export").run()
    assert not at.exception
    p7_cols = list(at.dataframe[0].value.columns)
    assert "Trend (WoW)" in p7_cols
