"""Weekly 1-page regional brief summary builder and ReportLab PDF exporter."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from feedback_engine.contracts import (
    AnomalySignal,
    DeduplicationResult,
    Disposition,
    EscalationItem,
    PredictionOutput,
    RawRecord,
    StoreMasterRecord,
)
from feedback_engine.security import mask_pii_for_display

RATE_UNITS_LABEL = "eligible reports / exposure weight w_s (store_size proxy)"


def _pdf_safe(text: Any, *, mask_pii: bool = False) -> str:
    s = str(text or "")
    if mask_pii:
        s = mask_pii_for_display(s)
    # Strip ASCII control characters other than space/tab/newline before XML escaping
    s = "".join(ch if (ord(ch) >= 32 or ch in "\n\t") else " " for ch in s)
    return xml_escape(s, entities={'"': "&quot;", "'": "&apos;"})


def classify_wow_trend(current_rate: float, previous_rate: float) -> dict[str, Any]:
    """Canonical week-over-week trend calculation shared by dashboard views and ReportLab PDF."""
    curr = max(0.0, float(current_rate))
    prev = max(0.0, float(previous_rate))
    if prev <= 1e-9:
        if curr > 1e-9:
            return {
                "current_norm_rate": round(curr, 3),
                "previous_norm_rate": 0.0,
                "pct_change": None,
                "direction": "NEW_THIS_WEEK",
                "trend_label": "NEW_THIS_WEEK",
            }
        return {
            "current_norm_rate": 0.0,
            "previous_norm_rate": 0.0,
            "pct_change": 0.0,
            "direction": "NO_ACTIVITY",
            "trend_label": "NO_ACTIVITY",
        }

    pct = ((curr - prev) / prev) * 100.0
    if curr <= 1e-9:
        return {
            "current_norm_rate": 0.0,
            "previous_norm_rate": round(prev, 3),
            "pct_change": -100.0,
            "direction": "DOWN",
            "trend_label": "↓ -100%",
        }
    if pct >= 15.0:
        lbl = "↑ >999%" if pct > 999.0 else f"↑ +{pct:.0f}%"
        direction = "UP"
    elif pct <= -15.0:
        lbl = f"↓ {pct:.0f}%"
        direction = "DOWN"
    else:
        lbl = f"→ {pct:+.0f}%"
        direction = "FLAT"
    return {
        "current_norm_rate": round(curr, 3),
        "previous_norm_rate": round(prev, 3),
        "pct_change": round(pct, 1),
        "direction": direction,
        "trend_label": lbl,
    }


def _trend_arrow(current_rate: float, previous_rate: float) -> str:
    return str(classify_wow_trend(current_rate, previous_rate)["trend_label"])


def build_regional_summary(
    region: str,
    raw_records: list[RawRecord],
    stores_by_id: dict[str, StoreMasterRecord],
    predictions: list[PredictionOutput],
    dedup_results: list[DeduplicationResult],
    escalations: list[EscalationItem],
    anomaly_signals: list[AnomalySignal],
    horizon_end: datetime,
    exposure_weights: dict[str, float],
    baseline_validation: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Aggregate regional top-5 issues, emerging spikes, and verbatim quotes."""
    pred_by_id = {p.record_id: p for p in predictions}
    dedup_by_id = {d.record_id: d for d in dedup_results}
    esc_by_region = [e for e in escalations if e.region == region]

    # Map record_id -> routed escalation issue_type (policy overrides take precedence over raw pred_issue)
    rec_to_esc: dict[str, EscalationItem] = {}
    for esc in sorted(esc_by_region, key=lambda e: 0 if e.policy_flag else 1):
        for rid in esc.supporting_record_ids:
            rec_to_esc.setdefault(rid, esc)

    curr_start = horizon_end - timedelta(days=7)
    prev_start = horizon_end - timedelta(days=14)

    curr_norm_rates: dict[str, float] = defaultdict(float)
    prev_norm_rates: dict[str, float] = defaultdict(float)
    issue_stores: dict[str, set[str]] = defaultdict(set)
    issue_quotes: dict[str, list[str]] = defaultdict(list)
    any_synthetic = False
    synth_tags: set[str] = set()

    for rec in raw_records:
        st = stores_by_id.get(rec.store_id)
        if st is None or st.region != region:
            continue
        prov_tag = str(rec.provenance_tag or "").strip()
        if prov_tag.upper().startswith("SYNTHETIC_"):
            any_synthetic = True
            synth_tags.add(prov_tag)
        if not dedup_by_id[rec.record_id].eligible_for_counting:
            continue
        esc = rec_to_esc.get(rec.record_id)
        pred = pred_by_id[rec.record_id]
        eff_issue = esc.issue_type if esc is not None else pred.pred_issue
        if eff_issue == "General_Praise_Noise":
            continue
        w_s = exposure_weights.get(rec.store_id, 1.0)
        if curr_start < rec.timestamp <= horizon_end:
            curr_norm_rates[eff_issue] += 1.0 / max(w_s, 0.1)
            issue_stores[eff_issue].add(rec.store_id)
            if len(issue_quotes[eff_issue]) < 2:
                issue_quotes[eff_issue].append(rec.raw_text)
        elif prev_start < rec.timestamp <= curr_start:
            prev_norm_rates[eff_issue] += 1.0 / max(w_s, 0.1)

    # Combine regional rate with escalation priority for Top-5 ranking
    all_issues = set(curr_norm_rates.keys()) | {
        e.issue_type for e in esc_by_region if e.disposition != Disposition.SUPPRESSED
    }
    ranked_rows = []
    for iss in all_issues:
        iss_escs = [e for e in esc_by_region if e.issue_type == iss and e.disposition != Disposition.SUPPRESSED]
        has_safety = any(e.disposition == Disposition.HIGH_SAFETY_REVIEW for e in iss_escs)
        has_op_high = any(
            e.disposition == Disposition.OPERATIONAL_ESCALATION and e.final_severity.value == "HIGH" for e in iss_escs
        )
        score = (1000.0 if has_safety else 0.0) + (300.0 if has_op_high else 0.0) + curr_norm_rates.get(iss, 0.0)
        top_esc = iss_escs[0] if iss_escs else None
        trend_info = classify_wow_trend(curr_norm_rates.get(iss, 0.0), prev_norm_rates.get(iss, 0.0))
        ranked_rows.append(
            {
                "issue_type": iss,
                "score": score,
                "owner": top_esc.owning_function if top_esc else "Store Ops",
                "severity": top_esc.final_severity.value if top_esc else "LOW",
                "verification": top_esc.verification_status.value if top_esc else "UNVERIFIED",
                "disposition": top_esc.disposition.value if top_esc else "WATCHLIST",
                "affected_stores": sorted(issue_stores.get(iss, set()) | {e.store_id for e in iss_escs}),
                "trend": trend_info["trend_label"],
                "trend_direction": trend_info["direction"],
                "trend_pct_change": trend_info["pct_change"],
                "current_norm_rate": trend_info["current_norm_rate"],
                "previous_norm_rate": trend_info["previous_norm_rate"],
                "quotes": (top_esc.verbatim_quotes if top_esc else issue_quotes.get(iss, []))[:2],
            }
        )

    ranked_rows.sort(key=lambda x: (-x["score"], x["issue_type"]))
    top5 = ranked_rows[:5]

    emerging_and_safety = [
        e
        for e in esc_by_region
        if e.disposition in {Disposition.HIGH_SAFETY_REVIEW, Disposition.OPERATIONAL_ESCALATION}
    ]
    disp_counts = defaultdict(int)
    for e in esc_by_region:
        disp_counts[e.disposition.value] += 1

    return {
        "region": region,
        "horizon_end": horizon_end.isoformat(),
        "current_window_start": curr_start.isoformat(),
        "previous_window_start": prev_start.isoformat(),
        "rate_units": RATE_UNITS_LABEL,
        "is_synthetic_dev": any_synthetic,
        "synthetic_tags": sorted(synth_tags),
        "top5_issues": top5,
        "priority_alerts": emerging_and_safety,
        "disposition_counts": dict(disp_counts),
        "anomaly_count": len([a for a in anomaly_signals if a.region == region]),
        "baseline_validation": baseline_validation or {},
    }


