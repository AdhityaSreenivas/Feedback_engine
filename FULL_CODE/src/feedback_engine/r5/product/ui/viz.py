"""Signature charts drawn as inline SVG: an isometric skyline, an area/line chart that draws itself in, and a
donut with a legend. Every value comes from the caller's data; nothing here invents a number.

Design: our own palette (theme.py), depth from shading and soft elevation, entrance animations that use only
transform, opacity and stroke offsets, instant hover read-outs (pure CSS, no script), labelled axes with units.
With ``prefers-reduced-motion`` the final state is drawn at once.
"""

from __future__ import annotations

import colorsys
import itertools
import math

import pandas as pd

from . import theme as T

_ids = itertools.count(1)

INK, INK2, INK3, LINE = "#1c1b19", "#5f5b54", "#8a857c", "#e6e2db"
BLUE, RUST, GREEN = "#2563a8", "#c2410c", "#1b9e77"
SEV = {"critical": "#a3271a", "high": "#c2410c", "medium": "#d9a441", "low": "#9fb7d4"}

CSS = """
<style>
.vz { position: relative; background: #fff; border: 1px solid var(--line); border-radius: 12px; padding: 14px 16px 10px;
      box-shadow: 0 1px 2px rgba(28,27,25,.04), 0 10px 28px -16px rgba(28,27,25,.18); margin-bottom: 14px; }
.vz-k { font-family: var(--mono); font-size: 11px; letter-spacing: .08em; text-transform: uppercase; color: var(--accent); }
.vz-t { font-size: var(--t16); font-weight: 600; color: var(--ink); margin-top: 2px; }
.vz-s { font-size: var(--t12); color: var(--ink2); margin-bottom: 6px; }
.vz svg { width: 100%; height: auto; display: block; overflow: visible; }
.vz text { font-family: var(--sans); }
.vz .ax { font-size: 11px; fill: var(--ink3); }
.vz .axt { font-size: 11px; fill: var(--ink2); font-weight: 600; }
.vz .lbl { font-size: 12px; fill: var(--ink); }
.vz .tip { opacity: 0; pointer-events: none; transition: opacity 120ms var(--ease); }
.vz .tip rect { fill: #1c1b19; }
.vz .tip text { fill: #fff; font-size: 11.5px; }
.vz .tip .tb { font-weight: 600; }
.vz .hit { fill: transparent; }
.vz .guide { stroke: var(--ink3); stroke-dasharray: 2 3; opacity: 0; }
.vz .col:hover .tip, .vz .col:hover .guide { opacity: 1; }
.vz .bar3 { transition: filter 150ms var(--ease); }
.vz .bar3:hover { filter: brightness(1.12) saturate(1.1); }
.vz-ins { position: absolute; top: -14px; right: 18px; background: #fff; border: 1px solid var(--line); border-radius: 10px;
          padding: 8px 12px; box-shadow: 0 12px 28px -14px rgba(28,27,25,.35); font-size: 12px; color: var(--ink2);
          max-width: 46%; z-index: 5; }
.vz-ins b { display: block; font-family: var(--mono); font-size: 18px; color: var(--ink); font-weight: 500; line-height: 1.2; }
.vz-side { display: grid; grid-template-columns: minmax(0, 1fr) 210px; gap: 18px; align-items: center; }
@media (max-width: 1100px) { .vz-side { grid-template-columns: 1fr; } }
.vz-stat { border-top: 1px solid var(--line); padding: 8px 0; }
.vz-stat:first-child { border-top: none; }
.vz-stat .k { font-size: 10.5px; text-transform: uppercase; letter-spacing: .07em; color: var(--ink2); font-weight: 600; }
.vz-stat .v { font-family: var(--mono); font-size: 22px; color: var(--ink); line-height: 1.2; }
.vz-stat .u { font-size: 11.5px; color: var(--ink3); }
.vz-leg { display: flex; flex-direction: column; gap: 7px; font-size: 12px; }
.vz-leg .r { display: grid; grid-template-columns: 10px minmax(0, 1fr) 56px 52px; gap: 8px; align-items: center; }
.vz-leg .r > span:nth-child(2) { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.vz-leg .sw { width: 10px; height: 10px; border-radius: 3px; }
.vz-leg .tr { height: 5px; border-radius: 3px; background: #efede8; overflow: hidden; }
.vz-leg .tr i { display: block; height: 100%; border-radius: 3px; }
.vz-leg .n { font-family: var(--mono); text-align: right; color: var(--ink); }
.vz-keys { display: flex; gap: 14px; font-size: 11.5px; color: var(--ink2); margin: 2px 0 4px; }
.vz-keys i { display: inline-block; width: 14px; height: 3px; border-radius: 2px; vertical-align: middle; margin-right: 5px; }
@media (prefers-reduced-motion: no-preference) {
  .vz { animation: vsUp 420ms var(--ease) both; }
  .vz .draw { stroke-dasharray: 1; stroke-dashoffset: 1; animation: vzDraw 1100ms var(--ease) 150ms forwards; }
  .vz .fade { opacity: 0; animation: vsFade 700ms var(--ease) 600ms forwards; }
  .vz .grow { transform-box: fill-box; transform-origin: 50% 100%; transform: scaleY(0);
              animation: vzGrow 650ms var(--ease) forwards; }
  .vz .seg { animation: vzSeg 900ms var(--ease) both; }
  .vz-leg .tr i { transform-origin: left; animation: vzBar 800ms var(--ease) both; }
  .vz-ins { animation: vzFloat 6s ease-in-out 900ms infinite; }
}
@keyframes vzDraw { to { stroke-dashoffset: 0; } }
@keyframes vzGrow { to { transform: scaleY(1); } }
@keyframes vzSeg { from { stroke-dasharray: 0 1000; } }
@keyframes vzBar { from { transform: scaleX(0); } }
@keyframes vzFloat { 0%, 100% { transform: translateY(0); } 50% { transform: translateY(-4px); } }
</style>
"""


