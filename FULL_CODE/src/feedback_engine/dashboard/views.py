"""Modular Streamlit rendering views for the Voice-of-Store operations control room."""

from __future__ import annotations

import html
import io
from datetime import datetime
from datetime import time as dt_time
from typing import Any

import altair as alt
import pandas as pd
import streamlit as st

from feedback_engine.dashboard.data_loader import (
    DashboardWorkspace,
    generate_region_pdf_bytes,
)
from feedback_engine.dashboard.view_models import (
    OWNING_TEAMS,
    POLICY_CATEGORIES,
    UNASSIGNED_TEAM_LABEL,
    FilteredView,
    build_all_team_queues,
    build_issue_evidence_rows,
    build_safety_centre_rows,
    build_store_issue_trend_tables,
    build_weekly_action_brief_rows,
    compute_overview_metrics,
    inspect_routing_integrity,
)
from feedback_engine.security import (
    mask_pii_for_display,
    safe_filename_token,
    sanitize_rows_for_csv,
)

NAV_PAGES: tuple[str, ...] = (
    "Regional Overview",
    "Weekly Action Brief",
    "Team Work Queues",
    "Safety & Policy Review Centre",
    "Issue Investigation & Evidence Drill-Down",
    "Store & Issue Trends",
    "Regional PDF Export",
)


