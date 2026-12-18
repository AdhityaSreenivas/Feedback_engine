"""Flat building blocks for the persona screens: Phosphor icons, block headers, states and evidence lines.

House rules: the existing tokens (ink, bg, line, one rust accent), IBM Plex, 1 px borders, no gradients, no
shadows, no emojis, no em dashes; icons always beside a text label; small text in ``--ink2`` for contrast.
"""

from __future__ import annotations

import html
from functools import cache
from pathlib import Path

ICONS = Path(__file__).resolve().parents[5] / "static" / "icons" / "phosphor"

CSS = """
<style>
.pe-head { display:flex; align-items:flex-start; justify-content:space-between; gap:16px; padding:4px 0 12px;
  border-bottom:1px solid var(--line); margin-bottom:12px; }
.pe-eyebrow { font-size:var(--t12); letter-spacing:.08em; text-transform:uppercase; color:var(--accent);
  font-weight:600; display:flex; gap:6px; align-items:center; }
.pe-title { font-weight:600; color:var(--ink); letter-spacing:-.02em; line-height:1.2; margin:2px 0; }
.pe-purpose { color:var(--ink2); font-size:var(--t14); max-width:80ch; }
.pe-scope { font-family:var(--mono); font-size:var(--t12); color:var(--ink2); border:1px solid var(--line2);
  border-radius:4px; padding:3px 8px; white-space:nowrap; background:var(--card); }
.pe-block { border:1px solid var(--line); border-radius:6px; background:var(--card); padding:12px 14px; margin:10px 0; }
.stMarkdown h2.pe-block-title, h2.pe-block-title { font-size:var(--t16) !important; font-weight:600 !important; color:var(--ink);
  display:flex; gap:8px; align-items:center; padding:0 !important; margin:18px 0 2px !important; line-height:1.4 !important; letter-spacing:0; }
.stMarkdown h1.pe-title, h1.pe-title { font-size:var(--t28) !important; padding:0 !important; margin:2px 0 !important; line-height:1.2 !important; }
.pe-block-sub { font-size:var(--t14); color:var(--ink2); margin-top:2px; }
.pe-ico { width:16px; height:16px; display:inline-block; vertical-align:-3px; flex:0 0 16px; }
.pe-ico svg { width:16px; height:16px; }
.pe-tag { display:inline-flex; gap:4px; align-items:center; font-size:var(--t12); border:1px solid var(--line2);
  border-radius:4px; padding:1px 6px; color:var(--ink); background:var(--card); font-weight:500; }
.pe-tag.warn { border-color:#b45309; color:#7c2d12; background:#fff7ed; }
.pe-tag.p1 { border-color:#b91c1c; color:#7f1d1d; background:#fef2f2; }
.pe-tag.ok { border-color:#15803d; color:#14532d; background:#f0fdf4; }
.pe-evidence { font-size:var(--t12); color:var(--ink2); font-family:var(--mono); margin:4px 0; }
.pe-state { border:1px dashed var(--line2); border-radius:6px; padding:12px 14px; color:var(--ink2); font-size:var(--t14);
  display:flex; gap:8px; align-items:flex-start; background:var(--card); }
.pe-state.error { border-style:solid; border-color:#b91c1c; color:#7f1d1d; }
.pe-state.denied { border-style:solid; border-color:var(--ink); color:var(--ink); }
.pe-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(180px,1fr)); gap:8px; }
.pe-tile { border:1px solid var(--line); border-radius:6px; padding:10px 12px; background:var(--card); }
.pe-tile-label { font-size:var(--t12); color:var(--ink2); text-transform:uppercase; letter-spacing:.06em; }
.pe-tile-value { font-family:var(--mono); font-size:var(--t20); color:var(--ink); font-variant-numeric:tabular-nums; }
.pe-tile-sub { font-size:var(--t12); color:var(--ink2); display:flex; gap:4px; align-items:center; }
.pe-quote { border-left:2px solid var(--line2); padding:2px 0 2px 10px; margin:6px 0; font-size:var(--t14);
  color:var(--ink); max-width:80ch; }
.pe-steps { display:flex; gap:8px; align-items:center; font-size:var(--t14); color:var(--ink2); }
.pe-step { border:1px solid var(--line2); border-radius:4px; padding:2px 8px; }
.pe-step.on { border-color:var(--accent); color:var(--ink); font-weight:600; }
.pe-user { border:1px solid var(--line); border-radius:6px; padding:8px 10px; background:var(--card); font-size:var(--t14); }
.pe-user b { font-weight:600; }
.pe-user .pe-mono { font-family:var(--mono); font-size:var(--t12); color:var(--ink2); }
.pe-rolecard { border:1px solid var(--line); border-radius:6px; padding:10px 12px; background:var(--card); min-height:92px; }
.pe-rolecard.on { border-color:var(--accent); border-left-width:3px; }
.pe-rolecard-name { font-weight:600; display:flex; gap:6px; align-items:center; color:var(--ink); }
.pe-rolecard-sum { font-size:var(--t12); color:var(--ink2); margin-top:4px; }
.pe-sidecap { font-size:var(--t12); color:var(--ink2); line-height:1.5; }
.pe-foot { font-size:var(--t12); color:var(--ink2); border-top:1px solid var(--line); padding-top:8px; margin-top:16px; }
.pe-hero { padding:8px 0 14px; }
h2.pe-block-title .pe-ico, .pe-rolecard-name .pe-ico, .pe-judge-title .pe-ico { margin-right:8px; }
@media (min-width: 641px) { .st-key-pe_signin_card { margin-top:14px; } }
.pe-hub-more { font-size:var(--t12); color:var(--ink2); margin:-2px 0 2px; }
.stMarkdown h1.pe-hero-title { font-size:2.1rem !important; letter-spacing:-.025em; margin:6px 0 8px !important; }
.pe-judge-title { font-weight:600; font-size:var(--t16); color:var(--ink); display:flex; gap:8px; align-items:center; margin-bottom:2px; }
.pe-acct { font-size:var(--t14); color:var(--ink); line-height:1.45; }
.pe-acct .pe-mono, .pe-user .pe-mono { font-family:var(--mono); font-size:var(--t12); color:var(--ink2); }
.pe-user-top { display:flex; gap:6px; align-items:flex-start; line-height:1.35; margin-bottom:4px; }
.pe-user-tags { margin-top:6px; }
.pe-navhead { font-size:var(--t12); letter-spacing:.08em; text-transform:uppercase; color:var(--ink2); font-weight:600; margin:14px 0 4px 2px; }
.pe-preview { border:1px solid var(--accent); background:var(--accent-weak); border-radius:6px; padding:8px 12px; font-size:var(--t14);
  color:var(--ink); display:flex; gap:8px; align-items:center; }
.pe-list > div { border-left:2px solid var(--line2); padding:3px 0 3px 10px; margin:6px 0; font-size:var(--t14); color:var(--ink); }
.pe-onb-text { font-size:var(--t14); color:var(--ink); margin:6px 0 4px; }
.pe-tile { transition:border-color 150ms var(--ease); }
.pe-tile:hover { border-color:var(--line2); }
[class*="st-key-pe_rc_"], [class*="st-key-pe_hub_"], [class*="st-key-pe_da_"], .st-key-pe_signin_card, .st-key-pe_judge_card,
.st-key-pe_onboarding { background:var(--card); border-radius:6px; transition:border-color 150ms var(--ease); }
[class*="st-key-pe_rc_"]:hover, [class*="st-key-pe_hub_"]:hover, [class*="st-key-pe_da_"]:hover { border-color:var(--line2) !important; }
[class*="st-key-pe_rc_"][class*="_on"] { border-color:var(--accent) !important; }
.st-key-pe_judge_card { border-left:3px solid var(--accent) !important; }
@keyframes pe-in { from { opacity:0; transform:translateY(4px); } to { opacity:1; transform:none; } }
@media (max-width: 640px) {
  .pe-head { flex-direction:column; gap:6px; }
  .pe-grid { grid-template-columns:repeat(2,minmax(0,1fr)); }
  .stMarkdown h1.pe-title, h1.pe-title { font-size:var(--t22, 1.4rem) !important; }
  .stMarkdown h1.pe-hero-title { font-size:1.6rem !important; }
}
.pe-head, .pe-hero, .pe-grid, .pe-preview { animation:pe-in 240ms var(--ease) both; }
@media (prefers-reduced-motion: reduce) {
  .pe-head, .pe-hero, .pe-grid, .pe-preview, .pe-block, .pe-tile, .pe-rolecard, [class*="st-key-pe_"] { transition:none !important; animation:none !important; }
}
</style>
"""


