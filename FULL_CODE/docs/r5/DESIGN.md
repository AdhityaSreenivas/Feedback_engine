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

No emojis and no em dashes in interface copy. **What ships (December 2026):** at the owner's request the final
pages use soft card shadows, hover lift and zoom, subtle gradients on hero panels and chart areas, carousels and
entrance animations. All motion is transform and opacity only and is switched off under `prefers-reduced-motion`.
The earlier "flat, no gradients, no shadows" rule below describes the first design pass and is superseded.

## Type

- Families: IBM Plex Sans and IBM Plex Mono first, falling back to the system UI font and SF Mono / Menlo /
  Consolas. Plex is under the SIL Open Font License and is bundled as woff2 files (see below), so the app
  renders the same offline.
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

## Role-based login and persona dashboards (approved and built, 2026-12-18)

Everything in this section is behind `ENABLE_PERSONAS` (off by default). With it off, the app is exactly as
above: same 16 pages, same navigation, no login. Status of the work and the baseline: `FULL_CODE/REPORT.md`.

### Visual rules for the persona screens

- Same tokens as above (ink, bg, side, card, line, one rust accent), IBM Plex Sans and Mono, 12 to 28 px scale.
- First pass: flat, 1 px borders. Superseded by the shipped depth and motion described at the top; still no emojis
  or em dashes, and no motion under reduced motion.
- Icons: bundled Phosphor "regular" SVGs (`static/icons/phosphor/`), 16 px, `currentColor`, always next to a
  text label, never alone.
- Linear-style density: 32 px table rows, mono tabular figures, the row's state as a text badge, keyboard
  first (Tab order follows reading order, Enter opens, Esc closes, visible 2 px accent focus ring).
- Notion-style blocks: each dashboard is a vertical stack of titled blocks (heading, one-line purpose, content),
  every block self-contained so it can show its own empty or error state.
- Airbnb-style filters: one row of facet chips with live counts above the list (region, store, channel,
  severity, status); counts reflect the other active filters; one "Clear" link.

### Login page (one shared route)

Stripe-style structure, top to bottom:

1. Header: logo, "Sign in to Feedback Engine", one line on what the product does.
2. Role cards (six, two rows of three): icon, role name, one-line scope ("Your store only", "All five regions").
   Choosing a card preselects the role and focuses the username field; it never grants anything on its own.
3. Sign-in form: username, password, "Sign in". Errors are specific but never say whether the username exists.
   After 5 failed attempts for a username, a 60 s cool-down (logged).
4. Demo accounts panel (for judges): the demo accounts by designation, role and scope, marked "Demo data
   only". With `ENABLE_DEMO_LOGIN=1` each row has a one-click "Sign in" button; otherwise "Use this username"
   fills the username. Passwords are not in git: the seed script sets them from `R5_DEMO_PASSWORD` in a local
   `.env` (see `.env.example`); without one the accounts get random passwords and only one-click works.
5. Footer: "Feedback shown here is unverified customer and staff feedback until a person reviews it."

After sign-in each persona lands on its own dashboard (table below). A first login shows a three-step
Duolingo-style onboarding strip at the top of the landing page ("This is your scope", "This is your queue",
"This is how you act"), one sentence each, with Next and "Skip"; it is not shown again once finished or skipped.
Sign out is in the sidebar footer, with the user's name, role and scope.

### Personas, landing pages and navigation

| Persona | Lands on | Sidebar (only these pages) |
|---|---|---|
| Executive (VP Retail) | Executive overview: five region tiles with trend arrows, critical issues across regions, precision statement, escalation rules (read only) | Executive overview, Regional brief (any region), Emerging issues, Issue taxonomy, Model credibility, Model & evaluation lab |
| Regional Manager (existing) | Regional brief, locked to their region | Regional brief, Issue taxonomy; scoped to their region |
| Store Manager | My store: issues this week, evidence quotes, emerging flags, an action list | My store, Issue taxonomy |
| Function Owner (one of Store Ops, Supply Chain, Merchandising, Digital, HR) | My work queue: issues routed to the function, all regions | My work queue, Reroute requests (own), Issue taxonomy |
| Call-Centre Supervisor | Call-centre desk: call-centre-ticket records, duplicate incident groups | Call-centre desk, Duplicate groups, Issue taxonomy |
| Admin / Data Analyst | Admin console: model health, label corrections, recent activity | Admin console, Users and roles, Audit log, Reroute requests, every existing page except Home and Judge demo |

The existing pages are reused as they are; scoping happens in the data they receive, not in their code.

### Access matrix (enforced in Python before any page receives data)