def inject_control_room_styles() -> None:
    """Apply restrained operations control-room typography, spacing, and muted severity tokens."""
    st.markdown(
        """
        <style>
        .block-container { padding-top: 1.5rem; padding-bottom: 2rem; max-width: 1320px; }
        .vos-header {
            background: #0F172A;
            color: #F8FAFC;
            padding: 1rem 1.25rem;
            border-radius: 8px;
            border-left: 5px solid #2563EB;
            margin-bottom: 0.9rem;
        }
        .vos-header h2 { margin: 0; font-size: 1.35rem; font-weight: 650; color: #F8FAFC; }
        .vos-header p { margin: 0.25rem 0 0 0; font-size: 0.85rem; color: #CBD5E1; }
        .vos-demo-banner {
            background: #FFFBEB;
            border: 1px solid #F59E0B;
            border-left: 5px solid #B45309;
            color: #78350F;
            padding: 0.65rem 1rem;
            border-radius: 6px;
            font-size: 0.86rem;
            margin-bottom: 0.9rem;
        }
        .vos-safety-banner {
            background: #FEF2F2;
            border: 1px solid #FCA5A5;
            border-left: 5px solid #991B1B;
            color: #7F1D1D;
            padding: 0.75rem 1rem;
            border-radius: 6px;
            font-size: 0.88rem;
            margin-bottom: 1rem;
        }
        .vos-card {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 8px;
            padding: 0.85rem 1rem;
            margin-bottom: 0.75rem;
        }
        .vos-badge-safety { background: #FEE2E2; color: #991B1B; padding: 2px 8px; border-radius: 4px; font-weight: 600; font-size: 0.75rem; }
        .vos-badge-unverified { background: #FEF3C7; color: #92400E; padding: 2px 8px; border-radius: 4px; font-weight: 600; font-size: 0.75rem; }
        .vos-badge-op { background: #FFEDD5; color: #9A3412; padding: 2px 8px; border-radius: 4px; font-weight: 600; font-size: 0.75rem; }
        .vos-badge-watch { background: #E0F2FE; color: #075985; padding: 2px 8px; border-radius: 4px; font-weight: 600; font-size: 0.75rem; }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _df_csv_bytes(rows: list[dict[str, Any]]) -> bytes:
    if not rows:
        return b""
    safe_rows = sanitize_rows_for_csv(rows)
    buf = io.StringIO()
    pd.DataFrame(safe_rows).to_csv(buf, index=False)
    return buf.getvalue().encode("utf-8")


def render_top_banners(workspace: DashboardWorkspace, fv: FilteredView) -> None:
    """Render header metadata bar, synthetic banner, and explicit routing/schema warnings."""
    min_s = workspace.min_timestamp.strftime("%Y-%m-%d %H:%M") if workspace.min_timestamp else "N/A"
    max_s = workspace.max_timestamp.strftime("%Y-%m-%d %H:%M") if workspace.max_timestamp else "N/A"
    mode_tag = "DEMO MODE (SYNTHETIC_DEV_ONLY)" if workspace.is_synthetic_demo else "LOCAL / UPLOADED WORKSPACE"
    safe_source = html.escape(workspace.data_source_label)
    st.markdown(
        f"""
        <div class="vos-header">
          <h2>Voice-of-Store Operations Control Room</h2>
          <p>{mode_tag} &nbsp;|&nbsp; Source: {safe_source} &nbsp;|&nbsp; Period: {min_s} to {max_s} &nbsp;|&nbsp; Showing {len(fv.raw_records)} / {len(workspace.raw_records)} records</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if workspace.is_synthetic_demo:
        st.markdown(
            '<div class="vos-demo-banner"><strong>SYNTHETIC DEMONSTRATION DATA (SYNTHETIC_DEV_ONLY):</strong> '
            "Records shown here are deterministic dev fixtures for pipeline & UI verification. They do not represent "
            "actual stores, customers, or unreleased organiser Round 2 RT-05 performance.</div>",
            unsafe_allow_html=True,
        )
    for warn in workspace.validation_warnings:
        st.warning(warn)
    routing_problems = inspect_routing_integrity(workspace)
    if routing_problems:
        st.error(
            f"**Routing Configuration / Team Assignment Problem ({len(routing_problems)}):** "
            + " | ".join(routing_problems[:5])
        )


def render_regional_overview(workspace: DashboardWorkspace, fv: FilteredView) -> None:
    """Render Page A: KPI strip, owning team chart, emerging issues, and grounded WoW comparison."""
    st.subheader("Regional Overview")
    if not fv.raw_records:
        st.info("No feedback records match the current sidebar filters. Broaden date range or filters to view results.")
        return

    metrics = compute_overview_metrics(workspace, fv)
    cols = st.columns(6)
    cols[0].metric(
        "Records Processed",
        metrics["total_records"],
        help="Unit: individual feedback records across all 4 channels in the active filter window.",
    )
    cols[1].metric(
        "Stores Covered",
        metrics["distinct_stores"],
        help="Unit: distinct stores with >= 1 feedback record in the active filter slice.",
    )
    cols[2].metric(
        "Policy Reviews (Vol=1)",
        metrics["high_safety_reviews"],
        help="Unit: individual vol=1 safety/allergen/hygiene/misconduct alerts (UNVERIFIED until human triage).",
    )
    cols[3].metric(
        "Op Escalations (Groups)",
        metrics["operational_escalations"],
        help=(
            "Unit: (store, issue) groups corroborated by >= 2 independent reports across two distinct q_BY tiers: "
            "HIGH (q_BY <= 0.05, validated 5% BY FDR) and MEDIUM (0.05 < q_BY <= 0.15, permissive screening — NOT 5% FDR controlled)."
        ),
    )
    cols[4].metric(
        "Watchlist Groups",
        metrics["watchlist_issues"],
        help="Unit: (store, issue) groups retained below the statistical escalation threshold (monitor-only, no immediate incident).",
    )
    cols[5].metric(
        "Suppressed Records",
        metrics["suppressed_records"],
        help="Unit: individual low-actionability or excluded duplicate/praise records omitted from escalation action queues.",
    )

    fresh_min = metrics["min_timestamp"].strftime("%Y-%m-%d %H:%M") if metrics["min_timestamp"] else "N/A"
    fresh_max = metrics["max_timestamp"].strftime("%Y-%m-%d %H:%M") if metrics["max_timestamp"] else "N/A"
    bval = workspace.baseline_validation
    disp_status = str(bval.get("dispersion_status", "UNKNOWN"))
    disp_phi = float(bval.get("pearson_dispersion", 0.0))
    st.caption(
        f"Data window: {fresh_min} to {fresh_max} | "
        f"Suppressed (store, issue) groups: {metrics['suppressed_groups']} | "
        f"Confirmed/Copy duplicates excluded from volume: {metrics['duplicate_excluded_records']} | "
        f"Unverified repeat candidates (volume only): {metrics['duplicate_candidate_records']} | "
        f"Pre-horizon OOS baseline deviance={bval.get('mean_poisson_deviance', 0.0):.4f}, "
        f"Pearson dispersion={disp_phi:.3f} [{disp_status}] (n={int(bval.get('n_obs', 0))})"
    )
    if disp_status == "FAILED_OVERDISPERSION_ASSUMPTION":
        st.error(str(bval.get("dispersion_warning", "Historical baseline overdispersion assumption failed.")))
    elif disp_status == "INSUFFICIENT_HISTORY":
        st.warning(
            str(bval.get("dispersion_warning", "Insufficient pre-horizon history for baseline dispersion validation."))
        )

    c_left, c_right = st.columns([0.92, 1.48])
    with c_left:
        st.markdown("#### Distribution Across Owning Teams")
        team_rows = [
            {
                "Owning Team": t,
                "Safety": metrics["team_distribution"][t]["safety_reviews"],
                "Op Esc": metrics["team_distribution"][t]["escalations"],
                "Watch": metrics["team_distribution"][t]["watchlist"],
                "Records": metrics["team_distribution"][t]["records"],
            }
            for t in OWNING_TEAMS
        ]
        team_df = pd.DataFrame(team_rows)
        chart_df = team_df.melt(
            id_vars=["Owning Team"],
            value_vars=["Safety", "Op Esc", "Watch"],
            var_name="Alert Type",
            value_name="Count",
        )
        chart = (
            alt.Chart(chart_df)
            .mark_bar()
            .encode(
                x=alt.X(
                    "Owning Team:N",
                    sort=list(OWNING_TEAMS),
                    axis=alt.Axis(labelAngle=-18, labelOverlap=False, labelLimit=140),
                ),
                y=alt.Y("Count:Q", title="Alert / Issue Groups"),
                color=alt.Color(
                    "Alert Type:N",
                    scale=alt.Scale(
                        domain=["Safety", "Op Esc", "Watch"],
                        range=["#991B1B", "#D97706", "#0284C7"],
                    ),
                    legend=alt.Legend(orient="bottom", title=None),
                ),
                tooltip=["Owning Team", "Alert Type", "Count"],
            )
            .properties(height=275)
        )
        st.altair_chart(chart, width="stretch")
        st.dataframe(
            team_df,
            width="stretch",
            hide_index=True,
            column_config={
                "Safety": st.column_config.NumberColumn(
                    help="Individual vol=1 safety/policy review alerts routed to this owner."
                ),
                "Op Esc": st.column_config.NumberColumn(
                    help="Statistically corroborated (store, issue) escalation groups."
                ),
                "Watch": st.column_config.NumberColumn(help="Monitor-only (store, issue) groups."),
                "Records": st.column_config.NumberColumn(
                    help="Total filtered individual feedback records attributed to this owner."
                ),
            },
        )

    with c_right:
        st.markdown("#### Top Emerging Issues (Exposure-Normalized Ranking)")
        st.caption(
            f"Rate units: {metrics['rate_units']}. Lower `Store–Issue q_BY` indicates stronger multi-report anomaly evidence."
        )
        top_issues = metrics["top_emerging_issues"]
        if not top_issues:
            st.info("No non-suppressed emerging issues in the current filter slice.")
        else:
            disp_df = pd.DataFrame(
                [
                    {
                        "Issue": r["issue_type"],
                        "Owner": r["owning_function"],
                        "Safety": r["safety_count"],
                        "Esc": r["op_escalation_count"],
                        "Watch": r["watchlist_count"],
                        "Stores": r["store_count"],
                        "Rate": r["exposure_weighted_rate"],
                        "Min q_BY": r["min_q_by"],
                    }
                    for r in top_issues[:10]
                ]
            )
            st.dataframe(
                disp_df,
                width="stretch",
                hide_index=True,
                column_config={
                    "Issue": st.column_config.TextColumn(help="Routed operational or safety issue category."),
                    "Esc": st.column_config.NumberColumn(help="Operational escalation groups."),
                    "Rate": st.column_config.NumberColumn(
                        format="%.2f",
                        help="Sum of actionable/safety reports divided by store exposure weight w_s (store_size proxy).",
                    ),
                    "Min q_BY": st.column_config.NumberColumn(
                        format="%.4f",
                        help="Minimum Store–Issue Benjamini–Yekutieli adjusted q-value across affected store×issue hypotheses (blank for policy-only categories).",
                    ),
                },
            )

    st.markdown("#### Week-over-Week Trend Comparison")
    if not metrics["wow_available"]:
        st.info(metrics["wow_reason"])
    else:
        st.caption(metrics["wow_reason"])
        wow_df = pd.DataFrame(
            [
                {
                    "Issue Category": r["issue_type"],
                    "Current 7d Rate (/ w_s)": r["current_norm_rate"],
                    "Prior 7d Rate (/ w_s)": r["previous_norm_rate"],
                    "Change (%)": r["pct_change"],
                    "Trend": r["trend"],
                }
                for r in metrics["wow_trends"][:12]
            ]
        )
        st.dataframe(
            wow_df,
            width="stretch",
            hide_index=True,
            column_config={
                "Current 7d Rate (/ w_s)": st.column_config.NumberColumn(
                    format="%.3f", help="Current 7-day eligible reports divided by w_s."
                ),
                "Prior 7d Rate (/ w_s)": st.column_config.NumberColumn(
                    format="%.3f", help="Immediately preceding 7-day comparison window rate (/ w_s)."
                ),
                "Change (%)": st.column_config.NumberColumn(
                    format="%.1f",
                    help="Percentage change when prior rate > 0; blank when newly emerging this week (NEW_THIS_WEEK).",
                ),
                "Trend": st.column_config.TextColumn(
                    help="Canonical trend classification shared identically with Regional PDF Export."
                ),
            },
        )


def render_weekly_action_brief(workspace: DashboardWorkspace, fv: FilteredView) -> None:
    """Render Page B: Operational Weekly Action Brief with explicit priority vs monitor separation."""
    st.subheader("Weekly Action Brief")
    st.caption(
        "Separates urgent human-triage items (vol=1 deterministic safety policy reviews & statistically corroborated escalations) "
        "from sub-threshold watchlist monitors. Confidence values are model/heuristic diagnostics, and triage targets are configurable in configs/department_routing.yaml."
    )
    rows = build_weekly_action_brief_rows(workspace, fv)
    if not rows:
        st.info("No HIGH_SAFETY_REVIEW, OPERATIONAL_ESCALATION, or WATCHLIST items match the active filters.")
        return

    safety_rows = [r for r in rows if r["disposition"] == "HIGH_SAFETY_REVIEW"]
    stat_rows = [r for r in rows if r["disposition"] == "OPERATIONAL_ESCALATION"]
    watch_rows = [r for r in rows if r["disposition"] == "WATCHLIST"]

    k1, k2, k3 = st.columns(3)
    k1.metric(
        "Immediate Policy Reviews (Alerts)",
        len(safety_rows),
        help="Individual vol=1 safety/allergen/hygiene/misconduct alerts requiring immediate human verification (UNVERIFIED).",
    )
    k2.metric(
        "Statistical Escalations (Groups)",
        len(stat_rows),
        help=(
            "Multi-report (store, issue) groups across HIGH (q_BY <= 0.05, validated 5% BY FDR tier) "
            "and MEDIUM (0.05 < q_BY <= 0.15, permissive screening tier — NOT 5% FDR controlled)."
        ),
    )
    k3.metric(
        "Watchlist / Monitor (Groups)",
        len(watch_rows),
        help="Monitor-only (store, issue) groups below the statistical escalation gate; no immediate incident intervention required.",
    )

    st.download_button(
        label="Export Action Brief CSV",
        data=_df_csv_bytes(
            [{k: v for k, v in r.items() if k not in {"verbatim_quotes", "supporting_record_ids"}} for r in rows]
        ),
        file_name="weekly_action_brief.csv",
        mime="text/csv",
    )

    tab_pol, tab_stat, tab_watch, tab_all = st.tabs(
        [
            f"Immediate Policy Review ({len(safety_rows)})",
            f"Statistical Operational Escalations ({len(stat_rows)})",
            f"Watchlist / Monitor ({len(watch_rows)})",
            f"All Monitored Items ({len(rows)})",
        ]
    )

    def _render_brief_list(
        subset: list[dict[str, Any]], *, max_items: int = 30, empty_msg: str, note: str = ""
    ) -> None:
        if note:
            st.caption(note)
        if not subset:
            st.info(empty_msg)
            return
        for item in subset[:max_items]:
            if item["disposition"] == "HIGH_SAFETY_REVIEW":
                badge = '<span class="vos-badge-safety">HIGH SAFETY REVIEW</span> <span class="vos-badge-unverified">UNVERIFIED</span>'
            elif item["disposition"] == "OPERATIONAL_ESCALATION":
                if item.get("final_severity") == "HIGH":
                    badge = '<span class="vos-badge-op">HIGH STAT ESCALATION (q<=0.05, 5% FDR)</span>'
                else:
                    badge = '<span class="vos-badge-op">MEDIUM STAT SCREENING (0.05&lt;q&lt;=0.15)</span>'
            else:
                badge = '<span class="vos-badge-watch">WATCHLIST / MONITOR</span>'
            with st.container(border=True):
                st.markdown(
                    f"**{html.escape(item['issue_type'])}** — Store `{html.escape(item['store_id'])}` ({html.escape(item['region'])}) &nbsp;|&nbsp; "
                    f"Owner: **{html.escape(item['owning_function'])}** &nbsp;|&nbsp; {badge}",
                    unsafe_allow_html=True,
                )
                pred_note = (
                    f" | Classifier Predicted Issue (preserved): `{item['pred_issue']}`"
                    if item.get("policy_domains")
                    else ""
                )
                st.caption(f"Origin: {item['signal_origin']}{pred_note} | Definition: {item['issue_description']}")
                if item.get("routing_problem"):
                    st.error(item["routing_problem"])
                if item.get("corroboration_warning"):
                    st.warning(item["corroboration_warning"])
                c1, c2, c3, c4 = st.columns(4)
                c1.write(f"**Severity:** {item['final_severity']} (model pred: {item['pred_severity']})")
                c2.write(
                    f"**Evidence Vol:** {item['evidence_volume']} (verified-distinct: {item['verified_distinct_count']}, rate: {item['exposure_normalized_rate']} / w_s)"
                )
                c3.write(
                    f"**Cls / Act / Corr:** {item['classification_confidence']} / "
                    f"{item['actionability_confidence']} / {item['corroboration_confidence']}"
                )
                c4.write(f"**Verification:** {item['verification_status']}")
                st.write(f"**Evidence Basis:** {item['evidence_basis']}")
                st.write(f"**Action Guidance:** {item['triage_guidance']}")
                if item["verbatim_quotes"]:
                    with st.expander(
                        f"Verbatim Quotes ({len(item['verbatim_quotes'])}) & Record IDs (Authorised Local Evidence)"
                    ):
                        for q in item["verbatim_quotes"]:
                            st.code(q, language=None)
                        st.caption(
                            f"Supporting Record IDs: {', '.join(item['supporting_record_ids'])} | "
                            "Metrics key — Cls: P(issue_type), Act: P(actionable), Corr: distinct-identity heuristic [0,1]."
                        )

    with tab_pol:
        _render_brief_list(
            safety_rows,
            empty_msg="Zero safety policy override alerts in the active filter slice.",
            note="Mandatory human verification items (`vol=1`); routed by `policy_domain_routing`, independent of ML issue prediction.",
        )
    with tab_stat:
        _render_brief_list(
            stat_rows,
            empty_msg="Zero multi-report statistical escalations triggered across HIGH (q_BY <= 0.05) or MEDIUM (0.05 < q_BY <= 0.15) tiers in this slice.",
            note=(
                "Only HIGH escalations (q_BY <= 0.05) carry the validated 5% BY FDR control guarantee; "
                "MEDIUM items (0.05 < q_BY <= 0.15) represent permissive secondary screening."
            ),
        )
    with tab_watch:
        _render_brief_list(
            watch_rows,
            empty_msg="No watchlist items match current filters.",
            note="Sub-threshold complaints tracked passively for corroboration — NOT active operational escalations.",
        )
    with tab_all:
        _render_brief_list(
            rows,
            empty_msg="No monitored items in the current filter slice.",
            note="Complete index across Policy Reviews, Statistical Escalations, and Monitor-Only Watchlist items (ordered by triage urgency).",
        )


def render_team_work_queues(workspace: DashboardWorkspace, fv: FilteredView) -> None:
    """Render Page C: Team queues separated into Action Required, Monitoring, and Suppressed Archive."""
    st.subheader("Team Work Queues")
    st.caption(
        "Operational triage queues segmented by owning team, separating actionable work from passive watchlist monitors "
        "and suppressed audit logs. Workflow stage and policy verification status are read-only reflections of pipeline outputs."
    )
    all_queues = build_all_team_queues(workspace, fv)
    unassigned_rows = all_queues.get(UNASSIGNED_TEAM_LABEL, [])
    if unassigned_rows:
        st.error(
            f"**{len(unassigned_rows)} queue item(s) lack a valid explicit team assignment.** "
            "Fix `configs/department_routing.yaml` instead of relying on arbitrary default routing."
        )

    ordered_teams = list(OWNING_TEAMS) + ([UNASSIGNED_TEAM_LABEL] if unassigned_rows else [])
    team_tab_labels = []
    for team in ordered_teams:
        t_rows = all_queues.get(team, [])
        t_active = sum(1 for r in t_rows if r["queue_bucket"] == "action_required")
        team_tab_labels.append(f"{team} ({t_active} action | {len(t_rows)} total)")
    tabs = st.tabs(team_tab_labels)

    def _render_queue_bucket(bucket_rows: list[dict[str, Any]], *, team: str, empty_msg: str) -> None:
        if not bucket_rows:
            st.info(empty_msg)
            return
        compact_df = pd.DataFrame(
            [
                {
                    "Store": r["store_id"],
                    "Issue Category": r["issue_type"],
                    "Disposition": r["statistical_disposition"],
                    "Workflow Stage": r["operational_workflow_status"],
                    "Policy Verification": r["policy_verification_status"],
                    "Severity": r["final_severity"],
                    "Evidence #": r["evidence_count"],
                    "Action Guidance": r["sla_target"],
                }
                for r in bucket_rows
            ]
        )
        st.dataframe(
            compact_df,
            width="stretch",
            hide_index=True,
            column_config={
                "Disposition": st.column_config.TextColumn(help="Level 1 statistical/policy disposition."),
                "Workflow Stage": st.column_config.TextColumn(
                    help="Derived operational triage state (no mutable UI write-back)."
                ),
                "Policy Verification": st.column_config.TextColumn(
                    help="Safety verification state applies only to policy alerts; statistical/suppressed items are N/A."
                ),
                "Evidence #": st.column_config.NumberColumn(
                    help="Eligible records supporting this group; see expander for verified-distinct vs candidate counts."
                ),
            },
        )
        with st.expander(f"Supporting Record Details — {team} ({len(bucket_rows)} groups)"):
            for r in bucket_rows[:25]:
                pred_note = (
                    f" | Classifier Pred (preserved): `{r['pred_issue']}` | Policy Domains: `{', '.join(r['policy_domains'])}`"
                    if r.get("policy_flag")
                    else ""
                )
                st.markdown(
                    f"- **{html.escape(r['escalation_id'])}** | `{html.escape(r['store_id'])}` ({html.escape(r['region'])}) | "
                    f"`{html.escape(r['issue_type'])}`{pred_note} | Latest: `{r['latest_date']}` | "
                    f"Verified Distinct: `{r['verified_distinct_count']}` / Dup Candidates: `{r['duplicate_candidate_count']}` | "
                    f"Channels: `{', '.join(r['channels'])}` | Records: `{', '.join(r['supporting_record_ids'][:6])}`"
                )
                if r.get("routing_problem"):
                    st.error(r["routing_problem"])
                if r.get("corroboration_warning"):
                    st.warning(r["corroboration_warning"])
                if r["sample_quote"]:
                    st.caption(f"Sample preview (PII-masked): {mask_pii_for_display(r['sample_quote'])}")

    for tab, team in zip(tabs, ordered_teams):
        with tab:
            q_rows = all_queues.get(team, [])
            if not q_rows:
                st.info(f"No items assigned to {team} in the current filter slice.")
                continue

            action_rows = [r for r in q_rows if r["queue_bucket"] == "action_required"]
            watch_rows = [r for r in q_rows if r["queue_bucket"] == "monitoring"]
            supp_rows = [r for r in q_rows if r["queue_bucket"] == "suppressed_archive"]

            c1, c2, c3 = st.columns(3)
            c1.metric(
                "Action Required (Groups/Alerts)",
                len(action_rows),
                help="HIGH_SAFETY_REVIEW alerts + corroborated OPERATIONAL_ESCALATION groups.",
            )
            c2.metric(
                "Monitoring (Watchlist Groups)", len(watch_rows), help="Monitor-only groups below the escalation gate."
            )
            c3.metric(
                "Suppressed Archive (Groups)",
                len(supp_rows),
                help="Non-actionable or filtered praise noise kept for audit only.",
            )

            sub_act, sub_mon, sub_supp = st.tabs(
                [
                    f"Action Required ({len(action_rows)})",
                    f"Monitoring ({len(watch_rows)})",
                    f"Suppressed Archive ({len(supp_rows)})",
                ]
            )
            with sub_act:
                _render_queue_bucket(
                    action_rows,
                    team=team,
                    empty_msg=f"No urgent safety or statistical escalation items currently in {team}'s Action Required queue.",
                )
            with sub_mon:
                _render_queue_bucket(
                    watch_rows,
                    team=team,
                    empty_msg=f"No watchlist monitor groups assigned to {team} in this filter slice.",
                )
            with sub_supp:
                st.caption(
                    "Audit archive only: suppressed records do NOT require incident triage or human safety verification."
                )
                _render_queue_bucket(
                    supp_rows,
                    team=team,
                    empty_msg=f"No suppressed audit groups assigned to {team} in this filter slice.",
                )

            st.download_button(
                label=f"Export {team} Full Audit CSV",
                data=_df_csv_bytes(q_rows),
                file_name=f"queue_{safe_filename_token(team.lower(), fallback='team')}.csv",
                mime="text/csv",
                key=f"dl_{team}",
            )


def render_safety_policy_centre(workspace: DashboardWorkspace, fv: FilteredView) -> None:
    """Render Page D: Prominent Safety and Policy Review Centre showing UNVERIFIED automated flags."""
    st.subheader("Safety & Policy Review Centre")
    st.markdown(
        '<div class="vos-safety-banner"><strong>MANDATORY SAFETY TRIAGE NOTICE (UNVERIFIED AUTOMATED FLAGS):</strong> '
        "Records surfaced here matched deterministic safety, allergen, hygiene, or staff-misconduct patterns and are "
        "retained regardless of single-report volume (`vol=1`). An automated match is marked <strong>UNVERIFIED</strong> "
        "and is <strong>NOT</strong> a confirmed real-world incident until reviewed by an operations/safety specialist.</div>",
        unsafe_allow_html=True,
    )

    all_safety = build_safety_centre_rows(workspace, fv)
    if not all_safety:
        st.success("Zero policy-flagged records in the current filter slice.")
        return

    cat_filter = st.multiselect(
        "Filter by Policy Trigger Domain",
        options=list(POLICY_CATEGORIES),
        default=list(POLICY_CATEGORIES),
    )
    filtered_safety = [
        r for r in all_safety if any(c in set(cat_filter) for c in r["matched_categories"]) or not cat_filter
    ]

    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric(
        "Safety Alerts",
        len(filtered_safety),
        help="Individual records triggering deterministic safety policy guardrails.",
    )
    m2.metric("Physical Safety", sum("physical_safety" in r["matched_categories"] for r in filtered_safety))
    m3.metric("Allergens", sum("allergens" in r["matched_categories"] for r in filtered_safety))
    m4.metric("Hygiene", sum("hygiene" in r["matched_categories"] for r in filtered_safety))
    m5.metric("Staff Misconduct", sum("staff_misconduct" in r["matched_categories"] for r in filtered_safety))

    table_df = pd.DataFrame(
        [
            {
                "Record ID": r["record_id"],
                "Timestamp": r["timestamp"].strftime("%Y-%m-%d %H:%M"),
                "Store": r["store_id"],
                "Policy Categories": ", ".join(r["matched_categories"]),
                "Matched Spans": ", ".join(r["matched_spans"]),
                "Classifier Pred": r["pred_issue"],
                "Policy Owner": r["owning_function"],
                "Verification": r["verification_status"],
                "Quoted/Denial": r["is_quoted_or_denial"],
            }
            for r in filtered_safety
        ]
    )
    st.dataframe(
        table_df,
        width="stretch",
        hide_index=True,
        column_config={
            "Classifier Pred": st.column_config.TextColumn(
                help="Original ML classifier issue prediction preserved separately from policy routing."
            ),
            "Policy Owner": st.column_config.TextColumn(
                help="Owner resolved via configurable `policy_domain_routing` in department_routing.yaml."
            ),
        },
    )

    st.download_button(
        label="Export Safety Review Queue CSV",
        data=_df_csv_bytes(filtered_safety),
        file_name="safety_policy_review.csv",
        mime="text/csv",
    )

    for r in filtered_safety[:25]:
        with st.container(border=True):
            st.markdown(
                f"**{html.escape(r['record_id'])}** | Store `{html.escape(r['store_id'])}` ({html.escape(r['region'])}) | Channel `{html.escape(r['source_channel'])}` | "
                f"{r['timestamp'].strftime('%Y-%m-%d %H:%M')} &nbsp;|&nbsp; "
                f"<span class='vos-badge-unverified'>{r['verification_status']}</span>",
                unsafe_allow_html=True,
            )
            st.write(
                f"**Policy Domains:** `{', '.join(r['matched_categories'])}` -> **Owner:** `{r['owning_function']}` (`{r['routed_issue']}`) | "
                f"**Classifier Pred (preserved):** `{r['pred_issue']}` | **Trigger Spans:** `{', '.join(r['matched_spans'])}`"
            )
            st.caption(f"Triage Guidance: {r['sla_target']}")
            if r["is_quoted_or_denial"] or r["is_hypothetical"]:
                st.caption(
                    f"Context flags -> Quoted/Staff Denial Detected: {r['is_quoted_or_denial']} | "
                    f"Hypothetical Framing: {r['is_hypothetical']}"
                )
            st.code(r["raw_text"], language=None)


def render_issue_evidence_drilldown(workspace: DashboardWorkspace, fv: FilteredView) -> None:
    """Render Page E: Source-level record inspection with separated provenance & Store-Issue hypothesis q_BY."""
    st.subheader("Issue Investigation & Evidence Drill-Down")
    st.caption(
        "Confidential Local Investigation View: Original `raw_text` is preserved verbatim locally for "
        "authorised operational/safety triage and is never sent to external APIs or telemetry."
    )
    if not fv.raw_records:
        st.info("No records match current sidebar filters.")
        return

    avail_issues = sorted(set(fv.record_effective_issue.values()))
    avail_stores = sorted({r.store_id for r in fv.raw_records})

    c1, c2, c3 = st.columns([1.2, 1.0, 1.0])
    selected_issue = c1.selectbox("Inspect Issue Category", options=["ALL", *avail_issues], index=0)
    selected_store = c2.selectbox("Inspect Store", options=["ALL", *avail_stores], index=0)
    provenance_only = c3.selectbox(
        "Provenance Scope",
        options=["All Records", "Counting Eligible Only", "Candidates & Excluded Copies"],
        index=0,
    )

    rows = build_issue_evidence_rows(workspace, fv, issue_filter=selected_issue, store_filter=selected_store)
    if provenance_only == "Counting Eligible Only":
        rows = [r for r in rows if r["eligible_for_counting"]]
    elif provenance_only == "Candidates & Excluded Copies":
        rows = [r for r in rows if r["duplicate_candidate_flag"] or not r["eligible_for_counting"]]

    st.caption(
        f"Matching records: {len(rows)} | Provenance separation: `Volume Eligible` (`DUPLICATE_CANDIDATE` retained conservatively) vs "
        "`Confirmed Indep.` (requires verified distinct identity). `Store–Issue q_BY` belongs to the (Store × Pred Issue) hypothesis over the evaluation horizon, NOT an individual message."
    )

    if not rows:
        st.info("No source records match these drill-down criteria.")
        return

    summary_df = pd.DataFrame(
        [
            {
                "Record ID": r["record_id"],
                "Date": r["timestamp"].strftime("%m-%d %H:%M"),
                "Store": r["store_id"],
                "Routed Issue": r["effective_issue"],
                "Dedup Status": r["dedup_status"],
                "Volume Eligible": r["volume_eligible"],
                "Confirmed Indep.": r["confirmed_independent_corroboration"],
                "Disposition": r["routing_disposition"],
                "Store–Issue q_BY": r["anomaly_q_by"],
            }
            for r in rows[:200]
        ]
    )
    st.dataframe(
        summary_df,
        width="stretch",
        hide_index=True,
        column_config={
            "Volume Eligible": st.column_config.CheckboxColumn(
                help="Whether record enters statistical volume counting (`eligible_for_counting`). True for UNIQUE, INDEPENDENT_IDENTICAL, and conservatively retained DUPLICATE_CANDIDATE; False for confirmed duplicates & cross-channel copies."
            ),
            "Confirmed Indep.": st.column_config.CheckboxColumn(
                help="Whether record carries verified distinct identity/corroboration. False for unverified `DUPLICATE_CANDIDATE` records lacking sender/message IDs."
            ),
            "Store–Issue q_BY": st.column_config.NumberColumn(
                format="%.5f",
                help="Benjamini–Yekutieli FDR-adjusted q-value for the (Store × Pred Issue) hypothesis across the evaluation horizon — NOT an individual message p-value. See Linked Hypothesis Summary below.",
            ),
        },
    )

    hyp_seen: dict[str, dict[str, Any]] = {}
    for r in rows:
        h_key = r["store_issue_hypothesis"]
        if r["anomaly_q_by"] is not None and h_key not in hyp_seen:
            hyp_seen[h_key] = {
                "Store–Issue Hypothesis": h_key,
                "Horizon Window": r["anomaly_horizon_window"],
                "Obs Count": r["anomaly_observed_horizon_count"],
                "Confirmed Indep. Count": r["anomaly_independent_report_count"],
                "CUSUM Max": r["anomaly_cusum_max"],
                "Burst Horizon p": r["anomaly_burst_p"],
                "Store–Issue q_BY": r["anomaly_q_by"],
            }
    if hyp_seen:
        with st.expander(f"Linked Store–Issue Hypothesis Group Summary ({len(hyp_seen)} tested store×issue pairs)"):
            st.caption(
                "Each row is one hypothesis in the Benjamini–Yekutieli family (store × predicted issue over the evaluation horizon), "
                "linking all individual messages in that group to the shared `Store–Issue q_BY`."
            )
            st.dataframe(
                pd.DataFrame(
                    sorted(hyp_seen.values(), key=lambda x: (x["Store–Issue q_BY"], x["Store–Issue Hypothesis"]))
                ),
                width="stretch",
                hide_index=True,
            )

    st.download_button(
        label="Export Filtered Evidence CSV",
        data=_df_csv_bytes(rows),
        file_name="evidence_drilldown.csv",
        mime="text/csv",
    )

    page_size = 15
    total_pages = max(1, (len(rows) + page_size - 1) // page_size)
    page_num = st.number_input("Evidence Card Page", min_value=1, max_value=total_pages, value=1, step=1)
    start_i = (int(page_num) - 1) * page_size
    for r in rows[start_i : start_i + page_size]:
        title = (
            f"{r['record_id']} | {r['store_id']} ({r['region']}) | {r['effective_issue']} | "
            f"{r['dedup_status']} | {r['routing_disposition']}"
        )
        with st.expander(title, expanded=(len(rows) <= 5)):
            if r["duplicate_candidate_flag"]:
                st.warning(
                    "Unverified Same-Channel Repeat Candidate (`DUPLICATE_CANDIDATE`): retained for statistical volume only; NOT confirmed independent corroboration."
                )
            elif not r["eligible_for_counting"]:
                st.info(f"Excluded from statistical event counting (`Volume Eligible=False`): {r['dedup_reason']}")
            st.markdown("**Original Raw Text (`raw_text` preserved):**")
            st.code(r["raw_text"], language=None)
            st.markdown("**Normalised Text (`norm_text`):**")
            st.text(r["norm_text"])
            d1, d2, d3 = st.columns(3)
            d1.write(
                f"**Classifier Issue:** `{r['pred_issue']}` (Cls conf `{r['issue_confidence']}`)\n\n"
                f"**Routed Category:** `{r['effective_issue']}` | **Channel:** `{r['source_channel']}`\n\n"
                f"**Severity:** `{r['pred_severity']}` | **Actionable:** `{r['pred_actionable']}` (Act prob `{r['actionability_prob']}`)\n\n"
                f"**Languages:** `{r['detected_languages'] or 'en'}`"
            )
            d2.write(
                f"**Provenance:** {r['dedup_provenance_label']}\n\n"
                f"**Volume Eligible:** `{r['volume_eligible']}` | **Confirmed Indep.:** `{r['confirmed_independent_corroboration']}`\n\n"
                f"**Canonical ID:** `{r['canonical_record_id']}` | **Group:** `{r['dedup_group_id']}`\n\n"
                f"**Policy Flag:** `{r['policy_flag']}` ({r['policy_spans'] or 'none'})"
            )
            d3.write(
                f"**Hypothesis:** `{r['store_issue_hypothesis']}` (`{r['anomaly_horizon_window']}`)\n\n"
                f"**Group Stats:** Store–Issue q_BY=`{r['anomaly_q_by']}` | CUSUM M=`{r['anomaly_cusum_max']}` | Burst p=`{r['anomaly_burst_p']}`\n\n"
                f"**Routing:** `{r['routing_disposition']}` -> `{r['owning_function']}` (`{r['verification_status']}`)\n\n"
                f"**Action Guidance:** {r['sla_target']}"
            )


def render_store_issue_trends(workspace: DashboardWorkspace, fv: FilteredView) -> None:
    """Render Page F: Exposure-normalized store metrics, daily timeline, and anomaly evidence."""
    st.subheader("Store & Issue Trends")
    if not fv.raw_records and not fv.anomaly_signals:
        st.info("No records or statistical signals match the active filters.")
        return

    tables = build_store_issue_trend_tables(workspace, fv)
    store_rows = tables["store_rows"]
    timeline_rows = tables["timeline_rows"]
    anomaly_rows = tables["anomaly_rows"]

    st.markdown("#### Exposure-Normalized Store Rate vs. Store Format")
    st.caption(
        "Units: Actionable reports divided by relative exposure weight `w_s` (`store_size / cohort mean store_size`), "
        "so express outlets and flagship hypermarkets are compared on an equal exposure scale rather than raw volume."
    )
    if store_rows:
        st_df = pd.DataFrame(store_rows)
        chart = (
            alt.Chart(st_df)
            .mark_bar()
            .encode(
                y=alt.Y("store_id:N", sort="-x", title="Store", axis=alt.Axis(labelLimit=180)),
                x=alt.X("exposure_normalized_actionable:Q", title="Actionable Reports / Exposure Weight (w_s)"),
                color=alt.Color("store_format:N", title="Format"),
                tooltip=[
                    "store_id",
                    "region",
                    "store_format",
                    "store_size",
                    "exposure_weight",
                    "actionable_count",
                    "exposure_normalized_actionable",
                    "safety_triggers",
                ],
            )
            .properties(height=max(220, min(480, len(store_rows) * 28)))
        )
        st.altair_chart(chart, width="stretch")

        compact_store_df = pd.DataFrame(
            [
                {
                    "Store": r["store_id"],
                    "Region": r["region"],
                    "Format": r["store_format"],
                    "Size Proxy": r["store_size"],
                    "Weight (w_s)": r["exposure_weight"],
                    "Actionable #": r["actionable_count"],
                    "Safety Alerts": r["safety_triggers"],
                    "Actionable Rate (/ w_s)": r["exposure_normalized_actionable"],
                }
                for r in store_rows
            ]
        )
        st.dataframe(
            compact_store_df,
            width="stretch",
            hide_index=True,
            column_config={
                "Weight (w_s)": st.column_config.NumberColumn(
                    format="%.3f", help="store_size divided by cohort mean store_size."
                ),
                "Actionable Rate (/ w_s)": st.column_config.NumberColumn(
                    format="%.3f", help="Actionable reports divided by exposure weight w_s."
                ),
            },
        )
        with st.expander("Detailed Store Counts & Exposure Breakdown"):
            st.dataframe(st_df, width="stretch", hide_index=True)

    st.markdown("#### Daily Emerging Issue Timeline (Exposure-Normalized)")
    if not timeline_rows:
        st.info("No actionable non-praise operational events in the filtered timeline.")
    else:
        tl_df = pd.DataFrame(timeline_rows)
        issue_totals = (
            tl_df.groupby("issue_type", as_index=False)["actionable_count"]
            .sum()
            .sort_values(["actionable_count", "issue_type"], ascending=[False, True])
        )
        ordered_tl_issues = issue_totals["issue_type"].tolist()

        tc1, tc2 = st.columns([1.0, 2.0])
        top_mode = tc1.selectbox(
            "Timeline Series Scope",
            options=["Top 5 Issues by Volume", "Top 3 Issues by Volume", "All Issue Categories"],
            index=0,
        )
        default_cats = (
            ordered_tl_issues[:5]
            if top_mode.startswith("Top 5")
            else (ordered_tl_issues[:3] if top_mode.startswith("Top 3") else ordered_tl_issues)
        )
        chosen_tl_issues = tc2.multiselect(
            "Select Issue Categories",
            options=ordered_tl_issues,
            default=default_cats,
        )
        active_tl_df = tl_df[tl_df["issue_type"].isin(chosen_tl_issues)] if chosen_tl_issues else tl_df.iloc[0:0]
        if active_tl_df.empty:
            st.info("Select one or more issue categories above to plot the daily timeline.")
        else:
            line = (
                alt.Chart(active_tl_df)
                .mark_line(point=True)
                .encode(
                    x=alt.X("date:T", title="Date"),
                    y=alt.Y("exposure_normalized_count:Q", title="Actionable Rate (rep / w_s)"),
                    color=alt.Color(
                        "issue_type:N",
                        title="Issue Category",
                        legend=alt.Legend(orient="bottom", columns=3, labelLimit=320, symbolLimit=30),
                    ),
                    tooltip=["date", "issue_type", "actionable_count", "exposure_normalized_count"],
                )
                .properties(height=320)
            )
            st.altair_chart(line, width="stretch")

    st.markdown("#### Statistical Anomaly Evidence (`Gamma-Poisson + CUSUM + NegBin + BY`)")
    if not anomaly_rows:
        st.info("No anomaly signals match the selected region/store/issue filters.")
    else:
        st.caption(
            "Each row represents one (store × issue) hypothesis across the evaluation horizon. "
            "`Store–Issue q_BY` adjusts across all S×K tested store×issue hypotheses simultaneously."
        )
        anom_compact = pd.DataFrame(
            [
                {
                    "Store": r["store_id"],
                    "Region": r["region"],
                    "Issue Category": r["issue_type"],
                    "Horizon Obs": r["observed_horizon_count"],
                    "Indep. Reports": r["independent_report_count"],
                    "Exp / Day": r["expected_rate_daily"],
                    "CUSUM Max": r["cusum_max_stat"],
                    "Burst p": r["burst_horizon_p_value"],
                    "Store–Issue q_BY": r["by_adjusted_q"],
                    "Cold-Start": r["cold_start_status"],
                }
                for r in anomaly_rows[:100]
            ]
        )
        st.dataframe(
            anom_compact,
            width="stretch",
            hide_index=True,
            column_config={
                "Exp / Day": st.column_config.NumberColumn(
                    format="%.4f", help="Empirical Bayes Gamma-Poisson expected daily count scaled by w_s."
                ),
                "Burst p": st.column_config.NumberColumn(
                    format="%.5f", help="Simes-adjusted horizon Negative Binomial posterior predictive burst p-value."
                ),
                "Store–Issue q_BY": st.column_config.NumberColumn(
                    format="%.5f", help="Benjamini–Yekutieli FDR-adjusted q-value across the full store×issue family."
                ),
            },
        )
        with st.expander("Full Statistical Diagnostics & Baseline Provenance"):
            st.dataframe(pd.DataFrame(anomaly_rows[:100]), width="stretch", hide_index=True)
        st.download_button(
            label="Export Anomaly Evidence CSV",
            data=_df_csv_bytes(anomaly_rows),
            file_name="anomaly_signals.csv",
            mime="text/csv",
        )


def render_regional_pdf_export(workspace: DashboardWorkspace) -> None:
    """Render Page G: Regional PDF brief preview and ReportLab download reusing frozen exporter."""
    st.subheader("Regional PDF Export")
    st.caption(
        "Generates the 1-page landscape brief using `build_regional_summary` and `export_regional_brief_pdf`, "
        "sharing the canonical trend classification and issue attribution used by Regional Overview."
    )
    regions = sorted({s.region for s in workspace.stores})
    if not regions:
        st.info("No regions present in store master.")
        return

    c1, c2 = st.columns(2)
    selected_region = c1.selectbox("Select Region", options=regions, index=0)
    min_d = workspace.min_timestamp.date() if workspace.min_timestamp else datetime.now().date()
    max_d = workspace.max_timestamp.date() if workspace.max_timestamp else datetime.now().date()
    cutoff_date = c2.date_input("Reporting Period End Date", value=max_d, min_value=min_d, max_value=max_d)
    period_end = (
        workspace.max_timestamp
        if (workspace.max_timestamp is not None and cutoff_date == max_d)
        else datetime.combine(cutoff_date, dt_time(23, 59, 59))
    )

    pdf_bytes, summary = generate_region_pdf_bytes(workspace, selected_region, period_end=period_end)

    st.download_button(
        label=f"Download {selected_region} Regional Brief PDF",
        data=pdf_bytes,
        file_name=f"regional_brief_{safe_filename_token(selected_region, fallback='region')}_{cutoff_date.isoformat()}.pdf",
        mime="application/pdf",
        type="primary",
    )

    counts = summary.get("disposition_counts", {})
    p1, p2, p3, p4 = st.columns(4)
    p1.metric(
        "Policy Reviews (Alerts)",
        counts.get("HIGH_SAFETY_REVIEW", 0),
        help="Individual vol=1 safety alerts in this region.",
    )
    p2.metric(
        "Op Escalations (Groups)",
        counts.get("OPERATIONAL_ESCALATION", 0),
        help="Corroborated (store, issue) escalation groups in this region.",
    )
    p3.metric(
        "Watchlist (Groups)", counts.get("WATCHLIST", 0), help="Monitor-only (store, issue) groups in this region."
    )
    p4.metric(
        "Suppressed (Groups)", counts.get("SUPPRESSED", 0), help="Suppressed (store, issue) groups in this region."
    )

    curr_w = str(summary.get("current_window_start", ""))[:10]
    prev_w = str(summary.get("previous_window_start", ""))[:10]
    if curr_w and prev_w:
        st.caption(
            f"Reporting window: {curr_w}..{str(summary['horizon_end'])[:10]} vs prior comparison window: {prev_w}..{curr_w} | "
            f"Rate units: {summary.get('rate_units', 'eligible reports / w_s')}"
        )

    st.markdown("#### PDF Content Preview — Top 5 Regional Issues")
    top5 = summary.get("top5_issues", [])
    if not top5:
        st.info("No issues recorded for this region/period.")
    else:
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Issue Category": row["issue_type"],
                        "Owner": row["owner"],
                        "Severity": row["severity"],
                        "Verification": row["verification"],
                        "Trend (WoW)": row["trend"],
                        "Stores": ", ".join(row["affected_stores"]),
                        "Quote": mask_pii_for_display(row["quotes"][0]) if row["quotes"] else "",
                    }
                    for row in top5
                ]
            ),
            width="stretch",
            hide_index=True,
        )
