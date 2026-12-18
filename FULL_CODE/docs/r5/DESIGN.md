# Dashboard design notes

The dashboard is Streamlit with one stylesheet (`src/feedback_engine/r5/product/ui/theme.py`). It aims to look
calm and dense, like a developer tool or a printed report: flat surfaces, 1 px borders, one warm accent.

## Tokens

| Token | Value | Use |
|---|---|---|
| `--ink` | `#1c1b19` | text, primary buttons |
| `--ink2` / `--ink3` | `#5f5b54` / `#8a857c` | secondary text, labels |
| `--bg` / `--side` / `--card` | `#f7f6f3` / `#f0eee9` / `#ffffff` | page, sidebar, cards |
| `--line` / `--line2` | `#e6e2db` / `#d6d1c8` | borders, hover borders |
| `--accent` | `#c2410c` | eyebrow labels, active nav, tab indicator, focus ring, demo bar |
| Status tones | P1 / P2 / P3, Measured / Estimated / Unknown, ok / warn / fail | each is a tint and a dark ink **plus a text label and a glyph** (✓ ✕ ! ● ◐ ○) |
| Chart series | `#2563a8`, `#c2410c`, `#1b9e77`, then the validated default order | checked with the palette validator: lightness, chroma, colour-blind separation and contrast pass on white |

No gradients, no heavy shadows, no emojis, no em dashes in interface copy.

## Type

- Families: IBM Plex Sans and IBM Plex Mono first, falling back to the system UI font and SF Mono / Menlo /
  Consolas. Plex is under the SIL Open Font License and may be bundled. It is **not bundled yet**, because doing
  so means downloading the font files; until then the system stack renders, and the app works offline either way.
- Scale: 12 / 14 / 16 / 20 / 28 / 44 px (`--t12` to `--t44`). Display sizes use tighter tracking (-0.02 to
  -0.03 em). Labels are 12 px uppercase with wide tracking.
- Mono with tabular figures for ids, counts, scores and timestamps, so columns line up. KPI values that are
  words (Measured, Unknown) switch to the sans face at 20 px.
- Evidence quotes use a long measure (max 80 characters a line) and a thin left rule.

## Motion

- Only `transform` and `opacity` are animated. Ease-out `cubic-bezier(0.2, 0.7, 0.2, 1)`, no bounce.
- Microinteractions take 120 to 200 ms: hover borders, button press (scale 0.98), chip toggles, expander hover,
  tab indicator.
- Staged reveals take 260 to 520 ms: page header, landing hero (eyebrow, then headline, then paragraph), KPI cards
  staggered by 40 ms.
- `prefers-reduced-motion: reduce` removes every animation and transition; the final state is shown.

## UX principles and where they apply

| Principle | Where |
|---|---|
| One promise, proof near the top, how it works, rules, trust, call to action | Home |
| Faceted filters as chips with live counts and one-click clear | Operational overview (region, channel, severity); each facet's counts reflect the other filters |
| Every number states its window and normalisation | KPI subtitles; brief ranking ("per 1,000 footfall") |
| Feedback is unverified until a person decides; one post is never systemic | Safety and team queues (*human status* column), flag evidence rule on Home and Emerging issues |
| Colour is never the only signal | badges carry text and a glyph; chart series have legends and tooltips |
| Visible focus | 2 px accent outline on `:focus-visible` |
| Clear empty, loading, error and success states | `empty_state`, spinners on long runs, `callout` tones, a success message or toast after every saved decision |
| Honest basis on every metric | Measured / Estimated / Unknown badges; no single credibility score |

## Fonts

IBM Plex Sans (400, 500, 600) and IBM Plex Mono (400, 500) are bundled as woff2 files in
`FULL_CODE/static/fonts/` with their SIL Open Font License (`OFL-LICENSE.txt`), downloaded from the official
github.com/IBM/plex releases. Streamlit serves them locally (`enableStaticServing` in `FULL_CODE/.streamlit/config.toml`),
so the dashboard needs no network; system fonts are the fallback. The PDF briefs keep ReportLab's built-in Helvetica.

## Charts, depth and motion

- **Signature charts** (`ui/viz.py`, inline SVG): a 3D risk skyline (region × week, bar height and shade = share of
  records predicted high/critical), area/line charts that draw themselves in, and donuts with share bars. Every chart
  has labelled axes or a legend, a hover read-out with exact values, and a numbered mono kicker ("01 // VOLUME").
- **Altair charts** elsewhere use one-hue gradient bars and a soft area under the first line, with a hover rule.
- **Floating cards**: dark header bands with metric cards floating over their lower edge (Regional brief, Emerging
  issues, Model lab); the Home proof cards float over the hero; chart panels carry a small floating insight card
  (computed from the same data). Cards lift slightly on hover.
- **Flow strips** (`ui/flows.py`) reuse the hero's motion: on Classify the input record runs through the engine mark
  into its routed card; on Emerging issues the cited evidence records and observed-vs-expected bars feed the raised
  flag. The demo bar's current step has a moving sheen.
- Only transform, opacity and stroke offsets animate; with reduced motion every chart and strip shows its final state.

## Home hero

The product name in the interface is **Feedback Engine** (our answer to RT-05, whose challenge title is "Voice of
Store"). The headline types itself out character by character (52 ms a character, a caret that blinks a few
times and stops); words never break across lines. On the right, a CSS-only loop (12 s) shows four example
messages, written for the illustration and labelled as such, flowing into the engine mark and leaving as routed
cards. Issue names and owner teams are read from the taxonomy. With reduced motion the headline is shown whole
and the illustration as a still frame. Below 1100 px the two columns stack. Code: `ui/hero.py`.

## Logo

`FULL_CODE/assets/logo.svg` (wordmark) and `logo_mark.svg` (26 px mark): a dark rounded square with three text
lines and one accent dot, with the wordmark "Feedback Engine", readable at favicon size.
