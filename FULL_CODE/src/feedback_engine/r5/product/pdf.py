"""One-page regional brief PDFs rendered from the weekly view-model (ReportLab).

The page is laid out in numbered sections: a header band, a KPI strip, the top-issue table, three small charts
with labelled axes and units, evidence quotes, P2 emerging flags, P1 safety items, and a footer with the
precision statement and escalation rule. Every figure comes from the same ``WeekView`` the dashboard shows.
Text streams are uncompressed so a test can check every number in the PDF against the view-model.
"""

from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

import pandas as pd
from reportlab.graphics.shapes import Circle, Drawing, Line, PolyLine, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .view_model import SYNTHETIC_NOTICE, RegionView, WeekView, escalation_rule, top_issue_table

# Palette shared with the dashboard (ui/theme.py).
INK = colors.HexColor("#1c1b19")
INK2 = colors.HexColor("#5f5b54")
INK3 = colors.HexColor("#8a857c")
LINE = colors.HexColor("#e6e2db")
BG = colors.HexColor("#f7f6f3")
ACCENT = colors.HexColor("#c2410c")
BLUE = colors.HexColor("#2563a8")
GREY_BAR = colors.HexColor("#c9c4ba")
SEV_COLOURS = {
    "critical": colors.HexColor("#a3271a"),
    "high": colors.HexColor("#c2410c"),
    "medium": colors.HexColor("#d9a441"),
    "low": colors.HexColor("#9fb7d4"),
}
TREND_HEX = {"UP": "#a3271a", "DOWN": "#1d6b3a", "NEW": "#c2410c"}

PAGE_W, PAGE_H = landscape(A4)
MARGIN = 9 * mm
CONTENT_W = PAGE_W - 2 * MARGIN
GAP = 4 * mm

BASE = ParagraphStyle("base", fontName="Helvetica", fontSize=7.4, leading=9, textColor=INK)
SMALL = ParagraphStyle("small", parent=BASE, fontSize=6.6, leading=8, textColor=INK2)
TINY = ParagraphStyle("tiny", parent=BASE, fontSize=6.1, leading=7.4, textColor=INK2)
QUOTE = ParagraphStyle("quote", parent=TINY, leftIndent=8)
CELL = ParagraphStyle("cell", parent=BASE, fontSize=6.8, leading=8.2)
CELL_HEAD = ParagraphStyle("cellh", parent=CELL, fontName="Helvetica-Bold", fontSize=6.1, textColor=INK2)
SECTION = ParagraphStyle(
    "section", parent=BASE, fontName="Helvetica-Bold", fontSize=8.4, leading=10, textColor=INK, spaceAfter=3
)
KPI_LABEL = ParagraphStyle("kpil", parent=BASE, fontName="Helvetica-Bold", fontSize=5.9, leading=7, textColor=INK2)
KPI_VALUE = ParagraphStyle("kpiv", parent=BASE, fontName="Helvetica-Bold", fontSize=15, leading=18, textColor=INK)
KPI_SUB = ParagraphStyle("kpis", parent=BASE, fontSize=6, leading=7.2, textColor=INK3)
HEAD_EYEBROW = ParagraphStyle(
    "he", parent=BASE, fontName="Helvetica-Bold", fontSize=6.6, leading=8, textColor=colors.HexColor("#f0b89a")
)
HEAD_TITLE = ParagraphStyle(
    "ht", parent=BASE, fontName="Helvetica-Bold", fontSize=17, leading=20, textColor=colors.white
)
P1_BIG = ParagraphStyle("p1big", parent=BASE, leading=17)
HEAD_META = ParagraphStyle("hm", parent=BASE, fontSize=7, leading=9, textColor=colors.HexColor("#d6d1c8"))


def pdf_text(text: object) -> str:
    """Text as the PDF shows it: Latin-1 only (base fonts), whitespace collapsed. Display only."""
    t = " ".join(str(text).split())
    return t.encode("latin-1", "ignore").decode("latin-1").strip()


def _e(text: object) -> str:
    return escape(pdf_text(text))


def _p(text, style=BASE) -> Paragraph:
    return Paragraph(_e(text), style)


def _section(n: int, title: str, note: str = "") -> Paragraph:
    """A numbered section heading with an optional grey note on the same line."""
    extra = f'   <font name="Helvetica" size="6.3" color="#8a857c">{_e(note)}</font>' if note else ""
    return Paragraph(f'<font color="#c2410c">{n}</font>   {_e(title)}{extra}', SECTION)


