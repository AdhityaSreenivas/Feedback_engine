"""Automated KPI, disposition, and unit reconciliation tests across pipeline, dashboard, and PDFs (Workstream 7)."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

from feedback_engine.config import load_configs
from feedback_engine.contracts import Disposition
from feedback_engine.dashboard.data_loader import (
    DashboardWorkspace,
    generate_region_pdf_bytes,
    load_demo_workspace,
    load_local_or_uploaded_workspace,
)
from feedback_engine.dashboard.view_models import (
    OWNING_TEAMS,
    FilterCriteria,
    apply_filters,
    build_all_team_queues,
    build_issue_evidence_rows,
    build_safety_centre_rows,
    build_store_issue_trend_tables,
    build_weekly_action_brief_rows,
    compute_overview_metrics,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_demo_mod():
    script_path = REPO_ROOT / "scripts" / "generate_demo_data.py"
    spec = importlib.util.spec_from_file_location("generate_demo_data_recon", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["generate_demo_data_recon"] = mod
    spec.loader.exec_module(mod)
    return mod


def _assert_workspace_reconciles(ws: DashboardWorkspace, cfg) -> None:
    fv = apply_filters(ws, FilterCriteria())
    ov = compute_overview_metrics(ws, fv)
    brief = build_weekly_action_brief_rows(ws, fv)
    queues = build_all_team_queues(ws, fv)
    safety = build_safety_centre_rows(ws, fv)
    evidence = build_issue_evidence_rows(ws, fv)
    trends = build_store_issue_trend_tables(ws, fv)

    n_stores = len(ws.stores)
    n_cats = len(cfg.taxonomy["issue_types"])
    n_records = len(ws.raw_records)

    # 1. Record-unit conservation across overview, evidence drill-down, store table, and team record attribution
    assert ov["total_records"] == n_records
    assert len(evidence) == n_records
    assert sum(r["raw_count"] for r in trends["store_rows"]) == n_records
    assert sum(bucket["records"] for bucket in ov["team_distribution"].values()) == n_records

    # 2. Deduplication conservation
    elig_count = sum(1 for d in ws.dedup_results if d.eligible_for_counting)
    excl_count = ov["duplicate_excluded_records"]
    assert elig_count + excl_count == n_records

    # 3. Statistical hypothesis family conservation S * K
    assert len(ws.anomaly_signals) == n_stores * n_cats
    assert len(trends["anomaly_rows"]) == n_stores * n_cats

    # 4. Policy alerts: individual flagged records <= raw matched spans
    flagged_recs = sum(1 for p in ws.policy_alerts if p.policy_flag)
    raw_matched_spans = sum(len(p.matched_spans) for p in ws.policy_alerts if p.policy_flag)
    assert len(safety) == flagged_recs
    assert ov["high_safety_reviews"] == flagged_recs
    if flagged_recs > 0:
        assert raw_matched_spans >= flagged_recs

    # 5. Escalation groups / alerts partition across Overview, Weekly Brief, Team Queues, and Regional PDFs
    total_escs = (
        ov["high_safety_reviews"]
        + ov["operational_escalations"]
        + ov["watchlist_issues"]
        + ov["suppressed_groups"]
    )
    assert total_escs == len(ws.escalations)
    assert len(brief) == len(ws.escalations) - ov["suppressed_groups"]

    q_flat = [row for team_rows in queues.values() for row in team_rows]
    assert len(q_flat) == len(ws.escalations)
    assert sum(1 for r in q_flat if r["queue_bucket"] == "action_required") == (
        ov["high_safety_reviews"] + ov["operational_escalations"]
    )
    assert sum(1 for r in q_flat if r["queue_bucket"] == "monitoring") == ov["watchlist_issues"]
    assert sum(1 for r in q_flat if r["queue_bucket"] == "suppressed_archive") == ov["suppressed_groups"]

    # Owning team counts in Overview must match Team Work Queues item-for-item
    for team in OWNING_TEAMS:
        assert ov["team_distribution"][team]["safety_reviews"] == sum(
            1 for r in queues.get(team, []) if r["disposition"] == Disposition.HIGH_SAFETY_REVIEW.value
        )
        assert ov["team_distribution"][team]["escalations"] == sum(
            1 for r in queues.get(team, []) if r["disposition"] == Disposition.OPERATIONAL_ESCALATION.value
        )
        assert ov["team_distribution"][team]["watchlist"] == sum(
            1 for r in queues.get(team, []) if r["disposition"] == Disposition.WATCHLIST.value
        )

    # Regional PDFs must partition every escalation group and anomaly hypothesis cleanly across regions
    pdf_disp_totals = {d.value: 0 for d in Disposition}
    pdf_anom_total = 0
    for reg in sorted({s.region for s in ws.stores}):
        pdf_bytes, summary = generate_region_pdf_bytes(ws, reg)
        assert pdf_bytes.startswith(b"%PDF")
        pdf_anom_total += int(summary["anomaly_count"])
        for dk, cnt in summary["disposition_counts"].items():
            pdf_disp_totals[dk] += int(cnt)

    assert pdf_anom_total == n_stores * n_cats
    assert pdf_disp_totals[Disposition.HIGH_SAFETY_REVIEW.value] == ov["high_safety_reviews"]
    assert pdf_disp_totals[Disposition.OPERATIONAL_ESCALATION.value] == ov["operational_escalations"]
    assert pdf_disp_totals[Disposition.WATCHLIST.value] == ov["watchlist_issues"]
    assert pdf_disp_totals[Disposition.SUPPRESSED.value] == ov["suppressed_groups"]


def test_kpi_reconciliation_on_demo_cli_and_ui_workspaces(tmp_path: Path):
    cfg = load_configs("configs")

    # 1. Reconcile rich Local/Demo CLI workspace (scripts/generate_demo_data.py)
    import json

    demo = _load_demo_mod()
    demo_res = demo.write_and_optionally_run_demo(output_dir=tmp_path / "demo", seed=42, run_pipeline=True)
    manifest = json.loads(Path(demo_res["manifest_path"]).read_text(encoding="utf-8"))
    ws_local = load_local_or_uploaded_workspace(
        feedback_path=tmp_path / "demo" / "demo_feedback.parquet",
        store_master_path=tmp_path / "demo" / "demo_store_master.csv",
        model_artifact_path=tmp_path / "demo" / "demo_level1_model.joblib",
        config_dir="configs",
    )
    _assert_workspace_reconciles(ws_local, cfg)
    assert manifest["pipeline_run"]["n_raw_records"] == 363
    assert manifest["pipeline_run"]["n_anomaly_hypotheses"] == 80
    assert manifest["pipeline_run"]["n_escalations"] == 160
    assert manifest["pipeline_run"]["n_policy_alerts"] == 108

    # 2. Reconcile Streamlit startup Demo Mode fallback workspace
    ws_demo = load_demo_workspace(config_dir="configs", enrich_demo=True)
    _assert_workspace_reconciles(ws_demo, cfg)
