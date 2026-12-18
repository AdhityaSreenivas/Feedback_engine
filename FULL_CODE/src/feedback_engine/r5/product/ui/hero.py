"""Home-page hero: a typewriter headline and a looping, CSS-only illustration of the engine at work.

The illustration shows four short example messages (written for the illustration, not records from the data)
flowing into the engine mark and coming out as routed cards. Issue names and owner teams are read from the
taxonomy, so the cards follow the real routing table. Everything is HTML and CSS: no script, no network, and
with ``prefers-reduced-motion`` the headline is shown whole and the illustration is shown as a still frame.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from . import theme as T

HEADLINE = "Turn store chatter into a weekly action list."
CHAR_MS = 52  # typing speed
LOOP_S = 12  # one full cycle of the illustration
ROW_Y = [40, 110, 180, 250]  # row centres in the 290 px stage
ENGINE_Y = 145
STAGE_H = 290


@dataclass(frozen=True)
class Example:
    """One illustrative message and how the engine routes it."""

    channel: str
    text: str
    issue_keyword: str  # matched against the taxonomy's issue names
    severity: str
    priority: str


EXAMPLES = [
    Example("in-app", "Found a small glass piece inside the bread loaf", "Foreign object", "critical", "P1"),
    Example(
        "shift note", "AC band hai since morning, customers bahut pareshaan", "Equipment breakdown", "medium", "P3"
    ),
    Example("review", "Paal packet expiry date mudinjiruchu, romba mosam", "Expired", "high", "P1"),
    Example("call centre", "Paise kaaple pan order zhala nahi", "Payment failure", "medium", "P3"),
]

SEV_TONE = {"critical": "p1", "high": "p2", "medium": "p3", "low": "neutral"}
PRI_TONE = {"P1": "p1", "P2": "p2", "P3": "p3"}

CSS = f"""
<style>
.fe-hero {{ display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.12fr); gap: 32px; align-items: center; }}
@media (max-width: 1100px) {{ .fe-hero {{ grid-template-columns: 1fr; }} .fe-stage {{ max-width: 520px; }} }}
.fe-type {{ display: inline; }}
.fe-w {{ white-space: nowrap; display: inline-block; }}
.fe-c {{ display: inline-block; }}
.fe-stage {{ position: relative; height: {STAGE_H}px; width: 100%; border: 1px solid var(--line); border-radius: 10px;
            background: var(--bg); overflow: hidden; }}
