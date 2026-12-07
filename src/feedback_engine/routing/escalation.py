"""Four-way escalation engine preserving pred_severity vs. policy final_severity override."""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Optional
import hashlib

from feedback_engine.contracts import (
    AnomalySignal,
    DeduplicationResult,
    Disposition,
    EscalationItem,
    PolicyAlert,
    PredictionOutput,
    RawRecord,
    SeverityLevel,
    StoreMasterRecord,
    VerificationStatus,
)
from feedback_engine.routing.dispatcher import (
    lookup_sla_target,
    resolve_policy_domain_route,
    route_issue_to_owner,
)


def _corroboration_confidence(independent_count: int, distinct_channels: int) -> float:
    """Bounded [0, 1] confidence reflecting independent corroboration & channel diversity."""
    if independent_count <= 0:
        return 0.0
    if independent_count == 1:
        return 0.25
    base = 0.55 + 0.15 * min(independent_count - 2, 2) + 0.10 * min(max(distinct_channels - 1, 0), 2)
    return float(min(1.0, base))


def build_escalations(
    raw_records: list[RawRecord],
    stores_by_id: dict[str, StoreMasterRecord],
    policy_alerts: list[PolicyAlert],
    predictions: list[PredictionOutput],
    dedup_results: list[DeduplicationResult],
    anomaly_signals: list[AnomalySignal],
    routing_cfg: dict[str, Any],
    stats_cfg: dict[str, Any],
    baseline_validation: Optional[dict[str, Any]] = None,
) -> list[EscalationItem]:
    """Combine parallel safety gate, ML predictions, dedup, and anomaly signals into 4-way dispositions."""
    raw_by_id = {r.record_id: r for r in raw_records}
    policy_by_id = {p.record_id: p for p in policy_alerts}
    pred_by_id = {p.record_id: p for p in predictions}
    dedup_by_id = {d.record_id: d for d in dedup_results}
    anom_by_key = {(a.store_id, a.issue_type): a for a in anomaly_signals}

    gates = stats_cfg.get("escalation_gates", {})
    min_indep = int(gates.get("min_independent_actionable_reports", 2))
    tau_act = float(gates.get("actionability_threshold_tau", 0.65))
    high_q = float(gates.get("high_q_threshold", 0.05))
    med_q = float(gates.get("medium_q_threshold", 0.15))

    escalations: list[EscalationItem] = []
    policy_handled_ids: set[str] = set()

    # 1. Mandatory independent HIGH_SAFETY_REVIEW for every policy trigger (vol=1)
    for rec in raw_records:
        pol = policy_by_id[rec.record_id]
        if not pol.policy_flag:
            continue
        policy_handled_ids.add(rec.record_id)
        pred = pred_by_id[rec.record_id]
        st = stores_by_id.get(rec.store_id)
        region = st.region if st is not None else "UNKNOWN"

        # Determine owning team strictly from policy_domain_routing config (never ordinary pred_issue)
        primary_domain, owner, issue_lbl = resolve_policy_domain_route(
            pol.matched_categories, routing_cfg
        )
        eid = "ESC-" + hashlib.sha256(f"POL|{rec.record_id}".encode("utf-8")).hexdigest()[:12]

        escalations.append(
            EscalationItem(
                escalation_id=eid,
                store_id=rec.store_id,
                region=region,
                issue_type=issue_lbl,
                owning_function=owner,
                pred_issue=pred.pred_issue,
                policy_domains=list(pol.matched_categories),
                pred_severity=pred.pred_severity,
                final_severity=SeverityLevel.HIGH,
                policy_flag=True,
                disposition=Disposition.HIGH_SAFETY_REVIEW,
                verification_status=VerificationStatus.UNVERIFIED,
                requires_human_review=True,
                classification_confidence=pred.issue_confidence,
                actionability_confidence=pred.actionability_prob,
                corroboration_confidence=_corroboration_confidence(1, 1),
                supporting_record_ids=[rec.record_id],
                verbatim_quotes=[rec.raw_text],
                matched_evidence_spans=list(pol.matched_spans),
                statistical_evidence={
                    "trigger": "mandatory_safety_policy_vol1",
                    "categories": pol.matched_categories,
                    "primary_policy_domain": primary_domain,
                    "pred_issue": pred.pred_issue,
                    "routing_override_applied": True,
                    "routing_source": "policy_domain_routing",
                    "is_quoted_or_denial": pol.is_quoted_or_denial,
                    "is_hypothetical": pol.is_hypothetical,
                },
                sla_target=lookup_sla_target("HIGH_SAFETY_REVIEW", routing_cfg),
            )
        )

    # 2. Group remaining eligible non-policy records by (store_id, pred_issue)
    grouped: dict[tuple[str, str], list[RawRecord]] = defaultdict(list)
    for rec in raw_records:
        if rec.record_id in policy_handled_ids:
            continue
        dedup = dedup_by_id[rec.record_id]
        if not dedup.eligible_for_counting:
            continue
        pred = pred_by_id[rec.record_id]
        grouped[(rec.store_id, pred.pred_issue)].append(rec)

    for (store_id, issue_type), grp_recs in sorted(grouped.items()):
        st = stores_by_id.get(store_id)
        region = st.region if st is not None else "UNKNOWN"
        anom = anom_by_key.get((store_id, issue_type))

        preds = [pred_by_id[r.record_id] for r in grp_recs]
        actionable_recs = [r for r, p in zip(grp_recs, preds) if p.actionability_prob >= tau_act]
        indep_count = len(actionable_recs)
        distinct_channels = len({r.source_channel for r in actionable_recs}) if actionable_recs else len({r.source_channel for r in grp_recs})

        mean_cls_conf = sum(p.issue_confidence for p in preds) / len(preds)
        mean_act_conf = sum(p.actionability_prob for p in preds) / len(preds)
        # Preserve most common classifier pred_severity (never overwritten for non-policy)
        sev_order = {SeverityLevel.HIGH: 2, SeverityLevel.MEDIUM: 1, SeverityLevel.LOW: 0}
        rep_pred_sev = max((p.pred_severity for p in preds), key=lambda s: sev_order[s])

        if (
            anom is not None
            and indep_count >= min_indep
            and mean_act_conf >= tau_act
            and anom.by_adjusted_q <= med_q
        ):
            disposition = Disposition.OPERATIONAL_ESCALATION
            is_high = anom.by_adjusted_q <= high_q
            final_sev = SeverityLevel.HIGH if is_high else SeverityLevel.MEDIUM
            ver_status = VerificationStatus.CORROBORATED if indep_count >= 2 else VerificationStatus.UNVERIFIED
            sla_key = "HIGH_OPERATIONAL" if is_high else "MEDIUM_OPERATIONAL"
            req_review = True
            q_tier = "HIGH_VALIDATED_5PCT_BY_FDR" if is_high else "MEDIUM_PERMISSIVE_SCREENING_15PCT"
            fdr_label = (
                f"q_BY <= {high_q:.2f} (Validated 5% BY FDR tier)"
                if is_high
                else f"{high_q:.2f} < q_BY <= {med_q:.2f} (Permissive 15% screening tier; NOT 5% FDR controlled)"
            )
            stat_ev = {
                "by_adjusted_q": anom.by_adjusted_q,
                "combined_p_value": anom.combined_p_value,
                "cusum_max_stat": anom.cusum_max_stat,
                "cusum_p_value": anom.cusum_p_value,
                "burst_horizon_p_value": anom.burst_horizon_p_value,
                "expected_rate_daily": anom.expected_rate_daily,
                "observed_horizon_count": anom.observed_horizon_count,
                "cold_start_status": anom.cold_start_status,
                "baseline_source": anom.baseline_source,
                "escalation_q_tier": q_tier,
                "fdr_tier_label": fdr_label,
                "validated_5pct_by_fdr": bool(is_high),
                "threshold_applied": float(high_q if is_high else med_q),
                "baseline_dispersion_status": (
                    str(baseline_validation.get("dispersion_status"))
                    if baseline_validation is not None
                    else "NOT_PROVIDED"
                ),
                "baseline_assumptions_valid": (
                    baseline_validation.get("assumptions_valid")
                    if baseline_validation is not None
                    else None
                ),
            }
        elif any(p.actionability_prob >= 0.50 for p in preds) and issue_type != "General_Praise_Noise":
            disposition = Disposition.WATCHLIST
            final_sev = rep_pred_sev
            ver_status = VerificationStatus.UNVERIFIED
            sla_key = "WATCHLIST"
            req_review = False
            stat_ev = (
                {
                    "by_adjusted_q": anom.by_adjusted_q,
                    "observed_horizon_count": anom.observed_horizon_count,
                    "note": "Single or sub-threshold complaint retained on watchlist",
                }
                if anom is not None
                else {"note": "Single or sub-threshold complaint retained on watchlist"}
            )
        else:
            disposition = Disposition.SUPPRESSED
            final_sev = rep_pred_sev
            ver_status = VerificationStatus.UNVERIFIED
            sla_key = "SUPPRESSED"
            req_review = False
            stat_ev = {"note": "Low actionability or non-operational chatter"}

        owner = route_issue_to_owner(issue_type, routing_cfg)
        eid = "ESC-" + hashlib.sha256(f"{store_id}|{issue_type}".encode("utf-8")).hexdigest()[:12]
        quotes = [r.raw_text for r in (actionable_recs or grp_recs)[:3]]

        escalations.append(
            EscalationItem(
                escalation_id=eid,
                store_id=store_id,
                region=region,
                issue_type=issue_type,
                owning_function=owner,
                pred_issue=issue_type,
                policy_domains=[],
                pred_severity=rep_pred_sev,
                final_severity=final_sev,
                policy_flag=False,
                disposition=disposition,
                verification_status=ver_status,
                requires_human_review=req_review,
                classification_confidence=float(mean_cls_conf),
                actionability_confidence=float(mean_act_conf),
                corroboration_confidence=_corroboration_confidence(indep_count, distinct_channels),
                supporting_record_ids=[r.record_id for r in grp_recs],
                verbatim_quotes=quotes,
                matched_evidence_spans=[],
                statistical_evidence=stat_ev,
                sla_target=lookup_sla_target(sla_key, routing_cfg),
            )
        )

    return escalations