# ---------------------------------------------------------------------------------------------- charts
def _label(d: Drawing, x: float, y: float, text: str, anchor: str = "start", size: float = 5.6, color=INK3) -> None:
    d.add(String(x, y, pdf_text(text), fontName="Helvetica", fontSize=size, fillColor=color, textAnchor=anchor))


def chart_rates(region: RegionView, width: float, height: float) -> Drawing:
    """Paired horizontal bars: actionable records per 1,000 footfall, this week vs last week, per top issue."""
    d = Drawing(width, height)
    rows = region.top_issues
    if not rows:
        _label(d, 0, height / 2, "No ranked issues this week.")
        return d
    label_w, top, bottom = 16 * mm, 10, 16
    plot_w = width - label_w - 20
    vmax = max(max(x.rate, x.rate_prev) for x in rows) or 1.0
    band = (height - top - bottom) / len(rows)
    bar_h = min(4.6, band / 2.7)
    for i, x in enumerate(rows):
        yc = bottom + band * (len(rows) - i - 0.5)
        _label(d, 0, yc - 2, f"#{x.rank} {x.issue_type_id}", size=6, color=INK)
        w_now, w_prev = plot_w * x.rate / vmax, plot_w * x.rate_prev / vmax
        d.add(Rect(label_w, yc + 0.5, max(w_now, 0.6), bar_h, fillColor=BLUE, strokeColor=None))
        d.add(Rect(label_w, yc - bar_h - 0.5, max(w_prev, 0.6), bar_h, fillColor=GREY_BAR, strokeColor=None))
        _label(d, label_w + w_now + 2, yc + 1.2, f"{x.rate:.3f}", size=5.4, color=INK)
    d.add(Line(label_w, bottom - 2, label_w + plot_w, bottom - 2, strokeColor=INK3, strokeWidth=0.5))
    _label(d, label_w, bottom - 9, "0")
    _label(d, label_w + plot_w, bottom - 9, f"{vmax:.3f}", "end")
    _label(d, label_w + plot_w / 2, bottom - 15, "actionable records per 1,000 weekly footfall", "middle")
    d.add(Rect(label_w, height - 6, 6, 4, fillColor=BLUE, strokeColor=None))
    _label(d, label_w + 8, height - 5.6, "this week")
    d.add(Rect(label_w + 42, height - 6, 6, 4, fillColor=GREY_BAR, strokeColor=None))
    _label(d, label_w + 50, height - 5.6, "last week")
    return d


def chart_severity(view: WeekView, region: RegionView, width: float, height: float) -> Drawing:
    """Vertical bars: this week's predicted-actionable records in the region, by predicted severity."""
    d = Drawing(width, height)
    rec = view.records
    rec = rec[(rec["region"] == region.region) & (pd.to_numeric(rec["actionable"]).astype(int) == 1)]
    order = ["low", "medium", "high", "critical"]
    counts = [int((rec["severity"] == s).sum()) for s in order]
    top, bottom, left = 9, 16, 2
    plot_h = height - top - bottom
    vmax = max(counts) or 1
    slot = (width - left) / len(order)
    bw = slot * 0.55
    for i, (s, c) in enumerate(zip(order, counts, strict=False)):
        x = left + slot * i + (slot - bw) / 2
        h = plot_h * c / vmax
        d.add(Rect(x, bottom, bw, max(h, 0.6), fillColor=SEV_COLOURS[s], strokeColor=None))
        _label(d, x + bw / 2, bottom + h + 2, f"{c:,}", "middle", 6, INK)
        _label(d, x + bw / 2, bottom - 7, s, "middle")
    d.add(Line(left, bottom, width, bottom, strokeColor=INK3, strokeWidth=0.5))
    _label(d, left, 1, "records predicted actionable")
    return d


