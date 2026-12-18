"""One shared polish layer for every page (the dashboard and the persona pages).

It brings all pages to the look of the judge-demo pages without touching any page's content: every page title
sits in a slim dark band, cards and tiles share one shape, lift and zoom slightly on hover, enter with a short
stagger, charts and tables fade in, expanders and tabs open smoothly, and rows of metric tiles become swipeable
carousels on phones. Motion uses transform and opacity only, and ``prefers-reduced-motion`` turns all of it off.
"""

from __future__ import annotations

CSS = """
<style>
/* ---- page titles: a slim band in the judge-demo style (light text on the dark band) */
.vs-page-head.vs-band, .pe-head.vs-band { border-bottom:0; padding:20px 24px 20px; margin:0 0 18px; border-radius:14px; }
.vs-page-head.vs-band .vs-title { color:#fff; }
.vs-page-head.vs-band .vs-sub { color:#d8d3ca; }
.vs-page-head.vs-band .vs-eyebrow { color:#f3a77e; }
.pe-head.vs-band { margin-top:6px; display:flex; align-items:flex-start; justify-content:space-between; gap:16px; }
.pe-head.vs-band .pe-eyebrow { color:#f3a77e; }
.pe-head.vs-band .pe-eyebrow .pe-ico svg { color:#f3a77e; fill:currentColor; }
.stMarkdown .pe-head.vs-band h1.pe-title { color:#fff !important; }
.pe-head.vs-band .pe-purpose { color:#d8d3ca; }
.pe-head.vs-band .pe-scope { background:rgba(255,255,255,.08); color:#f7f6f3; border-color:rgba(255,255,255,.22); z-index:1; }
.vs-band > * { position:relative; z-index:1; }

/* ---- one card shape: tiles match the dashboard's metric cards */
.pe-grid { gap:12px !important; margin:4px 0 8px; }
.pe-tile { border-radius:8px !important; padding:14px 16px !important; display:flex; flex-direction:column; gap:4px;
  box-shadow:0 1px 2px rgba(28,27,25,.04), 0 8px 22px -16px rgba(28,27,25,.22); }
.pe-tile-value { font-size:var(--t28) !important; font-weight:500; letter-spacing:-.02em; line-height:1.15; }
.pe-tile-label { font-weight:600; letter-spacing:.07em !important; }
.pe-tile-sub { margin-top:auto; }

/* ---- hover: a gentle lift and zoom on every card, tile and boxed block */
.vs-card, .pe-tile, .pe-state, .vs-rule, .fe-stage, .ln-stage,
[data-testid="stVegaLiteChart"], [data-testid="stArrowVegaLiteChart"] {
  transition:transform 200ms var(--ease), box-shadow 200ms var(--ease), border-color 200ms var(--ease); }
.vs-card:hover, .pe-tile:hover { transform:translateY(-3px) scale(1.015); border-color:var(--line2);
  box-shadow:0 2px 4px rgba(28,27,25,.05), 0 16px 30px -18px rgba(28,27,25,.32); }
.vs-track .vs-card:hover { transform:translateY(-4px) scale(1.02); }
[data-testid="stVegaLiteChart"]:hover, [data-testid="stArrowVegaLiteChart"]:hover { transform:translateY(-2px); }
div[data-testid="stVerticalBlockBorderWrapper"] { transition:border-color 200ms var(--ease), box-shadow 200ms var(--ease); }
div[data-testid="stVerticalBlockBorderWrapper"]:hover { border-color:var(--line2) !important; }
div[data-testid="stExpander"] details { transition:border-color 200ms var(--ease); }
div[data-testid="stExpander"] details:hover { border-color:var(--line2); }
.stButton > button:hover, .stDownloadButton > button:hover { transform:translateY(-1px); }
.stButton > button:active, .stDownloadButton > button:active { transform:scale(.98); }

/* ---- even spacing between blocks; boxed blocks breathe */
[data-testid="stMainBlockContainer"] [data-testid="stVerticalBlock"] { row-gap:14px; }
div[data-testid="stVerticalBlockBorderWrapper"] { border-radius:10px !important; }
[data-testid="stDataFrame"] { border-radius:10px; overflow:hidden; }
.pe-block-title { margin-top:22px !important; }

/* ---- phones: rows of metric tiles become swipeable carousels */
@media (max-width: 640px) {
  .pe-grid { display:flex !important; overflow-x:auto; scroll-snap-type:x mandatory; padding-bottom:6px;
    -webkit-overflow-scrolling:touch; }
  .pe-grid > .pe-tile { flex:0 0 72%; scroll-snap-align:start; }
  .vs-float-row { display:flex !important; overflow-x:auto; scroll-snap-type:x mandatory; margin:-30px 0 18px 12px; padding:0 12px 6px 0; }
  .vs-float-row > .vs-card { flex:0 0 68%; scroll-snap-align:start; }
  .pe-head.vs-band { flex-direction:column; gap:8px; padding:16px; }
  .vs-page-head.vs-band { padding:16px; }
  .vs-badge { white-space:normal; max-width:100%; }
}

/* ---- motion: staggered entrance, charts and tables fade in, smooth expanders and tabs */
@keyframes plUp { from { opacity:0; transform:translateY(10px); } to { opacity:1; transform:none; } }
@keyframes plIn { from { opacity:0; transform:scale(.985); } to { opacity:1; transform:none; } }
@keyframes plFade { from { opacity:0; } to { opacity:1; } }
@media (prefers-reduced-motion: no-preference) {
  /* backwards fill: the entrance must not keep holding transform, or hover zoom never applies */
  .pe-tile { animation:plUp 420ms var(--ease) backwards; }
  .vs-card, .vs-float-row .vs-card, [data-testid="stVegaLiteChart"], [data-testid="stArrowVegaLiteChart"] { animation-fill-mode:backwards !important; }
  .pe-grid > .pe-tile:nth-child(2) { animation-delay:50ms; } .pe-grid > .pe-tile:nth-child(3) { animation-delay:100ms; }
  .pe-grid > .pe-tile:nth-child(4) { animation-delay:150ms; } .pe-grid > .pe-tile:nth-child(5) { animation-delay:200ms; }
  .pe-grid > .pe-tile:nth-child(6) { animation-delay:250ms; } .pe-grid > .pe-tile:nth-child(n+7) { animation-delay:300ms; }
  .vs-page-head.vs-band, .pe-head.vs-band { animation:plUp 420ms var(--ease) both; }
  [data-testid="stVegaLiteChart"], [data-testid="stArrowVegaLiteChart"], .vz-panel { animation:plIn 520ms var(--ease) 120ms backwards; }
  [data-testid="stDataFrame"], [data-testid="stTable"] { animation:plFade 420ms var(--ease) 120ms both; }
  div[data-testid="stExpander"] details[open] > div { animation:plUp 240ms var(--ease) both; }
  .stTabs [data-baseweb="tab-panel"] { animation:plFade 260ms var(--ease) both; }
  div[data-testid="stVerticalBlockBorderWrapper"] { animation:plUp 380ms var(--ease) both; }
  .pe-state, .vs-callout { animation:plUp 300ms var(--ease) both; }
}
@media (prefers-reduced-motion: reduce) {
  .vs-card:hover, .pe-tile:hover, .stButton > button:hover, [data-testid="stVegaLiteChart"]:hover { transform:none !important; }
}
</style>
"""
