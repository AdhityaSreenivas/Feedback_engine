"""Small animated strips that reuse the Home hero's motion along the flow: a record becoming a routed card
(Classify), evidence records building into a P2 flag (Emerging issues). Pure CSS, offline; only transform and
opacity move. With reduced motion each strip shows its final state. All values are passed in by the page.
"""

from __future__ import annotations

from . import theme as T

CSS = """
<style>
.fl { position: relative; display: grid; grid-template-columns: minmax(0, 1.25fr) 64px minmax(0, 1fr); gap: 10px; align-items: center;
      background: #fff; border: 1px solid var(--line); border-radius: 12px; padding: 16px 18px; margin: 6px 0 14px;
      box-shadow: 0 1px 2px rgba(28,27,25,.04), 0 12px 28px -18px rgba(28,27,25,.25); overflow: hidden; }
.fl-k { font-family: var(--mono); font-size: 10.5px; letter-spacing: .08em; text-transform: uppercase; color: var(--ink3); margin-bottom: 6px; }
.fl-in { background: var(--bg); border: 1px solid var(--line); border-radius: 10px; padding: 10px 12px; font-size: 13px;
         color: var(--ink); line-height: 1.45; display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
.fl-eng { position: relative; width: 46px; height: 46px; margin: 0 auto; border-radius: 12px; background: #1c1b19;
          display: grid; place-items: center; }
.fl-eng::before { content: ""; position: absolute; inset: -6px; border-radius: 16px; border: 1px solid rgba(194,65,12,.35); }
.fl-eng i { display: block; width: 18px; height: 2px; background: #f7f6f3; border-radius: 2px; box-shadow: 0 5px 0 #f7f6f3, 0 10px 0 #c9c3b8; transform: translateY(-5px); }
.fl-mid { position: relative; height: 56px; display: grid; place-items: center; }
.fl-mid .fl-eng { position: relative; z-index: 2; }
.fl-track { position: absolute; left: -10px; right: -10px; top: 50%; height: 2px; background: repeating-linear-gradient(90deg, var(--line2) 0 6px, transparent 6px 11px); }
.fl-dot { position: absolute; left: -10px; top: calc(50% - 4px); --run: 76px; z-index: 1; width: 8px; height: 8px; border-radius: 50%; background: var(--accent); opacity: 0; }
.fl-out { background: #fff; border: 1px solid var(--line); border-radius: 10px; padding: 10px 12px;
          box-shadow: 0 2px 6px rgba(28,27,25,.06), 0 16px 30px -18px rgba(28,27,25,.4); }
.fl-out b { display: block; font-size: 14px; color: var(--ink); margin-bottom: 6px; line-height: 1.3; }
.fl-tags { display: flex; flex-wrap: wrap; gap: 5px; }
.fl-ev { display: flex; flex-wrap: wrap; gap: 5px; }
.fl-ev span { font-family: var(--mono); font-size: 10.5px; background: var(--bg); border: 1px solid var(--line); border-radius: 6px;
              padding: 3px 6px; color: var(--ink2); }
.fl-bars { display: grid; grid-template-columns: 74px minmax(0, 1fr) 46px; gap: 6px 8px; align-items: center; font-size: 11.5px;
           color: var(--ink2); margin-top: 8px; }
.fl-bars .tr { height: 8px; border-radius: 4px; background: #efede8; overflow: hidden; }
.fl-bars .tr i { display: block; height: 100%; border-radius: 4px; transform-origin: left; }
.fl-bars .n { font-family: var(--mono); color: var(--ink); text-align: right; }
@media (max-width: 900px) { .fl { grid-template-columns: 1fr; } .fl-eng { margin: 4px auto; } .fl-track, .fl-dot { display: none; } }
@media (prefers-reduced-motion: no-preference) {
  .fl-in { animation: flIn 900ms var(--ease) both; }
  .fl-eng::before { animation: flPulse 2.4s ease-out 700ms infinite; }
  .fl-dot { animation: flRun 2.4s var(--ease) 500ms infinite; }
  .fl-dot.d2 { animation-delay: 1.3s; }
  .fl-out { animation: flOut 700ms var(--ease) 650ms both; }
  .fl-ev span { animation: flChip 420ms var(--ease) both; }
  .fl-bars .tr i { animation: flBar 900ms var(--ease) 500ms both; }
}
@keyframes flIn { from { opacity: 0; transform: translateX(-14px); } to { opacity: 1; transform: none; } }
@keyframes flOut { from { opacity: 0; transform: translateX(-18px) scale(.97); } to { opacity: 1; transform: none; } }
@keyframes flPulse { 0% { transform: scale(.9); opacity: .9; } 100% { transform: scale(1.35); opacity: 0; } }
@keyframes flRun { 0% { transform: translateX(0); opacity: 0; } 15% { opacity: 1; } 85% { opacity: 1; } 100% { transform: translateX(var(--run)); opacity: 0; } }
@keyframes flChip { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: none; } }
@keyframes flBar { from { transform: scaleX(0); } to { transform: scaleX(1); } }
</style>
"""


