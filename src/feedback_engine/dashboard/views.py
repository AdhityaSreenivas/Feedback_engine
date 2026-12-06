"""Modular Streamlit rendering views for the Voice-of-Store operations control room."""

from __future__ import annotations

from datetime import datetime, time as dt_time
import html
import io
from typing import Any

import altair as alt
import pandas as pd
import streamlit as st

from feedback_engine.dashboard.data_loader import (
    DashboardWorkspace,
    generate_region_pdf_bytes,
)
from feedback_engine.security import (
    mask_pii_for_display,
    safe_filename_token,
    sanitize_rows_for_csv,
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
    cols[0].metric("Records Processed", metrics["total_records"], help="Total filtered raw feedback records across all 4 channels.")
    cols[1].metric("Stores Covered", metrics["distinct_stores"], help="Distinct stores with >=1 record in the active slice.")
    cols[2].metric("High Safety Reviews", metrics["high_safety_reviews"], help="Vol=1 safety/allergen/hygiene/misconduct policy triggers (UNVERIFIED until human triage).")
    cols[3].metric("Operational Escalations", metrics["operational_escalations"], help="Multi-report statistically corroborated anomalies (q_BY <= 0.15).")
    cols[4].metric("Watchlist Issues", metrics["watchlist_issues"], help="Isolated or sub-threshold complaints monitored without triggering escalation.")
    cols[5].metric("Suppressed Records", metrics["suppressed_records"], help="Low-actionability or non-operational noise filtered from escalations.")

    fresh_min = metrics["min_timestamp"].strftime("%Y-%m-%d %H:%M") if metrics["min_timestamp"] else "N/A"
    fresh_max = metrics["max_timestamp"].strftime("%Y-%m-%d %H:%M") if metrics["max_timestamp"] else "N/A"
    bval = workspace.baseline_validation
    st.caption(
        f"Data freshness (filtered window): {fresh_min} to {fresh_max} | "
        f"Confirmed/Copy duplicates excluded from counting: {metrics['duplicate_excluded_records']} | "
        f"Unverified repeat candidates retained conservatively: {metrics['duplicate_candidate_records']} | "
        f"Pre-horizon OOS baseline validation (Poisson deviance={bval.get('mean_poisson_deviance', 0.0):.4f}, n={int(bval.get('n_obs', 0))})"
    )

    c_left, c_right = st.columns([1.05, 1.25])
    with c_left:
        st.markdown("#### Distribution Across Owning Teams")
        team_rows = [
            {
                "Owning Team": t,
                "Safety Reviews": metrics["team_distribution"][t]["safety_reviews"],
                "Op Escalations": metrics["team_distribution"][t]["escalations"],
                "Watchlist": metrics["team_distribution"][t]["watchlist"],
                "Total Records": metrics["team_distribution"][t]["records"],
            }
            for t in OWNING_TEAMS
        ]
        team_df = pd.DataFrame(team_rows)
        chart_df = team_df.melt(
            id_vars=["Owning Team"],
            value_vars=["Safety Reviews", "Op Escalations", "Watchlist"],
            var_name="Alert Type",
            value_name="Count",
        )
        chart = (
            alt.Chart(chart_df)
            .mark_bar()
            .encode(
                x=alt.X("Owning Team:N", sort=list(OWNING_TEAMS), axis=alt.Axis(labelAngle=0)),
                y=alt.Y("Count:Q", title="Escalation / Monitor Groups"),
                color=alt.Color(
                    "Alert Type:N",
                    scale=alt.Scale(
                        domain=["Safety Reviews", "Op Escalations", "Watchlist"],
                        range=["#991B1B", "#D97706", "#0284C7"],
                    ),
                ),
                tooltip=["Owning Team", "Alert Type", "Count"],
            )
            .properties(height=270)
        )
        st.altair_chart(chart, width="stretch")
        st.dataframe(team_df, width="stretch", hide_index=True)

    with c_right:
        st.markdown("#### Top Emerging Issues (Exposure-Normalized Ranking)")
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
                        "Op Esc": r["op_escalation_count"],
                        "Watch": r["watchlist_count"],
                        "Stores": r["store_count"],
                        "Exp-Norm Rate": r["exposure_weighted_rate"],
                        "Min q_BY": r["min_q_by"],
                    }
                    for r in top_issues[:10]
                ]
            )
            st.dataframe(disp_df, width="stretch", hide_index=True)

    st.markdown("#### Week-over-Week Trend Comparison")
    if not metrics["wow_available"]:
        st.info(metrics["wow_reason"])
    else:
        st.caption(metrics["wow_reason"])
        wow_df = pd.DataFrame(metrics["wow_trends"][:12])
        st.dataframe(wow_df, width="stretch", hide_index=True)