def css() -> str:
    """The chart stylesheet (inject once per page through :func:`panel`)."""
    return CSS


def _nice(vmax: float) -> tuple[float, list[float]]:
    """A rounded axis maximum and evenly spaced ticks on a 1-2-5 step (at most 5 intervals)."""
    if vmax <= 0:
        return 1.0, [0, 0.5, 1.0]
    mag = 10 ** math.floor(math.log10(vmax))
    for m in (0.1, 0.2, 0.5, 1, 2, 5, 10):
        step = m * mag
        if vmax / step <= 5:
            break
    n = math.ceil(vmax / step - 1e-9)
    return step * n, [step * i for i in range(n + 1)]


def _fmt(v: float) -> str:
    if abs(v) >= 1000:
        return f"{v:,.0f}"
    if abs(v) >= 10 or float(v).is_integer():
        return f"{v:.0f}"
    return f"{v:.2f}"


def _tip(x: float, y: float, lines: list[str], width: float, right_limit: float) -> str:
    """A dark read-out box at (x, y); flips left near the right edge."""
    w = max(80, 7.0 * max(len(s) for s in lines) + 14)
    h = 14 * len(lines) + 8
    bx = x + 8 if x + 8 + w < right_limit else x - 8 - w
    by = max(2, y - h - 6)
    out = [f'<g class="tip"><rect x="{bx:.1f}" y="{by:.1f}" width="{w:.0f}" height="{h}" rx="5"/>']
    for i, s in enumerate(lines):
        cls = ' class="tb"' if i == 0 else ""
        out.append(f'<text{cls} x="{bx + 7:.1f}" y="{by + 15 + 14 * i:.1f}">{T.esc(s)}</text>')
    out.append("</g>")
    return "".join(out)


