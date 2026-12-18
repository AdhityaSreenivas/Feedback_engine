"""The sign-in page's own illustration: one engine mark, six role lanes.

A signal leaves the engine along each lane in turn and lights that role's card with its scope, while a dashed
orbit turns slowly around the mark. It is in the same family as the Home illustration (calm, CSS only, offline)
but shows a different idea: one sign-in, a different scope for each role. Motion uses transform and opacity
only; with ``prefers-reduced-motion`` every card is shown lit and nothing moves.
"""

from __future__ import annotations

from html import escape

from ..roles import ADMIN, CALL_CENTRE, EXECUTIVE, FUNCTION_OWNER, REGIONAL_MANAGER, STORE_MANAGER

W, H = 480, 300
CX, CY = W / 2, H / 2
LOOP_S = 9.0
CARD_W, CARD_H = 150, 42
# role, short name, scope, card centre (a hexagon around the engine)
LANES = [
    (EXECUTIVE, "Executive", "All five regions", (240, 30)),
    (REGIONAL_MANAGER, "Regional Manager", "One region", (388, 92)),
    (STORE_MANAGER, "Store Manager", "One store", (388, 208)),
    (FUNCTION_OWNER, "Function Owner", "One function", (240, 270)),
    (CALL_CENTRE, "Call-Centre", "Tickets only", (92, 208)),
    (ADMIN, "Admin / Analyst", "Users and audit", (92, 92)),
]


def _css() -> str:
    step = LOOP_S / len(LANES)
    rules = []
    for i, (_, _, _, (x, y)) in enumerate(LANES):
        # the signal stops at the card's edge facing the engine
        dx, dy = (x - CX) * 0.72, (y - CY) * 0.72
        rules.append(
            f"@keyframes lnDot{i} {{ 0% {{ opacity:0; transform:translate(0,0); }} 4% {{ opacity:1; }}"
            f" 18% {{ opacity:1; transform:translate({dx:.1f}px,{dy:.1f}px); }}"
            f" 24%, 100% {{ opacity:0; transform:translate({dx:.1f}px,{dy:.1f}px); }} }}"
            f".ln-dot{i} {{ animation:lnDot{i} {LOOP_S}s cubic-bezier(.3,.6,.2,1) {i * step - LOOP_S:.2f}s infinite; }}"
            f".ln-lit{i} {{ animation:lnLit {LOOP_S}s ease {i * step - LOOP_S:.2f}s infinite; }}"
        )
    return (
        "<style>"
        ".ln-stage { position:relative; border:1px solid var(--line); border-radius:10px; background:var(--card); }"
        ".ln-stage svg { display:block; width:100%; height:auto; }"
        ".ln-line { stroke:var(--line2); stroke-width:1; }"
        ".ln-card { fill:var(--card); stroke:var(--line); stroke-width:1; }"
        ".ln-lit { fill:none; stroke:var(--accent); stroke-width:1.6; opacity:1; }"
        ".ln-name { font: 600 13px var(--sans); fill:var(--ink); }"
        ".ln-scope { font: 400 11px var(--mono); fill:var(--ink2); }"
        ".ln-dotc { fill:var(--accent); }"
        ".ln-orbit { fill:none; stroke:var(--line2); stroke-width:1; stroke-dasharray:3 6; "
        "transform-box:fill-box; transform-origin:center; }"
        ".ln-ring { fill:none; stroke:var(--accent); stroke-width:1.4; opacity:0; transform-box:fill-box; "
        "transform-origin:center; }"
        ".ln-note { font-size:var(--t12); color:var(--ink2); margin-top:8px; }"
        "@media (prefers-reduced-motion: no-preference) {"
        " .ln-lit { opacity:0; }"
        " @keyframes lnLit { 0%, 14% { opacity:0; } 20% { opacity:1; } 46% { opacity:1; } 58%, 100% { opacity:0; } }"
        " @keyframes lnSpin { to { transform:rotate(360deg); } }"
        f" @keyframes lnPulse {{ 0% {{ opacity:.7; transform:scale(1); }} 60%, 100% {{ opacity:0; transform:scale(1.7); }} }}"
        " .ln-orbit { animation:lnSpin 40s linear infinite; }"
        f" .ln-ring {{ animation:lnPulse {LOOP_S / len(LANES):.2f}s ease-out infinite; }}" + "".join(rules) + "}"
        "</style>"
    )


def lanes_html() -> str:
    """The illustration as one block of HTML (inline SVG plus its CSS)."""
    lines, cards, dots = [], [], []
    for i, (_, name, scope, (x, y)) in enumerate(LANES):
        lines.append(f'<line class="ln-line" x1="{CX}" y1="{CY}" x2="{x}" y2="{y}"/>')
        rx, ry = x - CARD_W / 2, y - CARD_H / 2
        cards.append(
            f'<g><rect class="ln-card" x="{rx}" y="{ry}" width="{CARD_W}" height="{CARD_H}" rx="7"/>'
            f'<rect class="ln-lit ln-lit{i}" x="{rx}" y="{ry}" width="{CARD_W}" height="{CARD_H}" rx="7"/>'
            f'<text class="ln-name" x="{rx + 12}" y="{y - 3}">{escape(name)}</text>'
            f'<text class="ln-scope" x="{rx + 12}" y="{y + 13}">{escape(scope)}</text></g>'
        )
        dots.append(f'<circle class="ln-dotc ln-dot{i}" cx="{CX}" cy="{CY}" r="3.5"/>')
    engine = (
        f'<circle class="ln-orbit" cx="{CX}" cy="{CY}" r="54"/>'
        f'<rect class="ln-ring" x="{CX - 26}" y="{CY - 26}" width="52" height="52" rx="12"/>'
        f'<rect x="{CX - 26}" y="{CY - 26}" width="52" height="52" rx="12" fill="#1c1b19"/>'
        f'<g transform="translate({CX - 15},{CY - 15}) scale(1.15)">'
        '<path d="M6 8.5h14M6 13h9M6 17.5h5.5" stroke="#f7f6f3" stroke-width="2.2" stroke-linecap="round" fill="none"/>'
        '<circle cx="19" cy="17.5" r="2.6" fill="#c2410c"/></g>'
    )
    svg = (
        f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="One sign-in opening a different scope for each of six roles">'
        + "".join(lines)
        + "".join(dots)
        + engine
        + "".join(cards)
        + "</svg>"
    )
    return (
        _css()
        + f'<div class="ln-stage">{svg}</div>'
        + '<div class="ln-note">Illustration: one sign-in, six roles, each with its own scope.</div>'
    )