def chart_trend(history: pd.DataFrame | None, region: RegionView, width: float, height: float) -> Drawing:
    """Line: actionable records per 1,000 weekly footfall in the region, for recent weeks up to this one."""
    d = Drawing(width, height)
    if history is None or history.empty or region.footfall <= 0:
        _label(d, 0, height / 2, "Weekly history not supplied for this run.")
        return d
    h = history.sort_values("week_start").reset_index(drop=True)
    vals = [1000 * float(a) / region.footfall for a in h["actionable"]]
    top, bottom, left, right = 10, 16, 3, 16
    plot_w, plot_h = width - left - right, height - top - bottom
    vmax = (max(vals) * 1.15) or 1.0
    step = plot_w / max(len(vals) - 1, 1)
    pts: list[float] = []
    for i, v in enumerate(vals):
        pts += [left + step * i, bottom + plot_h * v / vmax]
    d.add(Line(left, bottom, left + plot_w, bottom, strokeColor=INK3, strokeWidth=0.5))
    d.add(PolyLine(pts, strokeColor=BLUE, strokeWidth=1.3))
    for i in range(len(vals)):
        last = i == len(vals) - 1
        d.add(
            Circle(
                pts[2 * i],
                pts[2 * i + 1],
                1.9 if last else 1.1,
                fillColor=ACCENT if last else BLUE,
                strokeColor=colors.white,
                strokeWidth=0.5,
            )
        )
    _label(d, pts[-2] + 3, pts[-1] - 2, f"{vals[-1]:.2f}", size=6, color=INK)
    _label(d, left, bottom - 7, pd.Timestamp(h["week_start"].iloc[0]).strftime("%d %b"))
    _label(d, left + plot_w, bottom - 7, pd.Timestamp(h["week_start"].iloc[-1]).strftime("%d %b"), "end")
    _label(d, left, 1, f"per 1,000 footfall, last {len(vals)} weeks")
    return d


def region_history(records: pd.DataFrame, week_start: str, weeks: int = 8) -> pd.DataFrame:
    """Per region and week up to ``week_start`` (no later week): records, predicted actionable and P1 counts.

    ``records`` is ``overview.period_records(bundle, predictions)``.
    """
    end = pd.Timestamp(week_start)
    r = records[records["week_start"] <= end]
    keep = sorted(r["week_start"].unique())[-weeks:]
    r = r[r["week_start"].isin(keep)]
    return (
        r.groupby(["region", "week_start"])
        .agg(records=("feedback_id", "size"), actionable=("actionable", "sum"), p1=("p1", "sum"))
        .reset_index()
    )


# ------------------------------------------------------------------------------------------- layout
_NO_PAD = [
    ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ("LEFTPADDING", (0, 0), (-1, -1), 0),
    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
    ("TOPPADDING", (0, 0), (-1, -1), 0),
    ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
]


def _row(cells: list, widths: list[float], boxed: bool = False, pad: float = 6) -> Table:
    """Cells side by side with a fixed gutter. ``boxed`` draws each cell as a bordered card; because the cards
    share one table row they always have the same height, so a row of cards lines up top and bottom."""
    data, cw, style = [], [], list(_NO_PAD)
    for i, (c, w) in enumerate(zip(cells, widths, strict=False)):
        if i:
            data.append("")
            cw.append(GAP)
        col = len(data)
        data.append(c)
        cw.append(w)
        if boxed:
            style += [
                ("BOX", (col, 0), (col, 0), 0.6, LINE),
                ("BACKGROUND", (col, 0), (col, 0), colors.white),
                ("LEFTPADDING", (col, 0), (col, 0), pad),
                ("RIGHTPADDING", (col, 0), (col, 0), pad),
                ("TOPPADDING", (col, 0), (col, 0), pad - 1),
                ("BOTTOMPADDING", (col, 0), (col, 0), pad - 1),
            ]
    t = Table([data], colWidths=cw)
    t.setStyle(TableStyle(style))
    return t


def _header(view: WeekView, region: RegionView) -> Table:
    end = (pd.Timestamp(view.week_start) + pd.Timedelta(days=6)).strftime("%Y-%m-%d")
    left = [_p("FEEDBACK ENGINE  |  REGIONAL BRIEF  |  RT-05", HEAD_EYEBROW), _p(f"{region.region} region", HEAD_TITLE)]
    right = [
        _p(f"Week of {view.week_start} (Monday) to {end} (Sunday)", HEAD_META),
        _p(f"Data up to {view.as_of}. Trend compares with the week of {view.prev_week_start}.", HEAD_META),
        _p("Rates are actionable records per 1,000 weekly footfall of the region's stores.", HEAD_META),
    ]
    t = Table([[left, right]], colWidths=[CONTENT_W * 0.42, CONTENT_W * 0.58])
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), INK),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("LINEBELOW", (0, 0), (-1, -1), 2.2, ACCENT),
            ]
        )
    )
    return t


def _kpis(region: RegionView) -> Table:
    share = f"{100 * region.n_actionable / region.n_records:.0f}% of records" if region.n_records else "no records"
    items = [
        ("STORES", f"{region.n_stores}", f"{region.footfall:,.0f} weekly footfall"),
        ("RECORDS THIS WEEK", f"{region.n_records}", "attributed to the region"),
        ("PREDICTED ACTIONABLE", f"{region.n_actionable}", share),
        ("P1 SAFETY ITEMS", f"{len(region.p1)}", "unverified until a person confirms"),
        ("P2 EMERGING FLAGS", f"{len(region.flags)}", "detector flags this week"),
    ]
    w = (CONTENT_W - GAP * (len(items) - 1)) / len(items)
    cells = [[_p(a, KPI_LABEL), _p(b, KPI_VALUE), _p(c, KPI_SUB)] for a, b, c in items]
    return _row(cells, [w] * len(items), boxed=True)