.fe-stage::before {{ content: ""; position: absolute; inset: 0;
            background-image: radial-gradient(circle, #dcd7cd 1px, transparent 1px); background-size: 18px 18px;
            opacity: .55; }}
.fe-lane {{ position: absolute; top: {ENGINE_Y}px; left: 8%; right: 8%; height: 1px; background: var(--line2); }}
.fe-engine {{ position: absolute; left: 50%; top: {ENGINE_Y}px; width: 52px; height: 52px; margin: -26px 0 0 -26px;
             border-radius: 12px; background: var(--ink); display: flex; align-items: center; justify-content: center;
             z-index: 3; }}
.fe-engine svg {{ width: 30px; height: 30px; }}
.fe-ring {{ position: absolute; left: 50%; top: {ENGINE_Y}px; width: 52px; height: 52px; margin: -26px 0 0 -26px;
           border-radius: 12px; border: 1.5px solid var(--accent); opacity: 0; z-index: 2; }}
.fe-in, .fe-out {{ position: absolute; height: 58px; box-sizing: border-box; border-radius: 8px; background: #fff;
                  border: 1px solid var(--line); padding: 6px 10px; z-index: 4; }}
.fe-in {{ left: 2.5%; width: 39%; }}
.fe-out {{ right: 2.5%; width: 39%; }}
.fe-ch {{ font-family: var(--mono); font-size: 10px; color: var(--ink3); text-transform: uppercase; letter-spacing: .06em; }}
.fe-tx {{ font-size: 11.5px; line-height: 1.3; color: var(--ink); overflow: hidden; display: -webkit-box;
          -webkit-line-clamp: 2; -webkit-box-orient: vertical; }}
.fe-iss {{ font-size: 11.5px; font-weight: 600; color: var(--ink); white-space: nowrap; overflow: hidden;
          text-overflow: ellipsis; }}
.fe-chips {{ display: flex; gap: 4px; margin-top: 5px; flex-wrap: nowrap; }}
.fe-chips .vs-badge {{ font-size: 10px; padding: 0 5px; }}
.fe-note {{ font-size: var(--t12); color: var(--ink3); margin-top: 8px; }}
@media (prefers-reduced-motion: no-preference) {{
  .fe-c {{ opacity: 0; animation: feChar 1ms linear forwards, feCaret {CHAR_MS * 2}ms steps(1); }}
  .fe-c.fe-last {{ animation: feChar 1ms linear forwards, feBlink 0.9s steps(1) 5; }}
  .fe-ring {{ animation: fePulse {LOOP_S / 4}s var(--ease) infinite; animation-delay: {LOOP_S * 0.36}s; }}
  .fe-hero p, .fe-hero .fe-cta {{ animation: vsUp 520ms var(--ease) both; }}
}}
@keyframes feChar {{ to {{ opacity: 1; }} }}
@keyframes feCaret {{ 0% {{ box-shadow: 2px 0 0 var(--accent); }} 100% {{ box-shadow: none; }} }}
@keyframes feBlink {{ 0% {{ box-shadow: 3px 0 0 var(--accent); }} 50% {{ box-shadow: none; }} }}
@keyframes fePulse {{ 0% {{ opacity: .7; transform: scale(1); }} 70%, 100% {{ opacity: 0; transform: scale(1.6); }} }}
</style>
"""


def _typewriter(text: str) -> str:
    """The headline as per-character spans revealed one after another; words never break across lines."""
    out, i = [], 0
    words = text.split(" ")
    for wi, word in enumerate(words):
        chars = []
        for ch in word + (" " if wi < len(words) - 1 else ""):
            last = i == len(text) - 1
            cls = "fe-c fe-last" if last else "fe-c"
            chars.append(
                f'<span class="{cls}" style="animation-delay:{i * CHAR_MS}ms">{"&nbsp;" if ch == " " else T.esc(ch)}</span>'
            )
            i += 1
        out.append(f'<span class="fe-w">{"".join(chars)}</span>')
    return f'<span class="fe-type" aria-label="{T.esc(text)}">{"".join(out)}</span>'


def _row_keyframes(n: int, dy: int) -> str:
    """Keyframes for row ``n``: the message drifts right into the engine; the routed card leaves it."""
    return f"""
@keyframes feIn{n} {{
  0% {{ opacity: 0; transform: translate(-16px, 0); }}
  6% {{ opacity: 1; transform: translate(0, 0); }}
  24% {{ opacity: 1; transform: translate(14px, 0); }}
  36% {{ opacity: 0; transform: translate(120px, {dy}px) scale(.55); }}
  100% {{ opacity: 0; transform: translate(120px, {dy}px) scale(.55); }}
}}
@keyframes feOut{n} {{
  0%, 36% {{ opacity: 0; transform: translate(-120px, {dy}px) scale(.55); }}
  48% {{ opacity: 1; transform: translate(0, 0) scale(1); }}
  86% {{ opacity: 1; transform: translate(0, 0) scale(1); }}
  96%, 100% {{ opacity: 0; transform: translate(10px, 0) scale(1); }}
}}"""


def _stage(taxonomy: pd.DataFrame) -> str:
    """The looping illustration (a still, fully composed frame when motion is reduced)."""
    names = taxonomy["issue_type"].astype(str).tolist()
    owners = dict(zip(names, taxonomy["owner_function"].astype(str), strict=False))
    keyframes, rows, rules = [], [], []
    for n, (ex, y) in enumerate(zip(EXAMPLES, ROW_Y, strict=False)):
        name = next((m for m in names if m.lower().startswith(ex.issue_keyword.lower())), None)
        if name is None:  # taxonomy without this type: leave the row out rather than invent it
            continue
        short = name.split(" (")[0].split(" / ")[0]
        delay = -LOOP_S + n * LOOP_S / 4  # negative: the loop is already running on first paint
        keyframes.append(_row_keyframes(n, ENGINE_Y - y))
        anim_in = f"feIn{n} {LOOP_S}s cubic-bezier(.2,.7,.2,1) {delay}s infinite"
        anim_out = f"feOut{n} {LOOP_S}s cubic-bezier(.2,.7,.2,1) {delay}s infinite"
        top = y - 29
        rows.append(
            f'<div class="fe-in" style="top:{top}px">'
            f'<div class="fe-ch">{T.esc(ex.channel)}</div><div class="fe-tx">{T.esc(ex.text)}</div></div>'
            f'<div class="fe-out" style="top:{top}px">'
            f'<div class="fe-iss">{T.esc(short)}</div><div class="fe-chips">'
            f"{T.badge_html(ex.priority, PRI_TONE[ex.priority])}{T.badge_html(ex.severity, SEV_TONE[ex.severity])}"
            f"{T.badge_html(owners.get(name, ''), 'neutral')}</div></div>"
        )
        k = len(rows) - 1
        rules.append(f"#fe-r{k} .fe-in{{animation:{anim_in};}}#fe-r{k} .fe-out{{animation:{anim_out};}}")
    anim_rules = "".join(rules)
    body = "".join(f'<div id="fe-r{n}">{r}</div>' for n, r in enumerate(rows))
    mark = (
        '<svg viewBox="0 0 26 26" aria-hidden="true"><path d="M6 8.5h14M6 13h9M6 17.5h5.5" stroke="#f7f6f3" '
        'stroke-width="2.2" stroke-linecap="round"/><circle cx="19" cy="17.5" r="2.6" fill="#c2410c"/></svg>'
    )
    return (
        f"<style>@media (prefers-reduced-motion: no-preference) {{{''.join(keyframes)}{anim_rules}}}</style>"
        f'<div class="fe-stage" role="img" aria-label="Feedback flowing into the engine and coming out routed">'
        f'<div class="fe-lane"></div><div class="fe-ring"></div><div class="fe-engine">{mark}</div>{body}</div>'
        '<div class="fe-note">Illustration: example messages written for this animation, not records from the data. '
        "Issue names and owner teams come from the taxonomy.</div>"
    )


def hero_html(bundle) -> str:
    """The full hero block: headline (typed), the data paragraph (counted from the bundle) and the illustration."""
    fb = bundle.feedback
    para = (
        f"{len(fb):,} feedback records from {fb['channel'].nunique()} channels and {len(bundle.stores)} stores, in "
        "English, Hinglish and transliterated Tamil and Marathi. Each is classified, routed to the team that owns it, "
        "escalated if it is a safety risk, and rolled into a one-page brief per region. Store problems are flagged "
        "before they spread."
    )
    left = (
        '<div><div class="vs-eyebrow">Feedback Engine · our answer to RT-05 (Voice of Store)</div>'
        f"<h1>{_typewriter(HEADLINE)}</h1><p>{T.esc(para)}</p></div>"
    )
    return CSS + f'<div class="vs-hero"><div class="fe-hero">{left}<div>{_stage(bundle.taxonomy)}</div></div></div>'