Every data frame a page receives passes through one policy function, `rbac.scope(frame, user)`, which filters
rows by the user's scope. Pages a role may not open are not registered in its navigation, and `render_page`
checks the policy again, so a typed URL shows the no-permission state, never the data.

| Role | Records and issues it can see | HR-sensitive IT04, IT05 | Allowed actions |
|---|---|---|---|
| Executive | all regions, all stores, all channels | yes | read; download briefs |
| Regional Manager | own region | count only, no text | existing review actions in own region |
| Store Manager | own store | count only, no text | acknowledge, assign (to a designation from `personas.json`, never a personal name), resolve with a note |
| Function Owner | issues whose owner function is theirs, all regions | yes for the HR owner, otherwise not routed to them | change status (open, in progress, resolved), note, request a reroute of a wrong issue tag |
| Call-Centre Supervisor | channel `call_centre_ticket` only, all regions | count only, no text | link duplicates (recorded as "same incident" links, never deleting a record), correct a label |
| Admin / Data Analyst | all | yes | correct labels, decide reroute requests, view the audit log, create users, change roles, deactivate users |

"Count only" means the record is counted in totals, but its text, quotes and store-level detail are withheld,
with the line "HR-sensitive: visible to HR, executives and admins". In every quote any role sees, names and
phone numbers are masked with the existing `pii.mask_pii`.

Every issue view shows its evidence count and source channels, and the label "Unverified feedback" until a
person has reviewed it.

### States (every block)

| State | What the user sees |
|---|---|
| Loading | a one-line skeleton row and "Loading <block>"; no spinner longer than the work |
| Empty | what is empty and why, in one sentence ("No issues for your store this week"), and the next step if any |
| Error | "This block could not load" with the reason in plain words and a Retry button; the rest of the page still works |
| No permission | "You do not have access to this page" with the user's role and scope, and a link to their landing page; logged |
| Session expired | sent back to sign-in with "Your session ended, please sign in again"; the page they wanted opens after sign-in |

### Storage and audit (additive only)

A new SQLite file `personas.sqlite` in the existing git-ignored workspace, next to `review.sqlite`. The existing
review tables are not changed; persona actions on records are written through the existing `ReviewStore` so the
current queues see them.

| New table | Holds | Rollback |
|---|---|---|
| `users` | username, display name, role, scope (region, store, function), scrypt hash and salt, active flag, created and updated time | delete `personas.sqlite` or drop the table; nothing else reads it |
| `sessions` | random token (stored hashed), username, created, last seen, expires (8 h absolute, 30 min idle) | same |
| `work_items` | per issue and scope: status, assignee, note, who and when (append-only, latest row wins) | same |
| `reroute_requests` | record, current tag, proposed tag, reason, requester, decision, decider | same |
| `audit_log` | time, username, role, event (login, login failed, logout, status change, label correction, reroute, duplicate link, role change, rule change), target, details | same |

### Decisions (owner, 2026-12-18) and changes made while building

- HR-sensitive issues for Regional and Store Managers (and every other role outside HR, executives and admins):
  counted, text withheld.
- Demo accounts: one-click sign-in, only when `ENABLE_DEMO_LOGIN=1` is set locally.
- No personal names anywhere: accounts are named by designation, and store work is assigned to designations.
- The Regional Manager gets the existing Regional brief (locked to their region) and the taxonomy, not the other
  operations pages: those pages read chain-wide parts of the view-model that the access layer cannot scope
  without changing their code, which this work does not touch. The Executive likewise gets no Safety review
  queue (it has review actions); critical items are on the Executive overview instead.
- Loading states use Streamlit's own spinners ("Building the weekly view") rather than skeleton rows.
- A session lives in the browser tab: reloading the page signs the person out (Streamlit keeps no cookie).

### Judge account and polish (owner request, 2026-12-18)

One demo account, `judge.demo`, holds every feature: all existing pages (Home and the Judge demo included), all
persona pages, a Judge hub landing page with a card per role, and the twelve-step walk-through. "View as" in the
sidebar or on the hub previews a role with that role's real pages, scope and HR rule, under a banner with "Back
to all access". In the all-access view, scoped persona pages (My store, My work queue, Call-centre desk,
Duplicate groups) show the first demo account of that role and say so. Polish: the sign-in page leads with the
judge card beside the form; role cards and account rows are bordered cards with hover borders; sidebar pages are
grouped under small headings; headers stack and tiles go two-up below 640 px; a 240 ms fade-in on headers and
tiles, off under reduced motion.

## Sign-in redesign (approved and built 2026-12-18, branch `feat/login-redesign`)

Scope: the persona sign-in page only (`ENABLE_PERSONAS=1`). Auth, sessions, role enforcement, routes and
storage stay as they are; with the flag off nothing changes.