def _issue_table(region: RegionView, width: float) -> Table | Paragraph:
    tbl = top_issue_table(region)
    if not len(tbl):
        return _p("No actionable operational records attributed to this region this week.", SMALL)
    cols = list(tbl.columns)
    rel = {
        "Rank": 0.045,
        "Issue": 0.29,
        "Owner": 0.105,
        "This week": 0.065,
        "Last week": 0.065,
        "Rate /1k footfall": 0.085,
        "Prev rate": 0.07,
        "Trend": 0.06,
        "Severity mix": 0.095,
        "P1": 0.035,
        "Stores": 0.062,
    }
    total = sum(rel.get(c, 0.07) for c in cols)
    widths = [width * rel.get(c, 0.07) / total for c in cols]
    head = [_p(c.upper(), CELL_HEAD) for c in cols]
    body = []
    for row in tbl.astype(str).values.tolist():
        cells = []
        for c, v in zip(cols, row, strict=False):
            if c == "Trend" and v in TREND_HEX:
                cells.append(Paragraph(f'<font color="{TREND_HEX[v]}"><b>{_e(v)}</b></font>', CELL))
            elif c == "Issue":
                iid, _, name = v.partition(" ")
                cells.append(Paragraph(f"<b>{_e(iid)}</b> {_e(name)}", CELL))
            else:
                cells.append(_p(v, CELL))
        body.append(cells)
    t = Table([head, *body], colWidths=widths, repeatRows=1)
    t.setStyle(
        TableStyle(
            [
                ("LINEBELOW", (0, 0), (-1, 0), 0.8, INK),
                ("LINEBELOW", (0, 1), (-1, -1), 0.4, LINE),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, BG]),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LEFTPADDING", (0, 0), (-1, -1), 2.5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 2.5),
            ]
        )
    )
    return t


def _quotes(region: RegionView, quote_chars: int) -> list:
    out: list = []
    for x in region.top_issues:
        more = f" +{len(x.affected_stores) - 3} more" if len(x.affected_stores) > 3 else ""
        stores = ", ".join(x.affected_stores[:3]) + more
        out.append(
            Paragraph(
                f'<font color="#c2410c"><b>#{x.rank}</b></font> <b>{_e(x.issue_type_id)}</b> '
                f'<font color="#5f5b54">{_e(x.issue_type)}  |  stores: {_e(stores)}</font>',
                SMALL,
            )
        )
        for q in x.quotes:
            text = pdf_text(q.text)
            if len(text) > quote_chars:
                text = text[: quote_chars - 3].rstrip() + "..."
            out.append(
                Paragraph(
                    f'"{escape(text)}" <font color="#8a857c">{_e(q.feedback_id)}, {_e(q.channel)}, {_e(q.date)}, '
                    f"{_e(q.attribution)}</font>",
                    QUOTE,
                )
            )
        out.append(Spacer(1, 1.5))
    return out or [_p("No ranked issues this week.", SMALL)]


def _flags(region: RegionView) -> list:
    if not len(region.flags):
        return [_p("None this week.", SMALL)]
    out: list = []
    for f in region.flags.itertuples():
        out += [
            Paragraph(
                f"<b>{_e(f.store_name)}</b><br/><font color='#5f5b54'>{_e(f.issue_type_id)} {_e(f.issue_type)}<br/>"
                f"owner {_e(f.owner)}; {f.n_evidence} evidence records; confidence {float(f.confidence):.2f}</font>",
                SMALL,
            ),
            Spacer(1, 3),
        ]
    return out


def _p1(view: WeekView, region: RegionView) -> list:
    if not len(region.p1):
        return [_p("None this week.", SMALL)]
    counts = region.p1.groupby(["issue_type_id"]).size().sort_values(ascending=False)
    sev = region.p1["severity"].value_counts()
    by_sev = ", ".join(f"{k} {int(sev[k])}" for k in ("critical", "high") if k in sev.index)
    return [
        Paragraph(
            f'<font size="14"><b>{len(region.p1)}</b></font>  <font color="#5f5b54">items, all Unverified</font>',
            P1_BIG,
        ),
        Spacer(1, 3),
        _p("By type: " + ", ".join(f"{k} {v}" for k, v in counts.items()), SMALL),
        _p("By severity: " + by_sev, SMALL),
        Spacer(1, 3),
        _p(
            f"Review target: {view.config['safety_review_target']} (our recommendation, not an organiser SLA). "
            "Full list in the dashboard's Safety Review Queue.",
            TINY,
        ),
    ]