# ------------------------------------------------------------------------------------------- area / lines
def area_chart(
    df: pd.DataFrame,
    x: str,
    series: list[tuple[str, str, str]],
    unit: str,
    width: int = 520,
    height: int = 220,
    x_fmt: str = "%d %b",
) -> str:
    """Lines that draw themselves in, the first series with a soft area; a hover read-out per x value.

    ``series`` is ``[(column, label, colour), ...]``; ``unit`` labels the y axis.
    """
    uid = next(_ids)
    d = df.sort_values(x).reset_index(drop=True)
    if d.empty:
        return '<div class="vs-meta">No data for this selection.</div>'
    left, right, top, bottom = 44, 10, 12, 34
    pw, ph = width - left - right, height - top - bottom
    vmax, ticks = _nice(float(max(d[c].max() for c, _, _ in series)))
    n = len(d)
    step = pw / max(n - 1, 1)

    def px(i: int) -> float:
        return left + step * i

    def py(v: float) -> float:
        return top + ph * (1 - v / vmax)

    out = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{T.esc(unit)} by week">', "<defs>"]
    for k, (_, _, colour) in enumerate(series):
        out.append(
            f'<linearGradient id="g{uid}{k}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="{colour}" '
            f'stop-opacity=".22"/><stop offset="1" stop-color="{colour}" stop-opacity="0"/></linearGradient>'
        )
    out.append("</defs>")
    for t in ticks:
        y = py(t)
        out.append(f'<line x1="{left}" x2="{width - right}" y1="{y:.1f}" y2="{y:.1f}" stroke="{LINE}"/>')
        out.append(f'<text class="ax" x="{left - 6}" y="{y + 3:.1f}" text-anchor="end">{_fmt(t)}</text>')
    out.append(
        f'<text class="axt" transform="translate(11 {top + ph / 2:.0f}) rotate(-90)" text-anchor="middle">'
        f"{T.esc(unit)}</text>"
    )
    every = max(1, round(n / 7))
    for i in range(0, n, every):
        lab = pd.Timestamp(d[x].iloc[i]).strftime(x_fmt)
        out.append(f'<text class="ax" x="{px(i):.1f}" y="{height - bottom + 15}" text-anchor="middle">{lab}</text>')
    out.append(
        f'<text class="axt" x="{left + pw / 2:.0f}" y="{height - 3}" text-anchor="middle">week starting (Monday)</text>'
    )
    for k, (col, _, colour) in enumerate(series):
        pts = [(px(i), py(float(v))) for i, v in enumerate(d[col])]
        line = "M" + " L".join(f"{a:.1f},{b:.1f}" for a, b in pts)
        if k == 0:
            area = line + f" L{pts[-1][0]:.1f},{top + ph:.1f} L{pts[0][0]:.1f},{top + ph:.1f} Z"
            out.append(f'<path class="fade" d="{area}" fill="url(#g{uid}{k})"/>')
        out.append(
            f'<path class="draw" pathLength="1" d="{line}" fill="none" stroke="{colour}" stroke-width="2.2" '
            'stroke-linejoin="round" stroke-linecap="round"/>'
        )
        a, b = pts[-1]
        out.append(
            f'<circle class="fade" cx="{a:.1f}" cy="{b:.1f}" r="3.6" fill="{colour}" stroke="#fff" stroke-width="1.5"/>'
        )
    # hover columns
    for i in range(n):
        x0 = px(i) - step / 2
        lines = [pd.Timestamp(d[x].iloc[i]).strftime("Week of %d %b %Y")]
        lines += [f"{lab}: {_fmt(float(d[c].iloc[i]))}" for c, lab, _ in series]
        dots = "".join(
            f'<circle class="tip" cx="{px(i):.1f}" cy="{py(float(d[c].iloc[i])):.1f}" r="4" fill="{col}" '
            'stroke="#fff" stroke-width="1.5"/>'
            for c, _, col in series
        )
        out.append(
            f'<g class="col"><rect class="hit" x="{max(left, x0):.1f}" y="{top}" width="{step:.1f}" height="{ph}"/>'
            f'<line class="guide" x1="{px(i):.1f}" x2="{px(i):.1f}" y1="{top}" y2="{top + ph}"/>{dots}'
            f"{_tip(px(i), top + 18, lines, width, width - right)}</g>"
        )
    out.append("</svg>")
    keys = "".join(f'<span><i style="background:{c}"></i>{T.esc(lab)}</span>' for _, lab, c in series)
    return f'<div class="vz-keys">{keys}</div>' + "".join(out)


# ------------------------------------------------------------------------------------------- skyline
def _shade(hex_colour: str, f: float) -> str:
    r, g, b = (int(hex_colour[i : i + 2], 16) / 255 for i in (1, 3, 5))
    h, lightness, s = colorsys.rgb_to_hls(r, g, b)
    lightness = max(0, min(1, lightness * f))
    r, g, b = colorsys.hls_to_rgb(h, lightness, s)
    return f"#{int(r * 255):02x}{int(g * 255):02x}{int(b * 255):02x}"