def render_weekly_action_brief(workspace: DashboardWorkspace, fv: FilteredView) -> None:
    """Render Page B: Operational Weekly Action Brief with explicit origin separation."""
    st.subheader("Weekly Action Brief")
    st.caption(
        "Prioritized operational action items distinguishing volume=1 deterministic safety policy overrides "
        "from Gamma-Poisson / CUSUM / NegBin statistical anomalies and sub-threshold watchlist monitors."
    )
    rows = build_weekly_action_brief_rows(workspace, fv)
    if not rows:
        st.info("No HIGH_SAFETY_REVIEW, OPERATIONAL_ESCALATION, or WATCHLIST items match the active filters.")
        return

    safety_rows = [r for r in rows if r["disposition"] == "HIGH_SAFETY_REVIEW"]
    stat_rows = [r for r in rows if r["disposition"] == "OPERATIONAL_ESCALATION"]
    watch_rows = [r for r in rows if r["disposition"] == "WATCHLIST"]

    k1, k2, k3 = st.columns(3)
    k1.metric("Policy Safety Overrides (Vol=1, Unverified)", len(safety_rows))
    k2.metric("Statistical Operational Escalations", len(stat_rows))
    k3.metric("Watchlist Monitors", len(watch_rows))

    st.download_button(
        label="Export Action Brief CSV",
        data=_df_csv_bytes([{k: v for k, v in r.items() if k not in {"verbatim_quotes", "supporting_record_ids"}} for r in rows]),
        file_name="weekly_action_brief.csv",
        mime="text/csv",
    )

    tab_all, tab_pol, tab_stat = st.tabs(
        [f"All Priority Items ({len(rows)})", f"Policy Overrides ({len(safety_rows)})", f"Statistical Anomalies ({len(stat_rows)})"]
    )

    def _render_brief_list(subset: list[dict[str, Any]], max_items: int = 30) -> None:
        if not subset:
            st.info("No items in this category for the active filter slice.")
            return
        for item in subset[:max_items]:
            badge = (
                '<span class="vos-badge-safety">HIGH SAFETY REVIEW</span> <span class="vos-badge-unverified">UNVERIFIED</span>'
                if item["disposition"] == "HIGH_SAFETY_REVIEW"
                else (
                    '<span class="vos-badge-op">STATISTICAL ESCALATION</span>'
                    if item["disposition"] == "OPERATIONAL_ESCALATION"
                    else '<span class="vos-badge-watch">WATCHLIST</span>'
                )
            )
            with st.container(border=True):
                st.markdown(
                    f"**{html.escape(item['issue_type'])}** — Store `{html.escape(item['store_id'])}` ({html.escape(item['region'])}) &nbsp;|&nbsp; "
                    f"Owner: **{html.escape(item['owning_function'])}** &nbsp;|&nbsp; {badge}",
                    unsafe_allow_html=True,
                )
                st.caption(f"Origin: {item['signal_origin']} | Definition: {item['issue_description']}")
                if item.get("routing_problem"):
                    st.error(item["routing_problem"])
                if item.get("corroboration_warning"):
                    st.warning(item["corroboration_warning"])
                c1, c2, c3, c4 = st.columns(4)
                c1.write(f"**Severity:** {item['final_severity']} (model pred: {item['pred_severity']})")
                c2.write(
                    f"**Evidence Vol:** {item['evidence_volume']} (verified-distinct: {item['verified_distinct_count']}, exp-norm: {item['exposure_normalized_rate']})"
                )
                c3.write(
                    f"**Conf (Cls/Act/Corr):** {item['classification_confidence']} / "
                    f"{item['actionability_confidence']} / {item['corroboration_confidence']}"
                )
                c4.write(f"**Verification:** {item['verification_status']}")
                st.write(f"**Evidence Basis:** {item['evidence_basis']}")
                st.write(f"**Grounded SLA Action:** {item['recommended_sla_action']}")
                if item["verbatim_quotes"]:
                    with st.expander(f"Verbatim Quotes ({len(item['verbatim_quotes'])}) & Record IDs (Authorised Local Evidence)"):
                        for q in item["verbatim_quotes"]:
                            st.code(q, language=None)
                        st.caption(f"Supporting Record IDs: {', '.join(item['supporting_record_ids'])}")

    with tab_all:
        _render_brief_list(rows)
    with tab_pol:
        _render_brief_list(safety_rows)
    with tab_stat:
        _render_brief_list(stat_rows)