def _engine() -> str:
    # a dashed track through the engine mark, with two dots running along it
    return (
        '<div class="fl-mid" aria-hidden="true"><div class="fl-track"></div>'
        '<div class="fl-dot"></div><div class="fl-dot d2"></div><div class="fl-eng"><i></i></div></div>'
    )


def classify_flow(text: str, title: str, tags: list[str]) -> str:
    """Typed or picked text flowing through the engine into its routed card. ``tags`` are badge HTML strings."""
    return (
        CSS
        + '<div class="fl" role="img" aria-label="The record and the routed result">'
        + f'<div><div class="fl-k">Input record</div><div class="fl-in">{T.esc(text)}</div></div>'
        + _engine()
        + f'<div><div class="fl-k">Routed result</div><div class="fl-out"><b>{T.esc(title)}</b>'
        + f'<div class="fl-tags">{"".join(tags)}</div></div></div></div>'
    )


def evidence_flow(ids: list[str], observed: int, expected: float, title: str, tags: list[str]) -> str:
    """Cited evidence records feeding the engine, observed vs expected bars, and the resulting P2 flag card."""
    chips = "".join(f'<span style="animation-delay:{80 * i}ms">{T.esc(x)}</span>' for i, x in enumerate(ids[:12]))
    more = f"<span>+{len(ids) - 12} more</span>" if len(ids) > 12 else ""
    top = max(float(observed), float(expected), 1.0)
    bars = (
        '<div class="fl-bars">'
        f'<span>Expected</span><span class="tr"><i style="width:{100 * expected / top:.1f}%;background:#b9b3a8"></i></span>'
        f'<span class="n">{expected:.1f}</span>'
        f'<span>Observed</span><span class="tr"><i style="width:{100 * observed / top:.1f}%;background:var(--accent)"></i></span>'
        f'<span class="n">{observed}</span></div>'
    )
    return (
        CSS
        + '<div class="fl" role="img" aria-label="Evidence records, observed against expected, and the flag">'
        + f'<div><div class="fl-k">{len(ids)} cited evidence records</div><div class="fl-ev">{chips}{more}</div>{bars}</div>'
        + _engine()
        + f'<div><div class="fl-k">Raised flag</div><div class="fl-out"><b>{T.esc(title)}</b>'
        + f'<div class="fl-tags">{"".join(tags)}</div></div></div></div>'
    )


DEMO_CSS = """
<style>
.vs-demo-dots i { position: relative; overflow: hidden; }
.vs-demo-dots i.on { box-shadow: 0 0 0 2px rgba(194,65,12,.15); }
.vs-demo-dots i.now { width: 26px; background: var(--accent); }
.vs-demo-dots i.now::after { content: ""; position: absolute; inset: 0; background: linear-gradient(90deg, transparent, rgba(255,255,255,.75), transparent); }
@media (prefers-reduced-motion: no-preference) {
  .vs-demo-dots i { transition: width 300ms var(--ease), background 300ms var(--ease); }
  .vs-demo-dots i.now::after { animation: flSheen 1.8s ease-in-out infinite; }
}
@keyframes flSheen { from { transform: translateX(-100%); } to { transform: translateX(100%); } }
</style>
"""