### What exists today

- Route `/signin` (also the default page at `/` when signed out), rendered by `personas/ui/login.py` inside the
  persona shell (`personas/ui/shell.py`). Sign-in goes through `PersonaStore.sign_in` / `sign_in_demo`
  (scrypt, 8 h session, 30 min idle, 5 failures then 60 s lock). No password reset exists in the backend.
- Problems confirmed in the code: `st.logo` runs before sign-in, so an empty sidebar shell appears; the role
  cards are buttons that only filter the demo list; the judge card, the form and the demo list compete; the
  demo list repeats the six roles; the "signed out" notice is a one-shot session flag that I will reproduce and
  limit to a real sign-out in the same tab.

### Decisions

- **A. Where the login lives.** Keep `/signin` (no route renamed) and add `/login` as an alias to the same page;
  signed-out visitors at `/` or at any page address see this page with no sidebar or app shell, and after
  sign-in go to the address they asked for if their role may open it, otherwise to their role's landing page
  (Executive overview, Regional brief, My store, My work queue, Call-centre desk, Admin console, Judge hub).
  Sign-out returns here with "You are signed out." shown once. *Why:* additive, keeps every tested address
  working, and a person never lands on a page they cannot use.
- **B. The six roles.** A real radio-card group of all six roles (two columns of three on desktop, one column on
  mobile), directly above the form in the same card; one selected at a time, arrow keys move the selection,
  visible focus ring, selected state shown by a thicker accent border, a Phosphor check icon and the word
  "Selected" for screen readers, not by colour alone. Built on Streamlit's native radio (keyboard and ARIA come
  free) restyled as cards. *Why:* audience-first entry (Shopify, Uber) with Duolingo-style clear choice, and the
  card now changes something the person can see.
- **What a selection changes.** The form header cross-fades to "Signing in as <role>", with a one-line scope in
  the IAM style ("Your store only", "All five regions", "One function across every region", "Call-centre tickets
  only", "Everything, plus users and the audit log", "Your region only"). Function Owner shows its five
  functions as chips (Store Ops, Supply Chain, Merchandising, Digital, HR), HR marked with a lock icon and
  "privacy-restricted". The card is a hint, not a permission: the account's stored role decides the dashboard.
  If they differ, the landing page shows one plain line: "You chose Store Manager; fo.hr is a Function Owner
  account, so this is the Function Owner view." (No check before sign-in, so the page never reveals which
  usernames exist.)
- **C. Judge shortcut and demo accounts.** The judge shortcut becomes one slim secondary bar at the bottom of the
  form card ("Judging? Sign in as the judge: every page and every role", one quiet button). Demo accounts
  appear only for the selected role, inside the form card under a "Demo data only" label, each a single row
  with one-click "Sign in" (or "Use" when one-click is off); the full duplicate list and the tooltips go.
  *Why:* the real form stays primary and judges still reach everything in one click.
- **D. Page order.** First: who this is for and the promise (left). Second: choose your role and sign in (one
  card, right). Third: the role's demo account and the slim judge bar, inside that card, below the button.
  Footer line on unverified feedback stays.

### Layout (desktop 1440 px, 12-column grid, 24 px gutters)

```
| col 1-5: brand panel                       | col 7-12: sign-in card (max 520 px)            |
|  logo mark + "Feedback Engine"            |  "Choose your role"                           |
|  promise: "Store feedback, routed to the  |  [Executive ][Regional Mgr]                   |
|   team that owns it, escalated when it is |  [Store Mgr ][Function Own]                   |
|   a safety risk."                          |  [Call-centre][Admin      ]  (radio cards)    |
|  trust line: "Every action is logged.     |  "Signing in as Store Manager" · scope line   |
|   Each role sees only its scope."         |  Username / Password (show, caps-lock hint)   |
|  three small facts (roles, audit, masking)|  [ Sign in ]  (full width, primary)           |
|                                           |  Demo data only: sm.st-b1hrp   [Sign in]      |
|                                           |  ── Judging? Sign in as the judge  [Open] ──  |
```

Brand panel is vertically centred, the card top-aligned to it; all inner spacing on an 8 px scale (8, 16, 24,
32). Mobile (below 640 px): one column, brand panel shrinks to logo and promise, role cards one per row (radio
list), form follows, judge bar last.

### Interaction states

