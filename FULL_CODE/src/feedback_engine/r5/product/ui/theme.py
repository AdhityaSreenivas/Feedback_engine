"""Design system for the RT-05 dashboard: CSS theme, cards, badges, callouts and consistent charts.

Everything is local (no web fonts or CDNs), so the dashboard works offline. Chart colours use one validated
categorical order (blue first) and a single-hue sequential blue; status colours are reserved for P1/P2/P3 and
measurement basis and always come with a text label.
"""

from __future__ import annotations

import html
import re

import altair as alt
import pandas as pd

SERIES = ["#2563a8", "#c2410c", "#1b9e77", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
INK, INK_2, GRID = "#1c1b19", "#5f5b54", "#ebe8e2"
ACCENT = "#c2410c"
TONES = {
    "p1": ("#fbeae7", "#a3271a"),
    "p2": ("#fdf1e3", "#94520a"),
    "p3": ("#e9f0f8", "#1e4f86"),
    "measured": ("#e8f3ec", "#1d6b3a"),
    "estimated": ("#fdf1e3", "#94520a"),
    "unknown": ("#efede8", "#55524b"),
    "ok": ("#e8f3ec", "#1d6b3a"),
    "warn": ("#fdf1e3", "#94520a"),
    "fail": ("#fbeae7", "#a3271a"),
    "info": ("#e9f0f8", "#1e4f86"),
    "neutral": ("#efede8", "#3d3a35"),
    "ai": ("#efeaf8", "#553a9e"),
    "human": ("#e8f3ec", "#1d6b3a"),
}
ICON = {"ok": "✓", "fail": "✕", "warn": "!", "measured": "●", "estimated": "◐", "unknown": "○", "ai": "◇", "human": "✓"}

SANS = '"IBM Plex Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", "Helvetica Neue", Arial, sans-serif'
MONO = '"IBM Plex Mono", ui-monospace, "SF Mono", Menlo, Consolas, monospace'

CSS = """
<style>
/* IBM Plex, bundled in FULL_CODE/static/fonts (SIL Open Font License 1.1); system fonts if missing */
@font-face { font-family: "IBM Plex Sans"; font-style: normal; font-weight: 400; font-display: swap;
  src: url("/app/static/fonts/IBMPlexSans-Regular.woff2") format("woff2"); }
@font-face { font-family: "IBM Plex Sans"; font-style: normal; font-weight: 500; font-display: swap;
  src: url("/app/static/fonts/IBMPlexSans-Medium.woff2") format("woff2"); }
@font-face { font-family: "IBM Plex Sans"; font-style: normal; font-weight: 600; font-display: swap;
  src: url("/app/static/fonts/IBMPlexSans-SemiBold.woff2") format("woff2"); }
@font-face { font-family: "IBM Plex Mono"; font-style: normal; font-weight: 400; font-display: swap;
  src: url("/app/static/fonts/IBMPlexMono-Regular.woff2") format("woff2"); }
@font-face { font-family: "IBM Plex Mono"; font-style: normal; font-weight: 500; font-display: swap;
  src: url("/app/static/fonts/IBMPlexMono-Medium.woff2") format("woff2"); }
:root {
  --ink:#1c1b19; --ink2:#5f5b54; --ink3:#8a857c; --line:#e6e2db; --line2:#d6d1c8; --card:#ffffff;
  --bg:#f7f6f3; --side:#f0eee9; --accent:#c2410c; --accent-weak:#fbeee6;
  --sans: SANS_STACK; --mono: MONO_STACK;
  --t12:0.75rem; --t14:0.875rem; --t16:1rem; --t20:1.25rem; --t28:1.75rem; --t44:2.75rem;
  --ease: cubic-bezier(0.2, 0.7, 0.2, 1);
}
html, body, [class*="css"], .stMarkdown, .stText, button, input, textarea, select { font-family: var(--sans); }
.stApp { background: var(--bg); color: var(--ink); }
.block-container { padding-top: 1.4rem; padding-bottom: 3rem; max-width: 1360px; }
h1, h2, h3 { color: var(--ink); letter-spacing: -0.015em; font-weight: 600; }
code, kbd, pre, .vs-mono { font-family: var(--mono) !important; }

/* sidebar: flat, quiet */
section[data-testid="stSidebar"] { background: var(--side); border-right: 1px solid var(--line); }
section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"] { border-radius: 6px; transition: background 150ms var(--ease); }
section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"]:hover { background: #e6e3dc; }
section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"][aria-current="page"] { background: #ffffff; box-shadow: inset 2px 0 0 var(--accent); }
section[data-testid="stSidebar"] header span, [data-testid="stNavSectionHeader"] { font-size: var(--t12) !important; letter-spacing: 0.08em; text-transform: uppercase; color: var(--ink3) !important; }
.vs-brand { display:flex; gap:10px; align-items:center; font-weight: 600; font-size: var(--t16); color: var(--ink); }
.vs-brand-sub { font-size: var(--t12); color: var(--ink3); font-family: var(--mono); }

/* type */
.vs-eyebrow { font-size: var(--t12); text-transform: uppercase; letter-spacing: 0.1em; color: var(--accent); font-weight: 600; }
.vs-title { font-size: var(--t28); font-weight: 600; color: var(--ink); margin: 2px 0 4px; letter-spacing: -0.02em; line-height: 1.15; }
.vs-sub { color: var(--ink2); font-size: var(--t16); max-width: 72ch; line-height: 1.5; }
.vs-page-head { margin-bottom: 14px; padding-bottom: 12px; border-bottom: 1px solid var(--line); animation: vsUp 360ms var(--ease) both; }
.vs-section { margin: 1.5rem 0 0.5rem; }
.vs-section-title { font-size: var(--t20); font-weight: 600; color: var(--ink); letter-spacing: -0.01em; }
.vs-section-sub { font-size: var(--t14); color: var(--ink2); max-width: 90ch; }
.vs-meta { font-size: var(--t12); color: var(--ink2); }
.vs-num { font-family: var(--mono); font-variant-numeric: tabular-nums; }

/* cards */
.vs-card { background: var(--card); border: 1px solid var(--line); border-radius: 8px; padding: 14px 16px; height: 100%;
           transition: border-color 160ms var(--ease), transform 160ms var(--ease); animation: vsUp 420ms var(--ease) both; }
.vs-card:hover { border-color: var(--line2); transform: translateY(-1px); }
.vs-kpi-label { font-size: var(--t12); color: var(--ink2); text-transform: uppercase; letter-spacing: 0.07em; font-weight: 600;
                display:flex; flex-wrap:wrap; justify-content:space-between; gap:4px 6px; align-items:center; }
.vs-kpi-value { font-family: var(--mono); font-size: var(--t28); font-weight: 500; color: var(--ink); line-height: 1.15; margin-top: 6px;
                font-variant-numeric: tabular-nums; letter-spacing: -0.02em; }
.vs-kpi-word { font-family: var(--sans); font-size: var(--t20); font-weight: 600; letter-spacing: -0.01em; padding-top: 4px; overflow-wrap: normal; }
.vs-kpi-sub { font-size: var(--t12); color: var(--ink2); margin-top: 4px; line-height: 1.4; }
div[data-testid="stColumn"]:nth-child(2) .vs-card { animation-delay: 40ms; }
div[data-testid="stColumn"]:nth-child(3) .vs-card { animation-delay: 80ms; }
div[data-testid="stColumn"]:nth-child(4) .vs-card { animation-delay: 120ms; }
div[data-testid="stColumn"]:nth-child(5) .vs-card { animation-delay: 160ms; }
div[data-testid="stColumn"]:nth-child(6) .vs-card { animation-delay: 200ms; }

/* badges and callouts: colour always paired with text and a glyph */
.vs-badge { display: inline-flex; gap: 4px; align-items: center; padding: 1px 8px; border-radius: 4px; font-size: var(--t12);
            font-weight: 600; letter-spacing: 0.02em; white-space: nowrap; vertical-align: middle; border: 1px solid transparent;
            text-transform: none; font-family: var(--sans); }
.vs-callout { border-radius: 6px; padding: 10px 14px; margin: 8px 0 14px; font-size: var(--t14); border: 1px solid; border-left-width: 3px;
              line-height: 1.5; animation: vsFade 300ms var(--ease) both; }

/* landing */
.vs-hero { background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 36px 40px 30px; margin-bottom: 16px; }
.vs-hero h1 { font-size: var(--t44); line-height: 1.05; letter-spacing: -0.03em; font-weight: 600; margin: 8px 0 12px; max-width: 18ch;
              animation: vsUp 520ms var(--ease) 60ms both; }
.vs-hero p { color: var(--ink2); font-size: var(--t16); max-width: 66ch; margin: 0; line-height: 1.55; animation: vsUp 520ms var(--ease) 160ms both; }
.vs-hero .vs-eyebrow { animation: vsFade 400ms var(--ease) both; }
.vs-step { display: flex; gap: 12px; align-items: flex-start; }
.vs-step-n { min-width: 28px; height: 28px; border-radius: 6px; border: 1px solid var(--line2); color: var(--ink); font-family: var(--mono);
             font-size: var(--t14); display: flex; align-items: center; justify-content: center; background: var(--bg); }
.vs-rule { font-family: var(--mono); font-size: var(--t12); background: var(--bg); border: 1px solid var(--line); border-radius: 6px;
           padding: 8px 10px; color: var(--ink); line-height: 1.5; }

/* demo bar */
.vs-demo-bar { display:flex; align-items:center; gap:12px; background: var(--card); border: 1px solid var(--line);
               border-left: 3px solid var(--accent); border-radius: 8px; padding: 0 14px; height: 40px; font-size: var(--t14);
               animation: vsFade 260ms var(--ease) both; }
.vs-demo-bar .vs-num { color: var(--accent); font-weight: 600; }
.vs-demo-title { font-weight: 600; color: var(--ink); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.vs-demo-dots { margin-left: auto; display: flex; gap: 4px; }
.vs-demo-dots i { width: 14px; height: 4px; border-radius: 2px; background: var(--line2); display: block; }
.vs-demo-dots i.on { background: var(--accent); }

/* evidence quotes: long measure */
.vs-quote { border-left: 2px solid var(--line2); padding: 4px 0 4px 14px; color: #34322e; margin: 8px 0; font-size: var(--t14);
            max-width: 80ch; line-height: 1.6; }

/* widgets */
div[data-testid="stExpander"] details { border: 1px solid var(--line); border-radius: 8px; background: #fff; }
div[data-testid="stExpander"] summary { transition: background 150ms var(--ease); }
div[data-testid="stExpander"] summary:hover { background: var(--bg); }
div[data-testid="stVerticalBlockBorderWrapper"] { border-color: var(--line) !important; border-radius: 8px !important; background: #fff; }
.stTabs [data-baseweb="tab-list"] { gap: 2px; border-bottom: 1px solid var(--line); }
.stTabs [data-baseweb="tab"] { padding: 6px 12px; font-size: var(--t14); }
.stTabs [data-baseweb="tab-highlight"] { background: var(--accent) !important; transition: transform 200ms var(--ease), width 200ms var(--ease); }
.stButton > button, .stDownloadButton > button { border-radius: 6px; transition: transform 120ms var(--ease), background 150ms var(--ease), border-color 150ms var(--ease); }
.stButton > button:active, .stDownloadButton > button:active { transform: scale(0.98); }
.stButton > button[kind="primary"], .stDownloadButton > button[kind="primary"] { background: var(--ink); border-color: var(--ink); color: #fff; }
.stButton > button[kind="primary"]:hover, .stDownloadButton > button[kind="primary"]:hover { background: #33312d; border-color: #33312d; }
[data-testid="stPills"] button { transition: background 120ms var(--ease), border-color 120ms var(--ease); font-family: var(--mono); font-size: var(--t12); }
*:focus-visible { outline: 2px solid var(--accent) !important; outline-offset: 2px; }
[data-testid="stDataFrame"] { border: 1px solid var(--line); border-radius: 8px; }

/* alignment: every card in a row of columns gets the row's full height */
div[data-testid="stHorizontalBlock"] { align-items: stretch; }
div[data-testid="stColumn"] > div[data-testid="stVerticalBlock"] { height: 100%; }
div[data-testid="stElementContainer"]:has(.vs-card),
div[data-testid="stElementContainer"]:has(.vs-card) div:has(.vs-card) {
  display: flex; flex-direction: column; flex: 1 1 auto; }
.vs-card { box-sizing: border-box; display: flex; flex-direction: column; flex: 1 1 auto; }
.vs-kpi-sub { margin-top: auto; padding-top: 4px; }
div[data-testid="stColumn"] div[data-testid="stVerticalBlockBorderWrapper"] { height: 100%; }
.vs-section-sub { min-height: 1.3em; }

/* depth: cards float a little above the page and lift on hover */
.vs-card { box-shadow: 0 1px 2px rgba(28,27,25,.04), 0 8px 22px -16px rgba(28,27,25,.22); }
.vs-card:hover { transform: translateY(-3px); box-shadow: 0 2px 4px rgba(28,27,25,.05), 0 16px 30px -18px rgba(28,27,25,.32); }
[data-testid="stVegaLiteChart"], [data-testid="stArrowVegaLiteChart"] { background: #fff; border: 1px solid var(--line);
  border-radius: 12px; padding: 10px 12px 4px; box-shadow: 0 1px 2px rgba(28,27,25,.04), 0 10px 28px -18px rgba(28,27,25,.2); }
.vs-float-row { display: grid !important; flex-direction: row !important; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px;
  margin: -30px 22px 18px; position: relative; z-index: 3; }
.vs-float-row .vs-card { box-shadow: 0 2px 6px rgba(28,27,25,.06), 0 18px 34px -18px rgba(28,27,25,.38); }
/* narrow screens: numbers shrink instead of breaking mid-figure */
.vs-kpi-value:not(.vs-kpi-word) { white-space: nowrap; font-size: clamp(18px, 1.95vw, var(--t28)); }
@media (max-width: 1200px) { .vs-card { padding: 12px 11px; } .vs-kpi-label { font-size: 11px; letter-spacing: .05em; } }
/* proof carousel: a slow continuous track that pauses on hover or keyboard focus */
.vs-marquee { position: relative; overflow: hidden; margin: 22px 0 10px; padding: 14px 0 18px;
  -webkit-mask-image: linear-gradient(90deg, transparent, #000 6%, #000 94%, transparent);
          mask-image: linear-gradient(90deg, transparent, #000 6%, #000 94%, transparent); }
.vs-track { display: flex !important; flex-direction: row !important; gap: 14px; width: max-content; }
.vs-track .vs-card { width: 262px; flex: 0 0 262px !important; outline-offset: 2px;
  box-shadow: 0 2px 6px rgba(28,27,25,.06), 0 18px 34px -18px rgba(28,27,25,.38); }
.vs-track .vs-card:nth-child(odd) { transform: translateY(6px); }
.vs-track .vs-card:hover, .vs-track .vs-card:focus { transform: translateY(-4px); }
.vs-marquee-head { margin-top: 26px; }
.vs-marquee-head .vs-meta { max-width: 90ch; margin-top: 2px; font-size: var(--t14); }
@media (prefers-reduced-motion: no-preference) {
  .vs-track { animation: vsMarquee 46s linear infinite; }
  .vs-marquee:hover .vs-track, .vs-marquee:focus-within .vs-track { animation-play-state: paused; }
}
@media (prefers-reduced-motion: reduce) {
  .vs-marquee { -webkit-mask-image: none; mask-image: none; }
  .vs-track { flex-wrap: wrap !important; width: auto; }
  .vs-track [aria-hidden="true"] { display: none !important; }
  .vs-track .vs-card:nth-child(odd) { transform: none; }
}
@keyframes vsMarquee { from { transform: translateX(0); } to { transform: translateX(-50%); } }
abbr.vs-code { text-decoration: underline dotted var(--ink3); text-underline-offset: 3px; cursor: help; font-family: var(--mono); }
.vs-band { background: linear-gradient(135deg, #1c1b19 0%, #2b2925 60%, #3a2a20 100%); color: #f7f6f3; border-radius: 14px;
  padding: 22px 26px 46px; position: relative; overflow: hidden; }
.vs-band .vs-eyebrow { color: #f3a77e; }
.vs-band .vs-title { color: #fff; }
.vs-band .vs-sub { color: #d8d3ca; }
.vs-band::after { content: ""; position: absolute; right: -60px; top: -80px; width: 260px; height: 260px; border-radius: 50%;
  border: 1px solid rgba(243,167,126,.25); box-shadow: 0 0 0 40px rgba(243,167,126,.05), 0 0 0 80px rgba(243,167,126,.03); }
@media (prefers-reduced-motion: no-preference) {
  .vs-float-row .vs-card { animation: vsUp 520ms var(--ease) both; }
  .vs-float-row .vs-card:nth-child(2) { animation-delay: 70ms; } .vs-float-row .vs-card:nth-child(3) { animation-delay: 140ms; }
  .vs-float-row .vs-card:nth-child(4) { animation-delay: 210ms; } .vs-float-row .vs-card:nth-child(5) { animation-delay: 280ms; }
  .vs-float-row .vs-card:nth-child(6) { animation-delay: 350ms; }
  .vs-band::after { animation: vsOrbit 14s linear infinite; }
}
@keyframes vsOrbit { from { transform: rotate(0deg) translateX(6px) rotate(0deg); } to { transform: rotate(360deg) translateX(6px) rotate(-360deg); } }

@keyframes vsUp { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: none; } }
@keyframes vsFade { from { opacity: 0; } to { opacity: 1; } }
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation: none !important; transition: none !important; }
}
</style>
""".replace("SANS_STACK", SANS).replace("MONO_STACK", MONO)

LOGO_SVG = (
    '<svg width="26" height="26" viewBox="0 0 26 26" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
    '<rect x="1" y="1" width="24" height="24" rx="6" fill="#1c1b19"/>'
    '<path d="M7 9h12M7 13h8M7 17h5" stroke="#f7f6f3" stroke-width="2" stroke-linecap="round"/>'
    '<circle cx="18.5" cy="16.5" r="2.5" fill="#c2410c"/></svg>'
)


def inject_css() -> None:
    """Add the theme CSS to the page."""
    import streamlit as st

    from .polish import CSS as POLISH

    st.markdown(CSS + POLISH, unsafe_allow_html=True)


def esc(x: object) -> str:
    """HTML-escape any value for safe inclusion in markup."""
    return html.escape(str(x))


def badge_html(text: str, tone: str = "neutral", title: str = "") -> str:
    """A tinted label with text and, for status tones, a glyph: colour is never the only signal."""
    bg, fg = TONES.get(tone, TONES["neutral"])
    t = f' title="{esc(title)}"' if title else ""
    icon = f"<span aria-hidden='true'>{ICON[tone]}</span>" if tone in ICON else ""
    return f'<span class="vs-badge" style="background:{bg};color:{fg};border-color:{fg}22"{t}>{icon}{esc(text)}</span>'


def basis_badge(basis: str) -> str:
    """Badge for a measurement basis: Measured / Estimated / Unknown."""
    return badge_html(basis, basis.lower() if basis.lower() in TONES else "neutral")


def page_header(eyebrow: str, title: str, subtitle: str = "") -> None:
    """Page title block."""
    import streamlit as st

    st.markdown(
        f'<div class="vs-page-head vs-band"><div class="vs-eyebrow">{esc(eyebrow)}</div><div class="vs-title">{esc(title)}</div>'
        f'<div class="vs-sub">{esc(subtitle)}</div></div>',
        unsafe_allow_html=True,
    )


def float_cards(items: list[tuple]) -> str:
    """Metric cards markup (items as in :func:`kpi_row`) for a ``vs-float-row``."""
    return "".join(kpi_html(it[0], it[1], it[2] if len(it) > 2 else "", it[3] if len(it) > 3 else "") for it in items)


def marquee_html(items: list[tuple]) -> str:
    """Metric cards on a slowly moving track (a second, hidden copy makes the loop seamless)."""
    cards = [kpi_html(it[0], it[1], it[2] if len(it) > 2 else "", it[3] if len(it) > 3 else "") for it in items]
    live = "".join(c.replace('<div class="vs-card">', '<div class="vs-card" tabindex="0">', 1) for c in cards)
    copy = "".join(c.replace('<div class="vs-card">', '<div class="vs-card" aria-hidden="true">', 1) for c in cards)
    return f'<div class="vs-marquee" role="region" aria-label="Proof figures"><div class="vs-track">{live}{copy}</div></div>'


def code_html(code: str, name: str) -> str:
    """An issue code with its name on hover, e.g. the code with the tooltip 'Foreign object / contamination'."""
    return f'<abbr class="vs-code" title="{esc(name)}">{esc(code)}</abbr>'


def band_header(eyebrow: str, title: str, subtitle: str, items: list[tuple]) -> None:
    """A dark header band with metric cards floating over its lower edge; items as in :func:`kpi_row`."""
    import streamlit as st

    cards = float_cards(items)
    st.markdown(
        f'<div class="vs-band"><div class="vs-eyebrow">{esc(eyebrow)}</div><div class="vs-title">{esc(title)}</div>'
        f'<div class="vs-sub">{esc(subtitle)}</div></div><div class="vs-float-row" tabindex="0" role="region" aria-label="Key figures">{cards}</div>',
        unsafe_allow_html=True,
    )


def section(title: str, subtitle: str = "") -> None:
    """Section heading with an optional one-line explanation."""
    import streamlit as st

    sub = f'<div class="vs-section-sub">{esc(subtitle)}</div>' if subtitle else ""
    st.markdown(
        f'<div class="vs-section"><div class="vs-section-title">{esc(title)}</div>{sub}</div>', unsafe_allow_html=True
    )


def kpi_html(label: str, value: object, sub: str = "", badge: str = "") -> str:
    """Metric card markup."""
    s = f'<div class="vs-kpi-sub">{esc(sub)}</div>' if sub else ""
    text = str(value)
    # words (Measured, Unknown) are set in the sans face at a smaller step; numbers stay mono and tabular
    cls = "vs-kpi-value vs-kpi-word" if re.search(r"[A-Za-z]{3,}", text) else "vs-kpi-value"
    return (
        f'<div class="vs-card"><div class="vs-kpi-label">{esc(label)} {badge}</div>'
        f'<div class="{cls}">{esc(value)}</div>{s}</div>'
    )


def kpi_row(items: list[tuple]) -> None:
    """A row of metric cards; each item is ``(label, value, sub[, badge_html])``."""
    import streamlit as st

    cols = st.columns(len(items))
    for col, it in zip(cols, items, strict=False):
        label, value, sub = it[0], it[1], it[2] if len(it) > 2 else ""
        b = it[3] if len(it) > 3 else ""
        col.markdown(kpi_html(label, value, sub, b), unsafe_allow_html=True)


def callout(text: str, tone: str = "info", title: str = "") -> None:
    """A tinted note box. ``text`` is escaped; use **title** for a bold lead-in."""
    import streamlit as st

    bg, fg = TONES.get(tone, TONES["info"])
    t = f"<b>{esc(title)}</b> " if title else ""
    st.markdown(
        f'<div class="vs-callout" style="background:{bg};border-color:{fg}33;border-left-color:{fg};color:{INK}">'
        f"{t}{esc(text)}</div>",
        unsafe_allow_html=True,
    )


def empty_state(text: str) -> None:
    """Message shown when a table or chart has nothing to show."""
    callout(text, "neutral")


def fmt_int(x: object) -> str:
    """Thousands-separated integer."""
    try:
        return f"{int(x):,}"
    except (TypeError, ValueError):
        return "n/a"


def fmt_pct(x: float | None, digits: int = 1) -> str:
    """Percentage text from a 0-1 share."""
    return "n/a" if x is None else f"{100 * float(x):.{digits}f}%"


# ---------------------------------------------------------------------------------------------------- charts
def _base(chart: alt.Chart, height: int) -> alt.Chart:
    return (
        chart.properties(height=height)
        .configure(font=SANS.replace('"', ""))
        .configure_view(strokeWidth=0)
        .configure_axis(
            labelColor=INK_2,
            titleColor=INK_2,
            gridColor=GRID,
            domainColor=GRID,
            tickColor=GRID,
            labelFontSize=11,
            titleFontSize=11,
            titleFontWeight="normal",
        )
        .configure_legend(labelColor=INK, titleColor=INK_2, orient="top", labelFontSize=11, titleFontSize=11)
    )


def _grad(color: str, horizontal: bool) -> alt.Gradient:
    """A one-hue gradient (lighter at the base, full colour at the data end) that gives bars depth."""
    stops = [alt.GradientStop(color=color + "8c", offset=0), alt.GradientStop(color=color, offset=1)]
    if horizontal:
        return alt.Gradient(gradient="linear", stops=stops, x1=0, x2=1, y1=0, y2=0)
    return alt.Gradient(gradient="linear", stops=stops, x1=0, x2=0, y1=1, y2=0)


def bar(
    df: pd.DataFrame,
    cat: str,
    val: str,
    *,
    horizontal: bool = True,
    height: int = 260,
    color: str = SERIES[0],
    sort: str | list = "-x",
    tooltip: list | None = None,
    title_cat: str = "",
    title_val: str = "",
) -> alt.Chart:
    """Single-series bar chart (one colour, rounded data ends, hover tooltip)."""
    tip = tooltip or [alt.Tooltip(cat, title=title_cat or cat), alt.Tooltip(val, title=title_val or val, format=",")]
    if horizontal:
        enc = {
            "y": alt.Y(f"{cat}:N", sort=sort, title=title_cat or None),
            "x": alt.X(f"{val}:Q", title=title_val or val),
        }
        mark = alt.Chart(df).mark_bar(color=_grad(color, True), cornerRadiusEnd=5, height={"band": 0.68})
    else:
        enc = {
            "x": alt.X(f"{cat}:N", sort=sort if sort != "-x" else "-y", title=title_cat or None),
            "y": alt.Y(f"{val}:Q", title=title_val or val),
        }
        mark = alt.Chart(df).mark_bar(color=_grad(color, False), cornerRadiusEnd=5, width={"band": 0.68})
    return _base(mark.encode(**enc, tooltip=tip), height)


def lines(
    df: pd.DataFrame,
    x: str,
    series: list[str],
    *,
    height: int = 260,
    title_y: str = "Records",
    labels: dict | None = None,
) -> alt.Chart:
    """Multi-series line chart over time with a shared hover rule and tooltip."""
    labels = labels or {}
    long = df.melt(id_vars=[x], value_vars=series, var_name="series", value_name="value")
    long["series"] = long["series"].map(lambda s: labels.get(s, s))
    names = [labels.get(s, s) for s in series]
    color = alt.Color("series:N", scale=alt.Scale(domain=names, range=SERIES[: len(names)]), title=None)
    base = alt.Chart(long).encode(x=alt.X(f"{x}:T", title="Week starting", axis=alt.Axis(format="%d %b")))
    first = long[long["series"].eq(names[0])]
    area = (
        alt.Chart(first)
        .mark_area(
            interpolate="monotone",
            color=alt.Gradient(
                gradient="linear",
                stops=[
                    alt.GradientStop(color=SERIES[0] + "38", offset=0),
                    alt.GradientStop(color=SERIES[0] + "00", offset=1),
                ],
                x1=0,
                x2=0,
                y1=0,
                y2=1,
            ),
        )
        .encode(x=f"{x}:T", y="value:Q")
    )
    ln = base.mark_line(strokeWidth=2.2, interpolate="monotone").encode(y=alt.Y("value:Q", title=title_y), color=color)
    hover = alt.selection_point(fields=[x], nearest=True, on="pointerover", empty=False, clear="pointerout")
    tips = [alt.Tooltip(f"{x}:T", title="Week of", format="%d %b %Y")] + [
        alt.Tooltip(f"{s}:Q", title=labels.get(s, s), format=",") for s in series
    ]
    rule = (
        alt.Chart(df)
        .mark_rule(color=INK_2, strokeDash=[2, 3])
        .encode(x=f"{x}:T", opacity=alt.condition(hover, alt.value(0.7), alt.value(0)), tooltip=tips)
        .add_params(hover)
    )
    pts = base.mark_circle(size=70, stroke="#ffffff", strokeWidth=1.5).encode(
        y="value:Q", color=color, opacity=alt.condition(hover, alt.value(1), alt.value(0))
    )
    return _base(alt.layer(area, ln, rule, pts), height)


def heatmap(
    df: pd.DataFrame,
    x: str,
    y: str,
    val: str,
    *,
    height: int = 260,
    x_order: list | None = None,
    y_order: list | None = None,
    title_x: str = "",
    title_y: str = "",
) -> alt.Chart:
    """Count heatmap on a single-hue sequential blue with value labels (confusion matrices)."""
    base = alt.Chart(df).encode(
        x=alt.X(f"{x}:N", sort=x_order, title=title_x or x),
        y=alt.Y(f"{y}:N", sort=y_order, title=title_y or y),
    )
    rect = base.mark_rect(cornerRadius=3, stroke="#ffffff", strokeWidth=2).encode(
        color=alt.Color(f"{val}:Q", scale=alt.Scale(range=["#eef3f9", "#2563a8"]), legend=None),
        tooltip=[
            alt.Tooltip(f"{y}:N", title=title_y or y),
            alt.Tooltip(f"{x}:N", title=title_x or x),
            alt.Tooltip(f"{val}:Q", title="Count"),
        ],
    )
    hi = float(df[val].max() or 0) * 0.55
    text = base.mark_text(fontSize=12).encode(
        text=f"{val}:Q",
        color=alt.condition(f"datum.{val} > {hi}", alt.value("#ffffff"), alt.value(INK)),
    )
    return _base(alt.layer(rect, text), height)


def show(chart: alt.Chart) -> None:
    """Render an Altair chart at full width."""
    import streamlit as st

    st.altair_chart(chart, width="stretch")
