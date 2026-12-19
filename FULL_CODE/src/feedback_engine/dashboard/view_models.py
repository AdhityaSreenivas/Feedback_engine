"""Pure view-model builders and filter helpers for the Voice-of-Store operations dashboard.

All functions operate on immutable DashboardWorkspace objects without mutating underlying
Level 1 outputs or re-implementing statistical/policy logic.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from feedback_engine.contracts import (
    AnomalySignal,
    DeduplicationResult,
    DedupStatus,
    Disposition,
    EscalationItem,
    NormalizedRecord,
    PolicyAlert,
    PredictionOutput,
    RawRecord,
)
from feedback_engine.dashboard.data_loader import DashboardWorkspace
from feedback_engine.reporting import RATE_UNITS_LABEL, classify_wow_trend
from feedback_engine.routing.dispatcher import (
    RoutingConfigurationError,
    lookup_sla_target,
    resolve_policy_domain_route,
    validate_routing_configuration,
)

OWNING_TEAMS: tuple[str, ...] = (
    "Store Ops",
    "Supply Chain",
    "Merchandising",
    "Digital",
    "HR",
)

UNASSIGNED_TEAM_LABEL = "UNASSIGNED (Routing Config Problem)"

POLICY_CATEGORIES: tuple[str, ...] = (
    "physical_safety",
    "allergens",
    "hygiene",
    "staff_misconduct",
)


@dataclass(frozen=True)
class FilterCriteria:
    """Interactive control-room filter specification."""

    start_date: date | None = None
    end_date: date | None = None
    regions: tuple[str, ...] = ()
    store_ids: tuple[str, ...] = ()
    owning_teams: tuple[str, ...] = ()
    issue_categories: tuple[str, ...] = ()
    dispositions: tuple[str, ...] = ()
    channels: tuple[str, ...] = ()
    search_query: str = ""


@dataclass(frozen=True)
class FilteredView:
    """Consistently filtered view over workspace records, escalations, policy, and signals."""

    raw_records: list[RawRecord]
    norm_by_id: dict[str, NormalizedRecord]
    pred_by_id: dict[str, PredictionOutput]
    policy_by_id: dict[str, PolicyAlert]
    dedup_by_id: dict[str, DeduplicationResult]
    escalations: list[EscalationItem]
    anomaly_signals: list[AnomalySignal]
    record_effective_issue: dict[str, str]
    record_effective_owner: dict[str, str]
    record_disposition: dict[str, str]


def resolve_issue_owner_explicit(
    issue_type: str,
    routing_cfg: dict[str, Any],
) -> tuple[str, str | None]:
    """Resolve explicit team ownership without silent arbitrary fallback on config/data gaps."""
    mapping = routing_cfg.get("issue_to_owner", {})
    valid_owners = set(routing_cfg.get("owning_functions", OWNING_TEAMS))
    mapped = mapping.get(issue_type)
    if not mapped or mapped not in valid_owners:
        return (
            UNASSIGNED_TEAM_LABEL,
            f"Issue {issue_type!r} lacks a valid owning team mapping in department_routing.yaml (got {mapped!r}).",
        )
    return str(mapped), None


def resolve_escalation_owner_explicit(
    esc: EscalationItem,
    routing_cfg: dict[str, Any],
) -> tuple[str, str | None]:
    """Verify EscalationItem has a valid explicit team assignment (never mask missing team)."""
    valid_owners = set(routing_cfg.get("owning_functions", OWNING_TEAMS))
    owner = (esc.owning_function or "").strip()

    if esc.policy_flag:
        domains = list(esc.policy_domains or esc.statistical_evidence.get("categories", []))
        try:
            _, expected_owner, _ = resolve_policy_domain_route(domains, routing_cfg)
        except RoutingConfigurationError as exc:
            return UNASSIGNED_TEAM_LABEL, str(exc)
        if not owner or owner not in valid_owners or owner != expected_owner:
            return (
                UNASSIGNED_TEAM_LABEL,
                f"Policy escalation {esc.escalation_id} ({domains} -> {esc.issue_type} at {esc.store_id}) "
                f"owner {esc.owning_function!r} disagrees with policy_domain_routing owner {expected_owner!r}.",
            )
        return owner, None

    mapping = routing_cfg.get("issue_to_owner", {})
    if not owner or owner not in valid_owners:
        return (
            UNASSIGNED_TEAM_LABEL,
            f"Escalation {esc.escalation_id} ({esc.issue_type} at {esc.store_id}) has invalid/missing owning_function={esc.owning_function!r}.",
        )
    if esc.issue_type not in mapping or mapping.get(esc.issue_type) not in valid_owners:
        return (
            UNASSIGNED_TEAM_LABEL,
            f"Escalation {esc.escalation_id}: issue_type {esc.issue_type!r} is missing from department_routing.yaml (was silently defaulted to {owner!r}).",
        )
    return owner, None


def inspect_routing_integrity(workspace: DashboardWorkspace) -> list[str]:
    """Identify missing or unmapped team assignments across policy domains, taxonomy, predictions, and escalations."""
    issues_seen = {str(item["id"]) for item in workspace.cfg.taxonomy.get("issue_types", [])} | {
        p.pred_issue for p in workspace.predictions
    }
    problems: list[str] = []
    seen_msgs: set[str] = set()
    for err in validate_routing_configuration(workspace.cfg.department_routing, workspace.cfg.safety_lexicons):
        if err not in seen_msgs:
            seen_msgs.add(err)
            problems.append(err)
    for iss in sorted(issues_seen):
        _, err = resolve_issue_owner_explicit(iss, workspace.cfg.department_routing)
        if err and err not in seen_msgs:
            seen_msgs.add(err)
            problems.append(err)
    for esc in workspace.escalations:
        _, err = resolve_escalation_owner_explicit(esc, workspace.cfg.department_routing)
        if err and err not in seen_msgs:
            seen_msgs.add(err)
            problems.append(err)
    return problems


def resolve_record_issue_and_owner(
    pred: PredictionOutput,
    pol: PolicyAlert,
    routing_cfg: dict[str, Any],
) -> tuple[str, str]:
    """Mirror Stage 6 policy-domain or issue attribution and explicit team lookup."""
    if pol.policy_flag:
        try:
            _, owner, issue_lbl = resolve_policy_domain_route(pol.matched_categories, routing_cfg)
            return issue_lbl, owner
        except RoutingConfigurationError:
            fallback_lbl = f"Policy_{pol.matched_categories[0]}" if pol.matched_categories else pred.pred_issue
            return fallback_lbl, UNASSIGNED_TEAM_LABEL
    iss = pred.pred_issue
    owner, _ = resolve_issue_owner_explicit(iss, routing_cfg)
    return iss, owner


def apply_filters(workspace: DashboardWorkspace, criteria: FilterCriteria) -> FilteredView:
    """Filter workspace entities consistently without mutating engine results."""
    norm_by_id = {n.record_id: n for n in workspace.norm_records}
    pred_by_id = {p.record_id: p for p in workspace.predictions}
    pol_by_id = {p.record_id: p for p in workspace.policy_alerts}
    dedup_by_id = {d.record_id: d for d in workspace.dedup_results}

    # Index escalations per supporting record_id (a safety record maps to its HIGH_SAFETY_REVIEW item)
    esc_by_rec: dict[str, EscalationItem] = {}
    for esc in sorted(workspace.escalations, key=lambda e: 0 if e.policy_flag else 1):
        for rid in esc.supporting_record_ids:
            esc_by_rec.setdefault(rid, esc)

    query = criteria.search_query.strip().lower()
    region_set = set(criteria.regions)
    store_set = set(criteria.store_ids)
    team_set = set(criteria.owning_teams)
    issue_set = set(criteria.issue_categories)
    disp_set = set(criteria.dispositions)
    chan_set = set(criteria.channels)

    filtered_recs: list[RawRecord] = []
    rec_eff_issue: dict[str, str] = {}
    rec_eff_owner: dict[str, str] = {}
    rec_disp: dict[str, str] = {}

    for rec in workspace.raw_records:
        r_date = rec.timestamp.date()
        if criteria.start_date is not None and r_date < criteria.start_date:
            continue
        if criteria.end_date is not None and r_date > criteria.end_date:
            continue

        st = workspace.stores_by_id.get(rec.store_id)
        reg = st.region if st is not None else "UNKNOWN"
        if region_set and reg not in region_set:
            continue
        if store_set and rec.store_id not in store_set:
            continue
        if chan_set and rec.source_channel.value not in chan_set:
            continue

        pred = pred_by_id[rec.record_id]
        pol = pol_by_id[rec.record_id]
        eff_issue, eff_owner = resolve_record_issue_and_owner(pred, pol, workspace.cfg.department_routing)
        esc = esc_by_rec.get(rec.record_id)
        if esc is not None:
            disp_val = esc.disposition.value
        elif pol.policy_flag:
            disp_val = Disposition.HIGH_SAFETY_REVIEW.value
        else:
            disp_val = Disposition.SUPPRESSED.value

        if team_set and eff_owner not in team_set:
            continue
        if issue_set and eff_issue not in issue_set:
            continue
        if disp_set and disp_val not in disp_set:
            continue

        if query:
            norm = norm_by_id.get(rec.record_id)
            haystack = " ".join(
                [
                    rec.record_id,
                    rec.store_id,
                    reg,
                    rec.raw_text,
                    norm.norm_text if norm else "",
                    eff_issue,
                    eff_owner,
                    " ".join(pol.matched_categories),
                    " ".join(pol.matched_spans),
                ]
            ).lower()
            if query not in haystack:
                continue

        filtered_recs.append(rec)
        rec_eff_issue[rec.record_id] = eff_issue
        rec_eff_owner[rec.record_id] = eff_owner
        rec_disp[rec.record_id] = disp_val

    matched_rec_ids = {r.record_id for r in filtered_recs}

    filtered_escs: list[EscalationItem] = []
    for esc in workspace.escalations:
        if region_set and esc.region not in region_set:
            continue
        if store_set and esc.store_id not in store_set:
            continue
        eff_esc_owner, _ = resolve_escalation_owner_explicit(esc, workspace.cfg.department_routing)
        if team_set and eff_esc_owner not in team_set:
            continue
        if issue_set and esc.issue_type not in issue_set:
            continue
        if disp_set and esc.disposition.value not in disp_set:
            continue
        # Ensure at least one supporting record passes date/channel/search filters
        if not any(rid in matched_rec_ids for rid in esc.supporting_record_ids):
            continue
        filtered_escs.append(esc)

    filtered_signals: list[AnomalySignal] = []
    for sig in workspace.anomaly_signals:
        if region_set and sig.region not in region_set:
            continue
        if store_set and sig.store_id not in store_set:
            continue
        if issue_set and sig.issue_type not in issue_set:
            continue
        sig_owner, _ = resolve_issue_owner_explicit(sig.issue_type, workspace.cfg.department_routing)
        if team_set and sig_owner not in team_set:
            continue
        filtered_signals.append(sig)

    return FilteredView(
        raw_records=filtered_recs,
        norm_by_id=norm_by_id,
        pred_by_id=pred_by_id,
        policy_by_id=pol_by_id,
        dedup_by_id=dedup_by_id,
        escalations=filtered_escs,
        anomaly_signals=filtered_signals,
        record_effective_issue=rec_eff_issue,
        record_effective_owner=rec_eff_owner,
        record_disposition=rec_disp,
    )


def compute_overview_metrics(workspace: DashboardWorkspace, fv: FilteredView) -> dict[str, Any]:
    """Compute grounded KPI totals, team distributions, and conditional WoW comparisons."""
    total_records = len(fv.raw_records)
    distinct_stores = len({r.store_id for r in fv.raw_records})

    high_safety = [e for e in fv.escalations if e.disposition == Disposition.HIGH_SAFETY_REVIEW]
    op_esc = [e for e in fv.escalations if e.disposition == Disposition.OPERATIONAL_ESCALATION]
    watch = [e for e in fv.escalations if e.disposition == Disposition.WATCHLIST]
    suppressed_items = [e for e in fv.escalations if e.disposition == Disposition.SUPPRESSED]

    # Count suppressed records including any filtered low-actionability records
    suppressed_record_count = sum(
        1 for r in fv.raw_records if fv.record_disposition.get(r.record_id) == Disposition.SUPPRESSED.value
    )
    dup_excluded = sum(1 for r in fv.raw_records if not fv.dedup_by_id[r.record_id].eligible_for_counting)
    dup_candidates = sum(1 for r in fv.raw_records if fv.dedup_by_id[r.record_id].duplicate_candidate_flag)

    team_counts: dict[str, dict[str, int]] = {
        team: {"records": 0, "escalations": 0, "safety_reviews": 0, "watchlist": 0} for team in OWNING_TEAMS
    }
    for r in fv.raw_records:
        owner = fv.record_effective_owner.get(r.record_id, UNASSIGNED_TEAM_LABEL)
        bucket = team_counts.setdefault(owner, {"records": 0, "escalations": 0, "safety_reviews": 0, "watchlist": 0})
        bucket["records"] += 1

    for e in fv.escalations:
        eff_esc_owner, _ = resolve_escalation_owner_explicit(e, workspace.cfg.department_routing)
        bucket = team_counts.setdefault(
            eff_esc_owner, {"records": 0, "escalations": 0, "safety_reviews": 0, "watchlist": 0}
        )
        if e.disposition == Disposition.HIGH_SAFETY_REVIEW:
            bucket["safety_reviews"] += 1
        elif e.disposition == Disposition.OPERATIONAL_ESCALATION:
            bucket["escalations"] += 1
        elif e.disposition == Disposition.WATCHLIST:
            bucket["watchlist"] += 1

    # Exposure-normalized emerging issues table grounded in filtered escalations & anomaly signals
    sig_by_key = {(s.store_id, s.issue_type): s for s in fv.anomaly_signals}
    issue_agg: dict[str, dict[str, Any]] = {}
    for e in fv.escalations:
        if e.disposition == Disposition.SUPPRESSED:
            continue
        eff_esc_owner, _ = resolve_escalation_owner_explicit(e, workspace.cfg.department_routing)
        slot = issue_agg.setdefault(
            e.issue_type,
            {
                "issue_type": e.issue_type,
                "owning_function": eff_esc_owner,
                "stores": set(),
                "records": 0,
                "exposure_weighted_rate": 0.0,
                "safety_count": 0,
                "op_escalation_count": 0,
                "watchlist_count": 0,
                "min_q_by": None,
            },
        )
        slot["stores"].add(e.store_id)
        slot["records"] += len(e.supporting_record_ids)
        w_s = workspace.exposure_weights.get(e.store_id, 1.0)
        slot["exposure_weighted_rate"] += len(e.supporting_record_ids) / max(w_s, 0.1)
        if e.disposition == Disposition.HIGH_SAFETY_REVIEW:
            slot["safety_count"] += 1
        elif e.disposition == Disposition.OPERATIONAL_ESCALATION:
            slot["op_escalation_count"] += 1
        elif e.disposition == Disposition.WATCHLIST:
            slot["watchlist_count"] += 1
        sig = sig_by_key.get((e.store_id, e.issue_type))
        if sig is not None:
            prev_q = slot["min_q_by"]
            slot["min_q_by"] = sig.by_adjusted_q if prev_q is None else min(prev_q, sig.by_adjusted_q)

    top_emerging = sorted(
        [
            {
                **v,
                "store_count": len(v["stores"]),
                "stores": sorted(v["stores"]),
                "exposure_weighted_rate": round(float(v["exposure_weighted_rate"]), 3),
                "min_q_by": round(float(v["min_q_by"]), 5) if v["min_q_by"] is not None else None,
            }
            for v in issue_agg.values()
        ],
        key=lambda x: (-x["safety_count"], -x["op_escalation_count"], -x["exposure_weighted_rate"], x["issue_type"]),
    )

    # Week-over-week trends ONLY when filtered data spans two comparable non-empty 7-day windows
    wow_available = False
    wow_reason = "No records in selected filter scope."
    wow_curr_win = ""
    wow_prev_win = ""
    wow_trends: list[dict[str, Any]] = []
    if fv.raw_records:
        min_d = min(r.timestamp for r in fv.raw_records)
        max_d = max(r.timestamp for r in fv.raw_records)
        span_days = (max_d - min_d).total_seconds() / 86400.0
        anchor_end = (
            workspace.max_timestamp
            if (workspace.max_timestamp is not None and max_d.date() == workspace.max_timestamp.date())
            else max_d
        )
        curr_cut = anchor_end - timedelta(days=7)
        prev_cut = anchor_end - timedelta(days=14)
        curr_eligible = [
            r
            for r in fv.raw_records
            if curr_cut < r.timestamp <= anchor_end
            and fv.dedup_by_id[r.record_id].eligible_for_counting
            and fv.record_effective_issue.get(r.record_id) != "General_Praise_Noise"
        ]
        prev_eligible = [
            r
            for r in fv.raw_records
            if prev_cut < r.timestamp <= curr_cut
            and fv.dedup_by_id[r.record_id].eligible_for_counting
            and fv.record_effective_issue.get(r.record_id) != "General_Praise_Noise"
        ]
        if span_days >= 10.0 and curr_eligible and prev_eligible:
            wow_available = True
            wow_curr_win = f"{curr_cut.date()}..{anchor_end.date()}"
            wow_prev_win = f"{prev_cut.date()}..{curr_cut.date()}"
            wow_reason = (
                f"Reporting window: {wow_curr_win} vs prior comparison window: {wow_prev_win} "
                f"(units: {RATE_UNITS_LABEL})"
            )
            curr_by_iss: dict[str, float] = defaultdict(float)
            prev_by_iss: dict[str, float] = defaultdict(float)
            for r in curr_eligible:
                w_s = max(workspace.exposure_weights.get(r.store_id, 1.0), 0.1)
                curr_by_iss[fv.record_effective_issue[r.record_id]] += 1.0 / w_s
            for r in prev_eligible:
                w_s = max(workspace.exposure_weights.get(r.store_id, 1.0), 0.1)
                prev_by_iss[fv.record_effective_issue[r.record_id]] += 1.0 / w_s
            for iss in sorted(set(curr_by_iss.keys()) | set(prev_by_iss.keys())):
                t_info = classify_wow_trend(curr_by_iss.get(iss, 0.0), prev_by_iss.get(iss, 0.0))
                wow_trends.append(
                    {
                        "issue_type": iss,
                        "current_norm_rate": t_info["current_norm_rate"],
                        "previous_norm_rate": t_info["previous_norm_rate"],
                        "pct_change": t_info["pct_change"],
                        "trend": t_info["trend_label"],
                        "direction": t_info["direction"],
                    }
                )
            wow_trends.sort(key=lambda x: (-x["current_norm_rate"], x["issue_type"]))
        else:
            wow_reason = (
                f"Comparable 7d-vs-prior-7d history unavailable in current slice "
                f"(span={span_days:.1f}d, current_7d_n={len(curr_eligible)}, prev_7d_n={len(prev_eligible)})."
            )

    min_ts = min((r.timestamp for r in fv.raw_records), default=None)
    max_ts = max((r.timestamp for r in fv.raw_records), default=None)

    return {
        "total_records": total_records,
        "distinct_stores": distinct_stores,
        "high_safety_reviews": len(high_safety),
        "operational_escalations": len(op_esc),
        "watchlist_issues": len(watch),
        "suppressed_groups": len(suppressed_items),
        "suppressed_records": suppressed_record_count,
        "duplicate_excluded_records": dup_excluded,
        "duplicate_candidate_records": dup_candidates,
        "team_distribution": team_counts,
        "top_emerging_issues": top_emerging,
        "wow_available": wow_available,
        "wow_reason": wow_reason,
        "wow_current_window": wow_curr_win,
        "wow_previous_window": wow_prev_win,
        "rate_units": RATE_UNITS_LABEL,
        "wow_trends": wow_trends,
        "min_timestamp": min_ts,
        "max_timestamp": max_ts,
    }


def _priority_rank(esc: EscalationItem) -> int:
    if esc.disposition == Disposition.HIGH_SAFETY_REVIEW:
        return 0
    if esc.disposition == Disposition.OPERATIONAL_ESCALATION and esc.final_severity.value == "HIGH":
        return 1
    if esc.disposition == Disposition.OPERATIONAL_ESCALATION:
        return 2
    if esc.disposition == Disposition.WATCHLIST:
        return 3
    return 4


def _corroboration_breakdown(
    supporting_ids: list[str],
    dedup_by_id: dict[str, DeduplicationResult],
) -> tuple[int, int, str]:
    """Separate verified-identity/unique reports from unverified duplicate candidates."""
    verified_unique = 0
    dup_candidates = 0
    for rid in supporting_ids:
        d = dedup_by_id.get(rid)
        if d is None or not d.eligible_for_counting:
            continue
        if d.duplicate_candidate_flag or d.dedup_status == DedupStatus.DUPLICATE_CANDIDATE:
            dup_candidates += 1
        else:
            verified_unique += 1
    note = ""
    if dup_candidates > 0:
        note = (
            f"Contains {dup_candidates} unverified duplicate candidate(s) missing reporter/message ID; "
            f"NOT counted as confirmed independent corroboration ({verified_unique} verified-distinct)."
        )
    return verified_unique, dup_candidates, note


def build_weekly_action_brief_rows(workspace: DashboardWorkspace, fv: FilteredView) -> list[dict[str, Any]]:
    """Build operational action brief items clearly separating policy triggers vs statistical anomalies."""
    sig_by_key = {(s.store_id, s.issue_type): s for s in fv.anomaly_signals}
    cat_desc = {
        str(item["id"]): str(item.get("description", item["id"]))
        for item in workspace.cfg.taxonomy.get("issue_types", [])
    }

    rows: list[dict[str, Any]] = []
    for esc in sorted(
        [e for e in fv.escalations if e.disposition != Disposition.SUPPRESSED],
        key=lambda e: (_priority_rank(e), -e.corroboration_confidence, e.store_id, e.issue_type),
    ):
        pred_iss = esc.pred_issue or esc.statistical_evidence.get("pred_issue") or esc.issue_type
        pol_domains = list(esc.policy_domains or esc.statistical_evidence.get("categories", []))
        sig = sig_by_key.get((esc.store_id, pred_iss if esc.policy_flag else esc.issue_type))
        w_s = max(workspace.exposure_weights.get(esc.store_id, 1.0), 0.1)
        ev_vol = len(esc.supporting_record_ids)
        norm_signal = ev_vol / w_s
        eff_owner, routing_err = resolve_escalation_owner_explicit(esc, workspace.cfg.department_routing)
        verified_cnt, cand_cnt, corr_warning = _corroboration_breakdown(esc.supporting_record_ids, fv.dedup_by_id)
        hyp_label = f"{esc.store_id} × {esc.issue_type}"
        win_label = (
            f"{sig.horizon_start.strftime('%Y-%m-%d')} to {sig.horizon_end.strftime('%Y-%m-%d')}"
            if sig is not None
            else "N/A"
        )

        if esc.policy_flag:
            origin = "Policy Guardrail (Vol=1 Safety Override)"
            cats = ", ".join(pol_domains)
            spans = ", ".join(esc.matched_evidence_spans[:4])
            ev_summary = f"Policy Domains: [{cats}]; Trigger Spans: [{spans}]"
        elif esc.disposition == Disposition.OPERATIONAL_ESCALATION:
            se = esc.statistical_evidence
            high_q = float(workspace.cfg.stats.get("escalation_gates", {}).get("high_q_threshold", 0.05))
            med_q = float(workspace.cfg.stats.get("escalation_gates", {}).get("medium_q_threshold", 0.15))
            q_val_est = float(se.get("by_adjusted_q", 1.0))
            in_5pct_fdr = q_val_est <= high_q
            if in_5pct_fdr:
                origin = f"Statistical Escalation — HIGH Tier (q_BY <= {high_q:.2f}, 5% BY FDR)"
                tier_desc = f"Validated <= {high_q:.2f} 5% BY FDR tier"
            else:
                origin = (
                    f"Statistical Screening — MEDIUM Tier ({high_q:.2f} < q_BY <= {med_q:.2f}; NOT 5% FDR controlled)"
                )
                tier_desc = f"Permissive {high_q:.2f}-{med_q:.2f} screening tier (NOT 5% FDR controlled)"
            ev_summary = (
                f"[{tier_desc}] Store–Issue q_BY={q_val_est:.5f} ({win_label}), "
                f"CUSUM M={se.get('cusum_max_stat', 0.0):.2f} (p={se.get('cusum_p_value', 1.0):.5f}), "
                f"Burst p={se.get('burst_horizon_p_value', 1.0):.5f}, "
                f"obs={se.get('observed_horizon_count', ev_vol)} vs exp/d={se.get('expected_rate_daily', 0.0):.3f}"
            )
        else:
            origin = "Watchlist Monitor (Sub-Threshold: q_BY > 0.15 or single/low-act report)"
            q_val = sig.by_adjusted_q if sig is not None else 1.0
            ev_summary = f"Sub-threshold signal (Store–Issue q_BY={q_val:.4f}, window {win_label}); monitor only"

        rows.append(
            {
                "escalation_id": esc.escalation_id,
                "signal_origin": origin,
                "disposition": esc.disposition.value,
                "final_severity": esc.final_severity.value,
                "pred_severity": esc.pred_severity.value,
                "pred_issue": pred_iss,
                "policy_domains": pol_domains,
                "routing_override_applied": bool(esc.policy_flag),
                "verification_status": esc.verification_status.value,
                "requires_human_review": esc.requires_human_review,
                "issue_type": esc.issue_type,
                "issue_description": cat_desc.get(
                    esc.issue_type, f"Safety policy route for {', '.join(pol_domains) or esc.issue_type}"
                ),
                "store_id": esc.store_id,
                "region": esc.region,
                "owning_function": eff_owner,
                "routing_problem": routing_err,
                "evidence_volume": ev_vol,
                "verified_distinct_count": verified_cnt,
                "duplicate_candidate_count": cand_cnt,
                "corroboration_warning": corr_warning,
                "exposure_weight": round(w_s, 3),
                "exposure_normalized_rate": round(norm_signal, 3),
                "store_issue_hypothesis": hyp_label,
                "anomaly_horizon_window": win_label,
                "evidence_basis": ev_summary,
                "classification_confidence": round(esc.classification_confidence, 3),
                "actionability_confidence": round(esc.actionability_confidence, 3),
                "corroboration_confidence": round(esc.corroboration_confidence, 3),
                "recommended_sla_action": esc.sla_target,
                "triage_guidance": esc.sla_target,
                "verbatim_quotes": list(esc.verbatim_quotes),
                "supporting_record_ids": list(esc.supporting_record_ids),
            }
        )
    return rows


def _workflow_and_verification_labels(esc: EscalationItem) -> tuple[str, str, str]:
    """Separate queue bucket, operational workflow state, and policy verification status."""
    if esc.disposition == Disposition.HIGH_SAFETY_REVIEW:
        return "action_required", "Immediate Safety Triage", f"{esc.verification_status.value} (Policy Match)"
    if esc.disposition == Disposition.OPERATIONAL_ESCALATION:
        return "action_required", "Active Operational Review", f"N/A — Statistical ({esc.verification_status.value})"
    if esc.disposition == Disposition.WATCHLIST:
        return "monitoring", "Monitoring Only", "N/A — Sub-Threshold Monitor"
    return "suppressed_archive", "Suppressed Archive", "N/A — Suppressed Filter"


def build_all_team_queues(
    workspace: DashboardWorkspace,
    fv: FilteredView,
) -> dict[str, list[dict[str, Any]]]:
    """Build work queues across all 5 teams plus an explicit UNASSIGNED bucket for config/data gaps."""
    rec_by_id = {r.record_id: r for r in workspace.raw_records}
    queues: dict[str, list[dict[str, Any]]] = {t: [] for t in OWNING_TEAMS}

    for esc in sorted(fv.escalations, key=lambda e: (_priority_rank(e), e.store_id, e.issue_type)):
        eff_owner, routing_err = resolve_escalation_owner_explicit(esc, workspace.cfg.department_routing)
        verified_cnt, cand_cnt, corr_warning = _corroboration_breakdown(esc.supporting_record_ids, fv.dedup_by_id)
        supp_recs = [rec_by_id[rid] for rid in esc.supporting_record_ids if rid in rec_by_id]
        timestamps = [r.timestamp for r in supp_recs]
        q_bucket, workflow_state, pol_verif_label = _workflow_and_verification_labels(esc)
        pred_iss = esc.pred_issue or esc.statistical_evidence.get("pred_issue") or esc.issue_type
        pol_domains = list(esc.policy_domains or esc.statistical_evidence.get("categories", []))
        queues.setdefault(eff_owner, []).append(
            {
                "escalation_id": esc.escalation_id,
                "issue_type": esc.issue_type,
                "pred_issue": pred_iss,
                "policy_domains": pol_domains,
                "owning_function": eff_owner,
                "routing_problem": routing_err,
                "disposition": esc.disposition.value,
                "statistical_disposition": esc.disposition.value,
                "queue_bucket": q_bucket,
                "operational_workflow_status": workflow_state,
                "policy_verification_status": pol_verif_label,
                "final_severity": esc.final_severity.value,
                "pred_severity": esc.pred_severity.value,
                "verification_status": esc.verification_status.value,
                "requires_human_review": esc.requires_human_review,
                "policy_flag": esc.policy_flag,
                "store_id": esc.store_id,
                "region": esc.region,
                "evidence_count": len(esc.supporting_record_ids),
                "verified_distinct_count": verified_cnt,
                "duplicate_candidate_count": cand_cnt,
                "corroboration_warning": corr_warning,
                "earliest_date": min(timestamps).strftime("%Y-%m-%d %H:%M") if timestamps else "N/A",
                "latest_date": max(timestamps).strftime("%Y-%m-%d %H:%M") if timestamps else "N/A",
                "supporting_record_ids": list(esc.supporting_record_ids),
                "channels": sorted({r.source_channel.value for r in supp_recs}),
                "sla_target": esc.sla_target
                if not routing_err
                else "CONFIG ACTION REQUIRED: Assign valid team in department_routing.yaml",
                "sample_quote": esc.verbatim_quotes[0] if esc.verbatim_quotes else "",
            }
        )
    return queues


def build_team_queue_rows(
    workspace: DashboardWorkspace,
    fv: FilteredView,
    team_name: str,
) -> list[dict[str, Any]]:
    """Build actionable work queue items assigned to a specific owning function."""
    return build_all_team_queues(workspace, fv).get(team_name, [])


def build_safety_centre_rows(workspace: DashboardWorkspace, fv: FilteredView) -> list[dict[str, Any]]:
    """Return every filtered policy-triggered record regardless of store volume."""
    esc_by_rec: dict[str, EscalationItem] = {}
    for e in fv.escalations:
        if e.policy_flag:
            for rid in e.supporting_record_ids:
                esc_by_rec[rid] = e

    rows: list[dict[str, Any]] = []
    for r in sorted(fv.raw_records, key=lambda x: x.timestamp, reverse=True):
        pol = fv.policy_by_id[r.record_id]
        if not pol.policy_flag:
            continue
        pred = fv.pred_by_id[r.record_id]
        dedup = fv.dedup_by_id[r.record_id]
        st = workspace.stores_by_id.get(r.store_id)
        esc = esc_by_rec.get(r.record_id)
        eff_issue, eff_owner = resolve_record_issue_and_owner(pred, pol, workspace.cfg.department_routing)
        rows.append(
            {
                "record_id": r.record_id,
                "timestamp": r.timestamp,
                "store_id": r.store_id,
                "region": st.region if st else "UNKNOWN",
                "source_channel": r.source_channel.value,
                "matched_categories": list(pol.matched_categories),
                "matched_spans": list(pol.matched_spans),
                "is_quoted_or_denial": pol.is_quoted_or_denial,
                "is_hypothetical": pol.is_hypothetical,
                "negation_suppressed": pol.negation_suppressed,
                "raw_text": r.raw_text,
                "pred_issue": pred.pred_issue,
                "pred_severity": pred.pred_severity.value,
                "final_severity": (pol.final_severity.value if pol.final_severity else "HIGH"),
                "verification_status": pol.verification_status.value,
                "requires_human_review": pol.requires_human_review,
                "owning_function": (
                    resolve_escalation_owner_explicit(esc, workspace.cfg.department_routing)[0] if esc else eff_owner
                ),
                "routed_issue": esc.issue_type if esc else eff_issue,
                "routing_override_applied": bool(pred.pred_issue != (esc.issue_type if esc else eff_issue)),
                "sla_target": esc.sla_target
                if esc
                else lookup_sla_target("HIGH_SAFETY_REVIEW", workspace.cfg.department_routing),
                "dedup_status": dedup.dedup_status.value,
                "eligible_for_counting": dedup.eligible_for_counting,
            }
        )
    return rows


def _dedup_provenance_label(dedup: DeduplicationResult) -> str:
    if dedup.dedup_status == DedupStatus.INDEPENDENT_IDENTICAL:
        return "Independent Corroboration (Distinct Identity)"
    if dedup.dedup_status == DedupStatus.DUPLICATE_CANDIDATE:
        return "Unverified Repeat Candidate (Not Confirmed Independent Corroboration)"
    if dedup.dedup_status == DedupStatus.CONFIRMED_DUPLICATE:
        return "Excluded Ingestion/Reporter Duplicate"
    if dedup.dedup_status == DedupStatus.CROSS_CHANNEL_COPY:
        return "Excluded Cross-Channel Copy"
    return "Unique Record"


def build_issue_evidence_rows(
    workspace: DashboardWorkspace,
    fv: FilteredView,
    issue_filter: str | None = None,
    store_filter: str | None = None,
) -> list[dict[str, Any]]:
    """Build full record-level evidence rows preserving dedup provenance and anomaly stats."""
    sig_by_key = {(s.store_id, s.issue_type): s for s in fv.anomaly_signals}
    esc_by_rec: dict[str, EscalationItem] = {}
    for e in sorted(fv.escalations, key=lambda x: 0 if x.policy_flag else 1):
        for rid in e.supporting_record_ids:
            esc_by_rec.setdefault(rid, e)

    rows: list[dict[str, Any]] = []
    for r in sorted(fv.raw_records, key=lambda x: x.timestamp, reverse=True):
        eff_issue = fv.record_effective_issue.get(r.record_id, fv.pred_by_id[r.record_id].pred_issue)
        if issue_filter and issue_filter != "ALL" and eff_issue != issue_filter:
            continue
        if store_filter and store_filter != "ALL" and r.store_id != store_filter:
            continue

        norm = fv.norm_by_id[r.record_id]
        pred = fv.pred_by_id[r.record_id]
        pol = fv.policy_by_id[r.record_id]
        dedup = fv.dedup_by_id[r.record_id]
        st = workspace.stores_by_id.get(r.store_id)
        sig = sig_by_key.get((r.store_id, pred.pred_issue))
        esc = esc_by_rec.get(r.record_id)

        rows.append(
            {
                "record_id": r.record_id,
                "timestamp": r.timestamp,
                "store_id": r.store_id,
                "region": st.region if st else "UNKNOWN",
                "source_channel": r.source_channel.value,
                "raw_text": r.raw_text,
                "norm_text": norm.norm_text,
                "detected_languages": ", ".join(norm.detected_languages),
                "pred_issue": pred.pred_issue,
                "effective_issue": eff_issue,
                "pred_severity": pred.pred_severity.value,
                "pred_actionable": pred.pred_actionable,
                "actionability_prob": round(pred.actionability_prob, 3),
                "issue_confidence": round(pred.issue_confidence, 3),
                "policy_flag": pol.policy_flag,
                "policy_spans": ", ".join(pol.matched_spans),
                "dedup_status": dedup.dedup_status.value,
                "dedup_provenance_label": _dedup_provenance_label(dedup),
                "eligible_for_counting": dedup.eligible_for_counting,
                "volume_eligible": dedup.eligible_for_counting,
                "confirmed_independent_corroboration": (
                    dedup.eligible_for_counting
                    and not dedup.duplicate_candidate_flag
                    and dedup.dedup_status != DedupStatus.DUPLICATE_CANDIDATE
                ),
                "duplicate_candidate_flag": dedup.duplicate_candidate_flag,
                "canonical_record_id": dedup.canonical_record_id,
                "dedup_group_id": dedup.dedup_group_id,
                "dedup_reason": dedup.reason,
                "store_issue_hypothesis": f"{r.store_id} × {pred.pred_issue}",
                "anomaly_horizon_window": (
                    f"{sig.horizon_start.strftime('%Y-%m-%d')}..{sig.horizon_end.strftime('%Y-%m-%d')}"
                    if sig is not None
                    else "N/A"
                ),
                "anomaly_observed_horizon_count": sig.observed_horizon_count if sig is not None else None,
                "anomaly_independent_report_count": sig.independent_report_count if sig is not None else None,
                "anomaly_q_by": round(sig.by_adjusted_q, 5) if sig is not None else None,
                "anomaly_cusum_max": round(sig.cusum_max_stat, 3) if sig is not None else None,
                "anomaly_burst_p": round(sig.burst_horizon_p_value, 5) if sig is not None else None,
                "routing_disposition": esc.disposition.value
                if esc
                else fv.record_disposition.get(r.record_id, "SUPPRESSED"),
                "owning_function": (
                    resolve_escalation_owner_explicit(esc, workspace.cfg.department_routing)[0]
                    if esc
                    else fv.record_effective_owner.get(r.record_id, UNASSIGNED_TEAM_LABEL)
                ),
                "verification_status": esc.verification_status.value if esc else "UNVERIFIED",
                "sla_target": esc.sla_target
                if esc
                else lookup_sla_target("SUPPRESSED", workspace.cfg.department_routing),
            }
        )
    return rows


def build_store_issue_trend_tables(workspace: DashboardWorkspace, fv: FilteredView) -> dict[str, Any]:
    """Compute exposure-normalized store metrics, daily timeline, and anomaly table."""
    tau_act = float(workspace.cfg.stats.get("escalation_gates", {}).get("actionability_threshold_tau", 0.65))

    store_stats: dict[str, dict[str, Any]] = {}
    daily_counts: dict[tuple[date, str], dict[str, float]] = defaultdict(lambda: {"eligible": 0.0, "norm": 0.0})

    for r in fv.raw_records:
        st = workspace.stores_by_id.get(r.store_id)
        w_s = max(workspace.exposure_weights.get(r.store_id, 1.0), 0.1)
        slot = store_stats.setdefault(
            r.store_id,
            {
                "store_id": r.store_id,
                "region": st.region if st else "UNKNOWN",
                "store_format": st.store_format if st else "unknown",
                "store_size": st.store_size if st else 0.0,
                "exposure_weight": round(w_s, 3),
                "raw_count": 0,
                "eligible_count": 0,
                "actionable_count": 0,
                "safety_triggers": 0,
            },
        )
        slot["raw_count"] += 1
        dedup = fv.dedup_by_id[r.record_id]
        pred = fv.pred_by_id[r.record_id]
        pol = fv.policy_by_id[r.record_id]
        if pol.policy_flag:
            slot["safety_triggers"] += 1
        if dedup.eligible_for_counting:
            slot["eligible_count"] += 1
            if pred.actionability_prob >= tau_act:
                slot["actionable_count"] += 1
                iss = fv.record_effective_issue.get(r.record_id, pred.pred_issue)
                if iss != "General_Praise_Noise":
                    d_key = (r.timestamp.date(), iss)
                    daily_counts[d_key]["eligible"] += 1.0
                    daily_counts[d_key]["norm"] += 1.0 / w_s

    store_rows = sorted(
        [
            {
                **v,
                "exposure_normalized_actionable": round(v["actionable_count"] / v["exposure_weight"], 3),
                "exposure_normalized_eligible": round(v["eligible_count"] / v["exposure_weight"], 3),
            }
            for v in store_stats.values()
        ],
        key=lambda x: (-x["exposure_normalized_actionable"], -x["safety_triggers"], x["store_id"]),
    )

    timeline_rows = sorted(
        [
            {
                "date": d.isoformat(),
                "issue_type": iss,
                "actionable_count": int(vals["eligible"]),
                "exposure_normalized_count": round(float(vals["norm"]), 3),
            }
            for (d, iss), vals in daily_counts.items()
        ],
        key=lambda x: (x["date"], x["issue_type"]),
    )

    anomaly_rows = sorted(
        [
            {
                "store_id": s.store_id,
                "region": s.region,
                "issue_type": s.issue_type,
                "observed_horizon_count": s.observed_horizon_count,
                "independent_report_count": s.independent_report_count,
                "distinct_channels": s.distinct_channels,
                "expected_rate_daily": round(s.expected_rate_daily, 4),
                "exposure_weight": round(s.exposure_weight, 3),
                "cusum_max_stat": round(s.cusum_max_stat, 3),
                "cusum_p_value": round(s.cusum_p_value, 5),
                "burst_horizon_p_value": round(s.burst_horizon_p_value, 5),
                "combined_p_value": round(s.combined_p_value, 5),
                "by_adjusted_q": round(s.by_adjusted_q, 5),
                "cold_start_status": s.cold_start_status,
                "baseline_source": s.baseline_source,
            }
            for s in fv.anomaly_signals
        ],
        key=lambda x: (x["by_adjusted_q"], -x["observed_horizon_count"], x["store_id"], x["issue_type"]),
    )

    return {
        "store_rows": store_rows,
        "timeline_rows": timeline_rows,
        "anomaly_rows": anomaly_rows,
    }