def esc(x: object) -> str:
    return html.escape(str(x), quote=True)


@cache
def _svg(name: str) -> str:
    p = ICONS / f"{name}.svg"
    if not p.is_file():
        return ""
    return p.read_text(encoding="utf-8").replace("<svg ", '<svg aria-hidden="true" focusable="false" ', 1)


def icon(name: str) -> str:
    """A 16 px Phosphor icon, hidden from screen readers (always placed beside a text label)."""
    svg = _svg(name)
    return f'<span class="pe-ico">{svg}</span>' if svg else ""


def tag(text: str, tone: str = "", ico: str = "") -> str:
    return f'<span class="pe-tag {tone}">{icon(ico) if ico else ""}{esc(text)}</span>'


def unverified() -> str:
    return tag("Unverified feedback", "warn", "warning")


def evidence_line(n: int, channels: list[str] | str) -> str:
    """Evidence count and source channels, always labelled as unverified feedback."""
    if isinstance(channels, str):
        channels = [c for c in channels.split(";") if c]
    chans = ", ".join(sorted(set(channels))) or "none"
    return (
        f'<div class="pe-evidence">{icon("chat-text")} Evidence: {n} record{"s" if n != 1 else ""} · '
        f"channels: {esc(chans)} · {unverified()}</div>"
    )