def render_team_work_queues(workspace: DashboardWorkspace, fv: FilteredView) -> None:
    """Render Page C: Separate work queues for all five teams plus explicit unassigned problem bucket."""
    st.subheader("Team Work Queues")
    st.caption("Operational triage queues segmented by the five RT-05 functional owners (unmapped items surface explicitly rather than hiding).")
    all_queues = build_all_team_queues(workspace, fv)
    unassigned_rows = all_queues.get(UNASSIGNED_TEAM_LABEL, [])
    if unassigned_rows:
        st.error(
            f"**{len(unassigned_rows)} queue item(s) lack a valid explicit team assignment.** "
            "Fix `configs/department_routing.yaml` instead of relying on arbitrary default routing."
        )

    ordered_teams = list(OWNING_TEAMS) + ([UNASSIGNED_TEAM_LABEL] if unassigned_rows else [])
    tabs = st.tabs([f"{team} ({len(all_queues.get(team, []))})" for team in ordered_teams])

    for tab, team in zip(tabs, ordered_teams):
        with tab:
            q_rows = all_queues.get(team, [])
            if not q_rows:
                st.info(f"No items assigned to {team} in the current filter slice.")
                continue

            active_n = sum(1 for r in q_rows if r["disposition"] in {"HIGH_SAFETY_REVIEW", "OPERATIONAL_ESCALATION"})
            watch_n = sum(1 for r in q_rows if r["disposition"] == "WATCHLIST")
            supp_n = sum(1 for r in q_rows if r["disposition"] == "SUPPRESSED")
            c1, c2, c3 = st.columns(3)
            c1.metric("Actionable / Safety Queue", active_n)
            c2.metric("Watchlist Items", watch_n)
            c3.metric("Suppressed Items", supp_n)

            summary_df = pd.DataFrame(
                [
                    {
                        "Escalation ID": r["escalation_id"],
                        "Store": r["store_id"],
                        "Region": r["region"],
                        "Issue": r["issue_type"],
                        "Disposition": r["disposition"],
                        "Severity": r["final_severity"],
                        "Status": r["verification_status"],
                        "Evidence #": r["evidence_count"],
                        "Verified Distinct #": r["verified_distinct_count"],
                        "Dup Candidates #": r["duplicate_candidate_count"],
                        "Latest": r["latest_date"],
                        "SLA": r["sla_target"],
                    }
                    for r in q_rows
                ]
            )
            st.dataframe(summary_df, width="stretch", hide_index=True)

            st.download_button(
                label=f"Export {team} Queue CSV",
                data=_df_csv_bytes(q_rows),
                file_name=f"queue_{safe_filename_token(team.lower(), fallback='team')}.csv",
                mime="text/csv",
                key=f"dl_{team}",
            )

            with st.expander(f"Supporting Record Details for {team} ({len(q_rows)} groups)"):
                for r in q_rows[:25]:
                    st.markdown(
                        f"- **{html.escape(r['escalation_id'])}** | `{html.escape(r['store_id'])}` ({html.escape(r['region'])}) | "
                        f"`{html.escape(r['issue_type'])}` | `{r['disposition']}` | Channels: `{', '.join(r['channels'])}` | "
                        f"Records: `{', '.join(r['supporting_record_ids'][:6])}`"
                    )
                    if r.get("routing_problem"):
                        st.error(r["routing_problem"])
                    if r.get("corroboration_warning"):
                        st.warning(r["corroboration_warning"])
                    if r["sample_quote"]:
                        st.caption(f"Sample preview (PII-masked): {mask_pii_for_display(r['sample_quote'])}")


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
        r for r in all_safety
        if any(c in set(cat_filter) for c in r["matched_categories"]) or not cat_filter
    ]

    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Total Safety Flags", len(filtered_safety))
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
                "Region": r["region"],
                "Channel": r["source_channel"],
                "Policy Categories": ", ".join(r["matched_categories"]),
                "Matched Spans": ", ".join(r["matched_spans"]),
                "Status": r["verification_status"],
                "Human Review": "Required" if r["requires_human_review"] else "No",
                "Owner": r["owning_function"],
                "Quoted/Denial": r["is_quoted_or_denial"],
            }
            for r in filtered_safety
        ]
    )
    st.dataframe(table_df, width="stretch", hide_index=True)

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
                f"**Domains:** `{', '.join(r['matched_categories'])}` | **Trigger Spans:** `{', '.join(r['matched_spans'])}` | "
                f"**Owner:** {r['owning_function']} | **SLA:** {r['sla_target']}"
            )
            if r["is_quoted_or_denial"] or r["is_hypothetical"]:
                st.caption(
                    f"Context flags -> Quoted/Staff Denial Detected: {r['is_quoted_or_denial']} | "
                    f"Hypothetical Framing: {r['is_hypothetical']}"
                )
            st.code(r["raw_text"], language=None)