def _ramp(t: float) -> str:
    """Sequential blue: light (low) to dark (high)."""
    lo, hi = (0xC9, 0xDB, 0xEF), (0x1D, 0x4E, 0x89)
    c = tuple(int(a + (b - a) * t) for a, b in zip(lo, hi, strict=False))
    return "#{:02x}{:02x}{:02x}".format(*c)


def skyline(
    matrix: pd.DataFrame, value_label: str, unit: str, col_fmt: str = "%d %b", width: int = 700, suffix: str = "%"
) -> str:
    """An isometric bar field: rows (e.g. regions) by columns (e.g. weeks), bar height and shade = value.

    Hovering a bar shows its row, column and value. ``matrix`` index = rows, columns = column keys.
    """
    uid = next(_ids)
    m = matrix.fillna(0)
    rows, cols = list(m.index), list(m.columns)
    if not rows or not cols:
        return '<div class="vs-meta">No data for this selection.</div>'
    vmax = float(m.to_numpy().max()) or 1.0
    nc, nr = len(cols), len(rows)
    # oblique basis: weeks run right and slightly down, rows step down-left, bars rise straight up
    cu = min(26.0, (width - 110) / (nc + nr * 0.95))
    u = (cu, cu * 0.28)
    v = (-cu * 0.95, cu * 1.15)
    hmax = 84.0
    ox = 20 + nr * cu * 0.95
    oy = hmax + 30
    height = int(oy + nc * u[1] + nr * v[1] + 34)

    def p(c: float, r: float) -> tuple[float, float]:
        return ox + u[0] * c + v[0] * r, oy + u[1] * c + v[1] * r

    out = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{T.esc(value_label)} by row and week">']
    # floor grid
    for r in range(nr + 1):
        a, b = p(0, r), p(nc, r)
        out.append(f'<line x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{b[0]:.1f}" y2="{b[1]:.1f}" stroke="{LINE}"/>')
    for c in range(0, nc + 1):
        a, b = p(c, 0), p(c, nr)
        out.append(
            f'<line x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{b[0]:.1f}" y2="{b[1]:.1f}" stroke="{LINE}" opacity=".6"/>'
        )
    # row labels on the left edge, column labels along the front edge
    every = max(1, round(nc / 7))
    for c in range(0, nc, every):
        a = p(c + 0.5, nr)
        lab = pd.Timestamp(cols[c]).strftime(col_fmt) if not isinstance(cols[c], str) else cols[c]
        out.append(f'<text class="ax" x="{a[0]:.1f}" y="{a[1] + 14:.1f}" text-anchor="middle">{T.esc(lab)}</text>')
    tips, rules = [], []
    f = 0.72  # footprint share of a cell
    order = sorted(((r, c) for r in range(nr) for c in range(nc)), key=lambda rc: (u[1] * rc[1] + v[1] * rc[0], rc[1]))
    for k, (r, c) in enumerate(order):
        val = float(m.iat[r, c])
        h = hmax * val / vmax
        if h <= 0.3:
            continue
        g = (1 - f) / 2
        b0, b1, b2, b3 = p(c + g, r + g), p(c + g + f, r + g), p(c + g + f, r + g + f), p(c + g, r + g + f)
        col = _ramp(val / vmax)
        top = [(x, y - h) for x, y in (b0, b1, b2, b3)]

        def poly(pts: list[tuple[float, float]], fill: str) -> str:
            return f'<polygon points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in pts)}" fill="{fill}"/>'

        right_face = [b1, b2, top[2], top[1]]
        left_face = [b3, b2, top[2], top[3]]
        bid = f"b{uid}_{r}_{c}"
        delay = 120 + 18 * c + 40 * r
        out.append(
            f'<g id="{bid}" class="bar3 grow" style="animation-delay:{delay}ms">'
            f"{poly(right_face, _shade(col, 0.78))}{poly(left_face, _shade(col, 0.9))}{poly(top, _shade(col, 1.12))}</g>"
        )
        week = pd.Timestamp(cols[c]).strftime("Week of %d %b") if not isinstance(cols[c], str) else cols[c]
        tips.append(
            f'<g id="t{bid}" class="tip3" style="opacity:0;pointer-events:none">'
            f"{_tip(top[2][0], top[2][1], [f'{rows[r]} · {week}', f'{value_label}: {val:.1f}{suffix}'], width, width - 4)}"
            "</g>"
        )
        rules.append(f"svg:has(#{bid}:hover) #t{bid}{{opacity:1!important}}#t{bid} .tip{{opacity:1}}")
        del k
    # row labels at the right end of each row, drawn after the bars so they stay readable
    for r, name in enumerate(rows):
        a = p(nc + 0.15, r + 0.5)
        out.append(f'<text class="lbl" x="{a[0] + 4:.1f}" y="{a[1] + 4:.1f}">{T.esc(name)}</text>')
    # axis note
    out.append(f'<text class="axt" x="4" y="14">bar height and shade: {T.esc(unit)} (0 to {vmax:.1f})</text>')
    out += tips
    out.append("</svg>")
    return f"<style>{''.join(rules)}</style>" + "".join(out)