def _footer(view: WeekView) -> Table:
    body = [
        _p(view.precision_statement, TINY) if view.precision_statement else Spacer(1, 0),
        _p(
            "Escalation rule: " + escalation_rule(view.config["top_n"], view.config.get("p1_escalate_all_high", False)),
            TINY,
        ),
        _p(
            SYNTHETIC_NOTICE + " Severity mix: C critical, H high, M medium, L low. Trend UP or DOWN: the rate changed "
            "by more than the configured threshold; NEW: no records last week.",
            TINY,
        ),
    ]
    t = Table([[body]], colWidths=[CONTENT_W])
    t.setStyle(TableStyle([*_NO_PAD, ("LINEABOVE", (0, 0), (-1, -1), 0.8, INK), ("TOPPADDING", (0, 0), (-1, -1), 3)]))
    return t


def _story(view: WeekView, region: RegionView, quote_chars: int, history: pd.DataFrame | None) -> list:
    left_w = CONTENT_W * 0.63
    right_w = CONTENT_W - left_w - GAP
    inner = right_w - 12
    hist = history[history["region"] == region.region] if history is not None and len(history) else None
    sev_w, trend_w = inner * 0.44, inner * 0.56 - GAP
    charts = [
        _section(2, "Charts", "this week, region only"),
        _p("RATE BY TOP ISSUE", CELL_HEAD),
        chart_rates(region, inner, 27 * mm),
        Spacer(1, 3),
        _row(
            [
                [_p("SEVERITY", CELL_HEAD), chart_severity(view, region, sev_w, 22 * mm)],
                [_p("WEEKLY TREND", CELL_HEAD), chart_trend(hist, region, trend_w, 22 * mm)],
            ],
            [sev_w, trend_w],
        ),
    ]
    issues = [
        _section(1, "Top issues", "ranked by rate x mean severity weight; ties by P1, stores, id"),
        _issue_table(region, left_w - 12),
    ]
    quotes_w = CONTENT_W * 0.5
    side_w = (CONTENT_W - quotes_w - 2 * GAP) / 2
    bottom = _row(
        [
            [_section(3, "Evidence quotes", "verbatim, PII masked"), *_quotes(region, quote_chars)],
            [_section(4, "Emerging store issues (P2)", f"{len(region.flags)} flagged"), *_flags(region)],
            [_section(5, "Safety review (P1)"), *_p1(view, region)],
        ],
        [quotes_w, side_w, side_w],
        boxed=True,
    )
    return [
        _header(view, region),
        Spacer(1, GAP),
        _kpis(region),
        Spacer(1, GAP),
        _row([issues, charts], [left_w, right_w], boxed=True),
        Spacer(1, GAP),
        bottom,
        Spacer(1, GAP - 1),
        _footer(view),
    ]


def render_region_pdf(view: WeekView, region: str, path: str | Path, history: pd.DataFrame | None = None) -> int:
    """Write one region's brief; returns the page count (shortens quotes until it fits one page).

    ``history`` (optional, from :func:`region_history`) feeds the weekly trend chart.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    pages = 0
    for quote_chars in (170, 140, 115, 95, 75, 55, 40):
        pages = 0

        def count(_c, _d):
            nonlocal pages
            pages += 1

        doc = SimpleDocTemplate(
            str(path),
            pagesize=landscape(A4),
            leftMargin=MARGIN,
            rightMargin=MARGIN,
            topMargin=MARGIN,
            bottomMargin=MARGIN,
            title=f"Feedback Engine brief - {region} - {view.week_start}",
            invariant=1,
            pageCompression=0,
        )
        doc.build(_story(view, view.regions[region], quote_chars, history), onFirstPage=count, onLaterPages=count)
        if pages == 1:
            break
    return pages


def render_all(view: WeekView, out_dir: str | Path, history: pd.DataFrame | None = None) -> dict:
    """Render the one-page brief of every region; returns region -> page count."""
    out_dir = Path(out_dir)
    return {
        r: render_region_pdf(view, r, out_dir / f"brief_{r}_{view.week_start}.pdf", history)
        for r in sorted(view.regions)
    }
