"""One-page regional brief PDFs rendered from the weekly view-model (ReportLab, uncompressed text streams so a
test can check every number in the PDF against the view-model)."""

from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .view_model import SYNTHETIC_NOTICE, RegionView, WeekView, escalation_rule, top_issue_table

BASE = ParagraphStyle("base", fontName="Helvetica", fontSize=7.6, leading=9.2)
SMALL = ParagraphStyle("small", parent=BASE, fontSize=7, leading=8.4, textColor=colors.HexColor("#333333"))
H1 = ParagraphStyle("h1", parent=BASE, fontName="Helvetica-Bold", fontSize=13, leading=15)
H2 = ParagraphStyle("h2", parent=BASE, fontName="Helvetica-Bold", fontSize=8.5, leading=10, spaceBefore=3, spaceAfter=1)


def pdf_text(text: object) -> str:
    """Text as the PDF shows it: Latin-1 only (base fonts), whitespace collapsed. Display only."""
    t = " ".join(str(text).split())
    return t.encode("latin-1", "ignore").decode("latin-1").strip()


def _p(text, style=BASE) -> Paragraph:
    return Paragraph(escape(pdf_text(text)), style)


def _story(view: WeekView, region: RegionView, quote_chars: int) -> list:
    s = [
        _p(f"Voice of Store - {region.region} region - week of {view.week_start}", H1),
        _p(
            f"{region.n_stores} stores | {region.n_records} records "
            f"this week, {region.n_actionable} predicted actionable | "
            f"trend compares with the week of {view.prev_week_start} | rates are per 1,000 weekly footfall",
            SMALL,
        ),
        Spacer(1, 2 * mm),
        _p("Top issues (P3 weekly operational; ranked by rate x mean severity weight)", H2),
    ]
    tbl = top_issue_table(region)
    if len(tbl):
        data = [list(tbl.columns)] + [[_p(v) for v in row] for row in tbl.astype(str).values.tolist()]
        widths = [10 * mm, 78 * mm, 22 * mm, 15 * mm, 15 * mm, 23 * mm, 16 * mm, 13 * mm, 26 * mm, 9 * mm, 12 * mm]
        t = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
        t.setStyle(
            TableStyle(
                [
                    ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 6.8),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8edf3")),
                    ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#b0b8c4")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 1.2),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 1.2),
                ]
            )
        )
        s.append(t)
    else:
        s.append(_p("No actionable operational records attributed to this region this week."))

    s.append(_p("Evidence quotes (verbatim, PII masked; 2 per issue)", H2))
    for x in region.top_issues:
        stores = ", ".join(x.affected_stores[:4]) + (
            f" +{len(x.affected_stores) - 4} more" if len(x.affected_stores) > 4 else ""
        )
        s.append(_p(f"#{x.rank} {x.issue_type_id} - stores: {stores}", SMALL))
        for q in x.quotes:
            text = pdf_text(q.text)
            if len(text) > quote_chars:
                text = text[: quote_chars - 3].rstrip() + "..."
            s.append(_p(f'   "{text}" [{q.feedback_id}, {q.channel}, {q.date}, {q.attribution}]', SMALL))

    s.append(_p(f"P2 emerging store issues flagged this week ({len(region.flags)})", H2))
    if len(region.flags):
        for f in region.flags.itertuples():
            s.append(
                _p(
                    f"{f.store_name}: {f.issue_type_id} {f.issue_type} - "
                    f"owner {f.owner} - {f.n_evidence} evidence records - "
                    f"confidence {float(f.confidence):.2f}",
                    SMALL,
                )
            )
    else:
        s.append(_p("None this week.", SMALL))

    s.append(_p(f"P1 safety review items this week ({len(region.p1)}, all Unverified until a person confirms)", H2))
    if len(region.p1):
        counts = region.p1.groupby(["issue_type_id"]).size().sort_values(ascending=False)
        s.append(
            _p(
                "By type: "
                + ", ".join(f"{k} {v}" for k, v in counts.items())
                + f". Review target: {view.config['safety_review_target']} (our recommendation, not an organiser SLA). "
                "Full list in the dashboard's Safety Review Queue.",
                SMALL,
            )
        )
    else:
        s.append(_p("None this week.", SMALL))

    s.append(Spacer(1, 1.5 * mm))
    s.append(_p(view.precision_statement, SMALL))
    s.append(_p("Escalation rule: " + escalation_rule(view.config["top_n"]), SMALL))
    s.append(_p(SYNTHETIC_NOTICE + " Severity mix: C critical, H high, M medium, L low.", SMALL))
    return s


def render_region_pdf(view: WeekView, region: str, path: str | Path) -> int:
    """Write one region's brief; returns the page count (shrinks quotes until it fits one page)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    pages = 0
    for quote_chars in (150, 120, 95, 70, 50):
        pages = 0

        def count(_c, _d):
            nonlocal pages
            pages += 1

        doc = SimpleDocTemplate(
            str(path),
            pagesize=landscape(A4),
            leftMargin=10 * mm,
            rightMargin=10 * mm,
            topMargin=8 * mm,
            bottomMargin=8 * mm,
            title=f"Voice of Store brief - {region} - {view.week_start}",
            invariant=1,
            pageCompression=0,
        )
        doc.build(_story(view, view.regions[region], quote_chars), onFirstPage=count, onLaterPages=count)
        if pages == 1:
            break
    return pages


def render_all(view: WeekView, out_dir: str | Path) -> dict:
    """Render the one-page brief of every region; returns region -> PDF path."""
    out_dir = Path(out_dir)
    return {r: render_region_pdf(view, r, out_dir / f"brief_{r}_{view.week_start}.pdf") for r in sorted(view.regions)}