| State | What the person sees |
|---|---|
| Default | No role preselected; header "Sign in"; scope line "Choose a role to see its scope and demo account"; form usable without choosing a role |
| Role selected | Card shows check and accent border; header cross-fades (opacity and 4 px translate, 180 ms); scope line, chips (Function Owner) and that role's demo account(s) slide in (200 ms height and opacity) |
| Typing | Show/hide password toggle; caps-lock hint under the password field when Caps Lock is on (small browser listener; if Streamlit cannot run it, listed as a gap) |
| Inline validation | Empty username or password: message under that field, fades in (150 ms); nothing sent to the server |
| Loading | Button label "Signing in" with a spinner, button disabled; press state scale 0.98 (120 ms) |
| Error | "That username and password do not match an active account." under the form; never says which part |
| Locked | "Too many attempts. Try again in N seconds." (server lock-out, unchanged) |
| Signed out | "You are signed out." once, only after a real sign-out in this tab |
| Session ended | "Your session ended, please sign in again." after expiry |
| Forgot password | Not built: the backend has no reset. Shown as a gap, with the plain line "Forgot your password? Ask an admin to reset it" instead of a dead link |
| Reduced motion | All transitions off; states still change instantly |

Visual rules: IBM Plex Sans and Mono, Phosphor icons, no emojis, em dashes, Inter or Lucide; shadows and gradients
as described at the top; motion uses transform and opacity only.

### Files

New: `personas/ui/login_v2.py` (page), CSS in `personas/ui/kit.py` (additive block), Playwright tests in
`tests/r5/e2e/test_login_redesign.py`. Minimal wiring: `personas/ui/shell.py` (no logo or sidebar while signed
out, `/login` alias, mismatch note, render the new page). Not touched: `auth.py`, `store.py`, `policy.py`,
`roles.py` (except reading labels), the existing dashboard, the detector and the submission files.

### As built

- Approved by the owner on 2026-12-18. Built as described above; `personas/ui/login.py` stays in the tree
  (unused by the shell) so nothing was removed.
- Role cards: Streamlit's native radio, restyled; the whole card is the click target, arrow keys move the
  choice, the check icon is drawn only on the chosen card, and its caption switches to full ink.
- Loading: while the app runs after "Sign in", the button is disabled and reads "Signing in".
- Caps Lock: a small in-page listener shows "Caps Lock is on" under the password while focus is in it.
- Mismatch: the note "You chose X; user is a Y account, so this is the Y view." appears once on the landing page.
- Forgot password: no reset exists; the page says so ("Password reset is not available in this demo; an admin can create a new account"). Known gap.

### Follow-up: Home first, and the animation on the sign-in page (owner request, 2026-12-18)

- Every sign-in (all six roles and the judge, by form, demo row or judge bar, from any address) opens Home
  first. This replaces decision A's "the page they asked for, else the role's start page". The role's start
  page is one click away: the primary button on Home ("Open my store", "Open my work queue", ...).
- Home for a role (chosen: scope the figures, not hide them): the same animated hero as the public Home, the
  role's designation and scope, buttons only to pages the role may open, and this week's counts (records,
  actionable, high/critical, P1, emerging flags) computed from the same scoped data every persona page uses.
  No feedback text appears on it at all, so HR text cannot. The judge in all-access view keeps the full Home.
- Sidebar: "Start" group with Home at the top for every role. `roles.py` is unchanged; Home is opened in
  the shell for every signed-in role.
- Sign-in page (revised on request: not the same as Home): its own typed headline, "One sign-in. Six roles,
  each in its own lane.", and its own illustration (`personas/ui/lanes.py`): the engine mark with six role
  cards around it; a signal runs out along each lane in turn and lights that role's card and scope, while a
  dashed orbit turns. SVG and CSS only, offline; reduced motion shows every card lit and still; hidden below
  640 px so the form stays near the top. Home is unchanged.

## Page polish (2026-12-19, branch `feat/login-redesign`)

One shared layer, `product/ui/polish.py`, loaded with the theme on every page; no page's content changed.

- Every page title (dashboard `page_header` and persona `header`) sits in the dark band the judge-demo pages use;
  the scope label sits in the band's top right.
- Persona tiles take the dashboard's card shape: same radius, padding, figure size and soft depth.
- Hover: cards and tiles lift 3 px and zoom to 1.015; charts lift 2 px; boxed blocks and expanders darken their border.
- Entrance: header band, then tiles in a 50 ms stagger; charts scale in from 0.985; tables, tab panels and opened
  expanders fade in. Entrances use `backwards` fill so they never hold `transform` and block the hover.
- Phones (640 px and under): rows of tiles and the floating cards under a band become swipeable, snap-scrolling
  carousels; each is a focusable, labelled region ("Key figures") so it scrolls by keyboard. Long badges wrap.
- Reduce Motion: no entrance, no hover lift or zoom, no carousel motion (the carousels still scroll by hand).