# ------------------------------------------------------------------------------------------- donut
def donut(items: list[tuple[str, float, str]], center_value: str, center_label: str, unit: str = "records") -> str:
    """A ring with a centre figure and a legend with share bars; segments draw in one after another."""
    total = sum(v for _, v, _ in items) or 1.0
    r, sw = 62, 18
    circ = 2 * math.pi * r
    out = ['<svg viewBox="0 0 170 170" role="img" aria-label="share by category" style="max-width:190px">']
    out.append(f'<circle cx="85" cy="85" r="{r}" fill="none" stroke="#efede8" stroke-width="{sw}"/>')
    acc = 0.0
    for i, (lab, v, colour) in enumerate(items):
        if v <= 0:
            continue
        length = circ * v / total
        gap = 1.5 if len(items) > 1 else 0
        out.append(
            f'<circle class="seg" cx="85" cy="85" r="{r}" fill="none" stroke="{colour}" stroke-width="{sw}" '
            f'stroke-dasharray="{max(length - gap, 0.1):.2f} {circ:.2f}" stroke-dashoffset="{-acc:.2f}" '
            f'transform="rotate(-90 85 85)" style="animation-delay:{150 + 120 * i}ms">'
            f"<title>{T.esc(lab)}: {v:,.0f} {unit} ({100 * v / total:.1f}%)</title></circle>"
        )
        acc += length
    out.append(
        f'<text x="85" y="86" text-anchor="middle" style="font-family:var(--mono);font-size:24px;fill:{INK}">'
        f"{T.esc(center_value)}</text>"
        f'<text x="85" y="104" text-anchor="middle" class="ax">{T.esc(center_label)}</text></svg>'
    )
    leg = ['<div class="vz-leg">']
    for i, (lab, v, colour) in enumerate(items):
        share = v / total
        leg.append(
            f'<div class="r"><span class="sw" style="background:{colour}"></span><span>{T.esc(lab)}</span>'
            f'<span class="tr"><i style="width:{100 * share:.1f}%;background:{colour};animation-delay:{200 + 100 * i}ms">'
            f'</i></span><span class="n">{v:,.0f}</span></div>'
        )
    leg.append("</div>")
    return (
        '<div style="display:grid;grid-template-columns:170px minmax(0,1fr);gap:16px;align-items:center">'
        f"<div>{''.join(out)}</div>{''.join(leg)}</div>"
    )


# ------------------------------------------------------------------------------------------- panel
def panel(index: int, kicker: str, title: str, subtitle: str, body: str, insight: tuple[str, str] | None = None) -> str:
    """A chart card with a numbered mono kicker, optional floating insight card (value, caption)."""
    ins = f'<div class="vz-ins"><b>{T.esc(insight[0])}</b>{T.esc(insight[1])}</div>' if insight else ""
    gap = ' style="margin-top:22px"' if insight else ""
    return (
        CSS
        + f'<div class="vz"{gap}>{ins}<div class="vz-k">{index:02d} // {T.esc(kicker)}</div>'
        + f'<div class="vz-t">{T.esc(title)}</div><div class="vz-s">{T.esc(subtitle)}</div>{body}</div>'
    )


def side_stats(stats: list[tuple[str, str, str]]) -> str:
    """A column of big figures (label, value, unit) to sit beside a chart."""
    return "".join(
        f'<div class="vz-stat"><div class="k">{T.esc(k)}</div><div class="v">{T.esc(v)}</div>'
        f'<div class="u">{T.esc(u)}</div></div>'
        for k, v, u in stats
    )