def render_issue_evidence_drilldown(workspace: DashboardWorkspace, fv: FilteredView) -> None:
    """Render Page E: Source-level record inspection with duplicate/copy provenance safeguards."""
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
        f"Matching records: {len(rows)} | Remember: `DUPLICATE_CANDIDATE` records lack verified sender/message IDs "
        "and are NOT counted as confirmed independent corroboration; `CONFIRMED_DUPLICATE` / `CROSS_CHANNEL_COPY` "
        "records have `eligible_for_counting=False`."
    )

    if not rows:
        st.info("No source records match these drill-down criteria.")
        return

    summary_df = pd.DataFrame(
        [
            {
                "Record ID": r["record_id"],
                "Timestamp": r["timestamp"].strftime("%Y-%m-%d %H:%M"),
                "Store": r["store_id"],
                "Channel": r["source_channel"],
                "Issue": r["effective_issue"],
                "Severity": r["pred_severity"],
                "Act Prob": r["actionability_prob"],
                "Dedup Status": r["dedup_status"],
                "Counted": r["eligible_for_counting"],
                "Disposition": r["routing_disposition"],
                "q_BY": r["anomaly_q_by"],
            }
            for r in rows[:200]
        ]
    )
    st.dataframe(summary_df, width="stretch", hide_index=True)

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
                st.warning("Unverified Same-Channel Repeat Candidate (`DUPLICATE_CANDIDATE`): do not treat as confirmed independent corroboration.")
            elif not r["eligible_for_counting"]:
                st.info(f"Excluded from statistical event counting (`eligible_for_counting=False`): {r['dedup_reason']}")
            st.markdown(f"**Original Raw Text (`raw_text` preserved):**")
            st.code(r["raw_text"], language=None)
            st.markdown(f"**Normalised Text (`norm_text`):**")
            st.text(r["norm_text"])
            d1, d2, d3 = st.columns(3)
            d1.write(
                f"**Classification:** `{r['pred_issue']}` (conf `{r['issue_confidence']}`)\n\n"
                f"**Severity:** `{r['pred_severity']}` | **Actionable:** `{r['pred_actionable']}` (`p={r['actionability_prob']}`)\n\n"
                f"**Languages:** `{r['detected_languages'] or 'en'}`"
            )
            d2.write(
                f"**Provenance:** {r['dedup_provenance_label']}\n\n"
                f"**Canonical ID:** `{r['canonical_record_id']}` | **Group:** `{r['dedup_group_id']}`\n\n"
                f"**Policy Flag:** `{r['policy_flag']}` ({r['policy_spans'] or 'none'})"
            )
            d3.write(
                f"**Anomaly Stats:** q_BY=`{r['anomaly_q_by']}` | CUSUM M=`{r['anomaly_cusum_max']}` | Burst p=`{r['anomaly_burst_p']}`\n\n"
                f"**Routing:** `{r['routing_disposition']}` -> `{r['owning_function']}` (`{r['verification_status']}`)\n\n"
                f"**SLA:** {r['sla_target']}"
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
        "Comparing raw complaint counts across flagship hypermarkets and small express stores misrepresents risk. "
        "All charts below normalize actionable event counts by relative exposure weight (`w_s` derived from `store_size`)."
    )
    if store_rows:
        st_df = pd.DataFrame(store_rows)
        chart = (
            alt.Chart(st_df)
            .mark_bar()
            .encode(
                y=alt.Y("store_id:N", sort="-x", title="Store", axis=alt.Axis(labelLimit=180)),
                x=alt.X("exposure_normalized_actionable:Q", title="Actionable Events / Exposure Weight (w_s)"),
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
        st.dataframe(st_df, width="stretch", hide_index=True)

    st.markdown("#### Daily Emerging Issue Timeline (Exposure-Normalized)")
    if not timeline_rows:
        st.info("No actionable non-praise operational events in the filtered timeline.")
    else:
        tl_df = pd.DataFrame(timeline_rows)
        line = (
            alt.Chart(tl_df)
            .mark_line(point=True)
            .encode(
                x=alt.X("date:T", title="Date"),
                y=alt.Y("exposure_normalized_count:Q", title="Exposure-Normalized Actionable Rate"),
                color=alt.Color("issue_type:N", title="Issue Category"),
                tooltip=["date", "issue_type", "actionable_count", "exposure_normalized_count"],
            )
            .properties(height=280)
        )
        st.altair_chart(line, width="stretch")

    st.markdown("#### Statistical Anomaly Evidence (`Gamma-Poisson + CUSUM + NegBin + BY`)")
    if not anomaly_rows:
        st.info("No anomaly signals match the selected region/store/issue filters.")
    else:
        anom_df = pd.DataFrame(anomaly_rows)
        st.dataframe(anom_df.head(100), width="stretch", hide_index=True)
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
        "Generates the 1-page landscape brief using the exact Level 1 `build_regional_summary` and "
        "`export_regional_brief_pdf` pipeline functions."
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
    p1.metric("High Safety Reviews", counts.get("HIGH_SAFETY_REVIEW", 0))
    p2.metric("Op Escalations", counts.get("OPERATIONAL_ESCALATION", 0))
    p3.metric("Watchlist", counts.get("WATCHLIST", 0))
    p4.metric("Suppressed Noise", counts.get("SUPPRESSED", 0))

    st.markdown("#### PDF Content Preview — Top 5 Regional Issues")
    top5 = summary.get("top5_issues", [])
    if not top5:
        st.info("No issues recorded for this region/period.")
    else:
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Issue Type": row["issue_type"],
                        "Owner": row["owner"],
                        "Severity": row["severity"],
                        "Verification": row["verification"],
                        "Trend": row["trend"],
                        "Stores": ", ".join(row["affected_stores"]),
                        "Quote": mask_pii_for_display(row["quotes"][0]) if row["quotes"] else "",
                    }
                    for row in top5
                ]
            ),
            width="stretch",
            hide_index=True,
        )