def export_regional_brief_pdf(
    summary: dict[str, Any],
    output_path: str | Path,
) -> Path:
    """Render a compact 1-page landscape regional brief PDF using ReportLab."""
    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)

    doc = SimpleDocTemplate(
        str(out_file),
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=10 * mm,
        bottomMargin=10 * mm,
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "TitleBar",
        parent=styles["Heading1"],
        fontSize=15,
        textColor=colors.HexColor("#1F4788"),
        spaceAfter=4,
    )
    sub_style = ParagraphStyle(
        "SubMeta",
        parent=styles["Normal"],
        fontSize=8.5,
        textColor=colors.HexColor("#334155"),
        spaceAfter=6,
    )
    sec_style = ParagraphStyle(
        "SectionHdr",
        parent=styles["Heading2"],
        fontSize=10.5,
        textColor=colors.HexColor("#1F4788"),
        spaceBefore=4,
        spaceAfter=3,
    )
    cell_style = ParagraphStyle(
        "Cell",
        parent=styles["Normal"],
        fontSize=7.8,
        leading=9.5,
        textColor=colors.HexColor("#1E293B"),
    )
    warn_style = ParagraphStyle(
        "WarnBanner",
        parent=styles["Normal"],
        fontSize=8.5,
        textColor=colors.HexColor("#991B1B"),
        spaceAfter=4,
    )

    elements = []
    elements.append(
        Paragraph(
            f"Feedback Engine — Weekly Regional Intelligence Brief: {_pdf_safe(summary['region'])} Region",
            title_style,
        )
    )
    if summary.get("is_synthetic_dev"):
        tags_lbl = ", ".join(summary.get("synthetic_tags") or ["SYNTHETIC_DEV_ONLY"])
        elements.append(
            Paragraph(
                f"<b>DEV / SYNTHETIC FIXTURE RUN ({_pdf_safe(tags_lbl)}):</b> Illustrative integration output; not measured organiser Round 2 results.",
                warn_style,
            )
        )
    bval = summary.get("baseline_validation") or {}
    if bval.get("dispersion_status") == "FAILED_OVERDISPERSION_ASSUMPTION":
        elements.append(
            Paragraph(
                f"<b>STATISTICAL DISPERSION WARNING (FAILED_OVERDISPERSION_ASSUMPTION):</b> "
                f"{_pdf_safe(bval.get('dispersion_warning', 'Overdispersion detected; q_BY <= 0.05 calibration violated.'))}",
                warn_style,
            )
        )

    counts = summary.get("disposition_counts", {})
    curr_w_s = str(summary.get("current_window_start", ""))[:10]
    prev_w_s = str(summary.get("previous_window_start", ""))[:10]
    win_txt = (
        f" | WoW: {curr_w_s}..{str(summary['horizon_end'])[:10]} vs {prev_w_s}..{curr_w_s}"
        if curr_w_s and prev_w_s
        else ""
    )
    elements.append(
        Paragraph(
            f"Horizon End: {_pdf_safe(str(summary['horizon_end'])[:10])}{_pdf_safe(win_txt)} | "
            f"Safety Reviews: {counts.get('HIGH_SAFETY_REVIEW', 0)} | "
            f"Operational Escalations: {counts.get('OPERATIONAL_ESCALATION', 0)} | "
            f"Watchlist: {counts.get('WATCHLIST', 0)} | "
            f"Suppressed Noise: {counts.get('SUPPRESSED', 0)}",
            sub_style,
        )
    )

    # Top 5 Table
    elements.append(
        Paragraph("Top 5 Regional Issues (Exposure-Adjusted Ranking; units: eligible reports / w_s)", sec_style)
    )
    top_data = [
        ["Rank", "Issue Type", "Owner", "Severity / Status", "Trend (WoW)", "Stores", "Verbatim Evidence Quote"]
    ]
    for idx, row in enumerate(summary.get("top5_issues", []), start=1):
        quotes_txt = " / ".join(f'"{_pdf_safe(q[:90], mask_pii=True)}"' for q in row["quotes"][:1]) or "N/A"
        top_data.append(
            [
                str(idx),
                Paragraph(_pdf_safe(row["issue_type"]), cell_style),
                Paragraph(_pdf_safe(row["owner"]), cell_style),
                Paragraph(_pdf_safe(f"{row['severity']} ({row['verification']})"), cell_style),
                Paragraph(_pdf_safe(row["trend"]), cell_style),
                Paragraph(_pdf_safe(", ".join(row["affected_stores"][:4])), cell_style),
                Paragraph(quotes_txt, cell_style),
            ]
        )
    if len(top_data) == 1:
        top_data.append(["-", "No regional issues recorded", "-", "-", "-", "-", "-"])

    t1 = Table(top_data, colWidths=[12 * mm, 42 * mm, 27 * mm, 36 * mm, 32 * mm, 30 * mm, 93 * mm])
    t1.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F4788")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTSIZE", (0, 0), (-1, 0), 8),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    elements.append(t1)
    elements.append(Spacer(1, 4))

    # Priority Safety & Emerging Store-Level Spikes
    elements.append(Paragraph("Safety Reviews (Vol=1, Unverified) & Local Store-Size Spikes", sec_style))
    alert_data = [["Disposition", "Store", "Issue", "Owner", "Evidence / Statistical Basis", "Verbatim Quote"]]
    for e in summary.get("priority_alerts", [])[:6]:
        if e.policy_flag:
            domains = ", ".join(e.policy_domains or e.statistical_evidence.get("categories", []))
            pred_iss = e.pred_issue or e.statistical_evidence.get("pred_issue")
            pred_note = f" (ML pred: {pred_iss})" if pred_iss and pred_iss != e.issue_type else ""
            ev_txt = f"Policy [{domains}] spans: {', '.join(e.matched_evidence_spans[:3])}{pred_note}"
        else:
            se = e.statistical_evidence
            tier_tag = (
                "5% BY FDR (<=0.05)"
                if se.get("by_adjusted_q", 1.0) <= 0.05
                else "15% Screening (0.05-0.15; not 5% FDR)"
            )
            ev_txt = (
                f"BY q={se.get('by_adjusted_q', 1.0):.4f} [{tier_tag}], "
                f"CUSUM M={se.get('cusum_max_stat', 0.0):.2f}, "
                f"obs={se.get('observed_horizon_count', 0)}"
            )
        q_txt = f'"{_pdf_safe(e.verbatim_quotes[0][:85], mask_pii=True)}"' if e.verbatim_quotes else "-"
        alert_data.append(
            [
                Paragraph(
                    f"{_pdf_safe(e.disposition.value)}<br/>({_pdf_safe(e.verification_status.value)})", cell_style
                ),
                Paragraph(_pdf_safe(e.store_id), cell_style),
                Paragraph(_pdf_safe(e.issue_type), cell_style),
                Paragraph(_pdf_safe(e.owning_function), cell_style),
                Paragraph(_pdf_safe(ev_txt), cell_style),
                Paragraph(q_txt, cell_style),
            ]
        )
    if len(alert_data) == 1:
        alert_data.append(
            [
                Paragraph("None", cell_style),
                Paragraph("-", cell_style),
                Paragraph("-", cell_style),
                Paragraph("-", cell_style),
                Paragraph("No HIGH safety reviews or statistical escalations triggered", cell_style),
                Paragraph("-", cell_style),
            ]
        )

    t2 = Table(alert_data, colWidths=[44 * mm, 20 * mm, 38 * mm, 28 * mm, 64 * mm, 78 * mm])
    t2.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#991B1B")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTSIZE", (0, 0), (-1, 0), 8),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#FEF2F2"), colors.white]),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#FCA5A5")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    elements.append(t2)

    doc.build(elements)
    return out_file