def _st():
    import streamlit as st

    return st


def inject() -> None:
    _st().markdown(CSS, unsafe_allow_html=True)


def header(eyebrow: str, title: str, purpose: str, scope: str, ico: str = "") -> None:
    _st().markdown(
        f'<div class="pe-head vs-band"><div><div class="pe-eyebrow">{icon(ico) if ico else ""}{esc(eyebrow)}</div>'
        f'<h1 class="pe-title">{esc(title)}</h1><div class="pe-purpose">{esc(purpose)}</div></div>'
        f'<div class="pe-scope" title="Your data scope">{esc(scope)}</div></div>',
        unsafe_allow_html=True,
    )


def block(title: str, purpose: str = "", ico: str = "") -> None:
    """A block heading (Notion-style): title, one-line purpose. Content follows in Streamlit."""
    _st().markdown(
        f'<h2 class="pe-block-title">{icon(ico) if ico else ""}{esc(title)}</h2>'
        + (f'<div class="pe-block-sub">{esc(purpose)}</div>' if purpose else ""),
        unsafe_allow_html=True,
    )


def tiles(items: list[tuple]) -> str:
    """Flat metric tiles: (label, value, sub, sub_icon)."""
    cells = []
    for label, value, sub, *rest in items:
        ico = rest[0] if rest else ""
        cells.append(
            f'<div class="pe-tile"><div class="pe-tile-label">{esc(label)}</div>'
            f'<div class="pe-tile-value">{esc(value)}</div>'
            f'<div class="pe-tile-sub">{icon(ico) if ico else ""}{esc(sub)}</div></div>'
        )
    return f'<div class="pe-grid" tabindex="0" role="region" aria-label="Key figures">{"".join(cells)}</div>'


def state(kind: str, text: str) -> None:
    """Empty, error or no-permission state, with an icon and words (never colour alone)."""
    ico = {"empty": "tray", "error": "x-circle", "denied": "lock-key", "info": "info"}.get(kind, "info")
    _st().markdown(
        f'<div class="pe-state {kind}" role="status">{icon(ico)}<div>{esc(text)}</div></div>', unsafe_allow_html=True
    )


def quote(text: str, meta: str) -> str:
    return f'<div class="pe-quote">{esc(text)}<div class="pe-evidence">{esc(meta)}</div></div>'


def trend_tag(cur: float, prev: float) -> str:
    """Trend as an arrow icon plus words (Up 12%, Down 5%, Flat, New)."""
    if prev == 0:
        return tag("New" if cur else "Flat", "", "minus" if not cur else "arrow-up-right")
    change = (cur - prev) / prev
    if abs(change) < 0.1:
        return tag(f"Flat {change:+.0%}", "", "minus")
    return tag(f"{'Up' if change > 0 else 'Down'} {change:+.0%}", "warn" if change > 0 else "ok",
               "arrow-up-right" if change > 0 else "arrow-down-right")  # fmt: skip
