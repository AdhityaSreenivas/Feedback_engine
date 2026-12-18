# Role-based login and persona dashboards: working report

Branch `feat/role-personas`, cut from `main` at `ba9caa7`. This branch is not merged into `main` without the
owner's approval. This file lives in `FULL_CODE/` because the submission layout allows only `README.md`,
`submission/`, `FULL_CODE/` and `.gitignore` at the top level.

Status: Steps 1 to 5 done (2026-12-18). The design was approved with three decisions (section 3). The branch
is pushed; it is **not merged into `main`**, which waits for the owner's approval.

## 1. Baseline before any change (`main` at `ba9caa7`, 2026-12-18)

The stack is Python and Streamlit. There is no `package.json`, type-checker or build step, so the baseline
uses the closest equivalents.

| Check | Command (from `FULL_CODE/`) | Result |
|---|---|---|
| Lint | `ruff check src/feedback_engine/r5 detect.py r5_app.py scripts/r5 tests/r5` | All checks passed |
| Format | `ruff format --check` (same paths) | 86 files already formatted |
| Compile (stand-in for type-check) | `python -m compileall -q src detect.py r5_app.py scripts tests` | exit 0 |
| Import (stand-in for build) | import `feedback_engine.r5.product.app` | ok, 16 pages registered |
| Tests | `python -m pytest -q` | 274 passed, 0 failed, 0 skipped (7 min 39 s) |
| Headless launch | `streamlit run r5_app.py --server.headless true` | `/_stcore/health` 200 after about 1 s, no errors in the log |

No type-checker is configured (no mypy or pyright settings); none was added.

### Pre-existing accessibility findings (not fixed)

An axe-core scan (`axe-playwright-python`, Chromium) of Home and Regional brief, desktop 1440x900 and mobile
390x844, on unchanged `main`:

| Rule | Impact | Where | Pages |
|---|---|---|---|
| `color-contrast` | serious | the five sidebar group headings (Start, Operations, Model, Data, Assurance) | desktop Home, desktop Regional brief |
| `color-contrast` | serious | the small note under the Home hero (`.fe-note`) | desktop Home |
| `list`, `listitem` | serious | Streamlit's own sidebar navigation markup (one `ul`, 16 items) | every page, both sizes |

These are listed as pre-existing. The persona work will not make them worse; whether to fix them is the
owner's call.

## 2. Safety net added in Step 1

| File | New or existing | What |
|---|---|---|
| `tests/r5/e2e/conftest.py` | new | Starts the real dashboard on a free port and drives it with Playwright Chromium; skips cleanly when Playwright, Chromium or the organiser data is missing. |
| `tests/r5/e2e/test_regional_manager_smoke.py` | new | Five smoke tests that pin today's Regional Manager flow (below). |
| `pyproject.toml` | existing, additive | New optional extra `e2e` (playwright, axe-playwright-python), not a runtime dependency; `e2e` pytest marker registered. |
| `static/icons/phosphor/` | new | 56 Phosphor "regular" icons (v2.1.1, MIT, licence included), served locally. Not used yet. |
| `REPORT.md` | new | This file. |

Regional Manager smoke tests (`pytest -m e2e`), all on the unchanged app: 5 passed, three runs in a row
(about 23 s each).

1. The Regional brief loads with no error and shows Top issues, P2 emerging store issues, P1 safety items,
   the escalation rule and the precision statement.
2. The region picker lists the five regions and switching region updates the brief without an error.
3. The top issue shows its rank, weekly count, store count, recommended action, or the empty state.
4. The one-page PDF downloads and is a real PDF.
5. The global week selector still drives the brief.

Install for these tests: `pip install -e ".[e2e]"`, then `playwright install chromium`. Run only them with
`pytest -m e2e`; leave them out with `pytest -m "not e2e"`.

## 3. What was added (Step 3)

Everything is behind `ENABLE_PERSONAS`, off by default. With it off the dashboard is the one on `main`: same
16 pages, same navigation, no sign-in (checked in the browser, section 5).

Owner decisions applied: HR-sensitive issues (IT04, IT05) are counted but their text is withheld outside HR,
executives and admins; demo accounts have one-click sign-in when `ENABLE_DEMO_LOGIN=1`; no personal names,
only designations (accounts and store assignments).

| Piece | What it does |
|---|---|
| Sign-in page | One shared page: six role cards, username and password, demo accounts panel (one-click sign-in when enabled), footer saying feedback is unverified. A wrong password and an unknown username get the same message; 5 failures in 10 minutes lock that username for 60 s. |
| Sessions | Random token kept in the browser tab; only its SHA-256 is stored. 8 h absolute, 30 min idle. Sign-out, deactivation and role change end sessions. |
| Passwords | scrypt (n 2^14, r 8, p 1, 16-byte salt), standard library. At least 10 characters. Never stored or logged in plain text. |
| Access layer (`personas/policy.py`) | Every frame a persona page gets is scoped in Python before rendering: executive and admin all, regional manager own region, store manager own store, function owner own function, call-centre supervisor call-centre tickets only. Names and phone numbers masked in every text. Existing pages receive a scoped context, so they show only the scope. |
| Action guard (`personas/store.py`, master audit) | Every action is checked again in the data layer (role, and a store manager's own store); refusals are logged as `no_permission`. SQLite waits up to 15 s for a lock and uses WAL. |
| Page guard (`personas/ui/shell.py`) | Navigation is hidden; the sidebar lists only the role's pages; every page re-checks the role, so a typed address shows "no permission" (logged) and no data. |
| Executive overview | Five region tiles with trend arrows (icon plus words), critical issues grouped by type with evidence and channels, precision statement, escalation rules (read only). |
| My store (Store Manager) | Store tiles, issues this week with evidence quotes and status chips, acknowledge, assign to a designation, resolve with a required note; emerging flags for the store. |
| My work queue (Function Owner) | Region and status chips with counts, work items with evidence count and channels, status change with note, reroute request for a wrongly tagged record. |
| Reroute requests | Function owners see their own; admins approve or reject. Approval is saved as a label correction in the existing review store, beside the model prediction. |
| Call-centre desk, Duplicate groups | Call-centre tickets with label correction; duplicate incident groups that include a call-centre ticket, linked as "same incident" (recorded links, nothing deleted or merged). |
| Admin console, Users and roles, Audit log | Locked-fold model health, review summary, label corrections, recent activity; create users, change role or scope, deactivate; full append-only audit log with event chips and CSV download. Admins also open every existing page except Home and Judge demo, and own the wider-P1 switch (each change logged as a rule change). |
| First sign-in strip | Three short steps (your scope, your page, how you act), Next and Skip, shown once. |
| Judge account (`judge.demo`) | One demo account with every feature, first on the sign-in page. Opens all 16 existing pages (Home and Judge demo included) and all persona pages, lands on a Judge hub, and can start the twelve-step walk-through. "View as" (sidebar, or a card per role on the hub) previews any demo persona: the pages, the data scope and the HR rule become exactly that role's, a banner says so, and "Back to all access" ends it. Each preview is logged as `view_as`; actions taken during a preview are recorded under `judge.demo`. Only created with the demo setting or the seed script. |
| Demo accounts | `scripts/r5/seed_demo_users.py`, or automatically when `ENABLE_DEMO_LOGIN=1`. Scopes come from the store master. Marked demo-only in the database and on screen. |

### Files

Existing files changed (minimal wiring only):

| File | Change |
|---|---|
| `src/feedback_engine/r5/product/app.py` | `main()`: 6 lines at the top hand over to the persona shell when `ENABLE_PERSONAS` is on. Nothing else changed. |
| `pyproject.toml` | Optional `e2e` extra and `e2e` pytest marker (Step 1); persona UI files allowed long lines, like the dashboard UI. |
| `docs/r5/DESIGN.md` | New persona section (Step 2), updated with the decisions and what was built. |

No existing page, route, function, setting, environment variable or database field was renamed or removed
(a test pins the 16 page keys). New files: the `src/feedback_engine/r5/personas/` package (`config`, `roles`,
`auth`, `store`, `policy`, `seed`, `ui/kit`, `ui/login`, `ui/pages`, `ui/shell`), `configs/r5/personas.json`,
`scripts/r5/seed_demo_users.py`, `.env.example`, `static/icons/phosphor/` (56 icons, MIT), tests
`tests/r5/test_personas_core.py`, `tests/r5/test_personas_pages.py`, `tests/r5/e2e/` (4 files), and this report.

### Migrations (new SQLite file `<workspace>/personas.sqlite`, git-ignored)

Each migration is recorded in `schema_migrations` and only creates tables (a test checks no migration drops,
deletes or renames anything). The existing `review.sqlite` is not altered; persona actions that are reviews
(label corrections, duplicate links) are appended through the existing `ReviewStore` API.

| Version | Creates | Rollback |
|---|---|---|
| 1 | `users`, `sessions` | Delete `personas.sqlite` (nothing else reads it), or `DROP TABLE sessions; DROP TABLE users;` |
| 2 | `audit_log` (+ index) | Delete the file, or `DROP TABLE audit_log;` |
| 3 | `work_items`, `reroute_requests` (+ index) | Delete the file, or `DROP TABLE work_items; DROP TABLE reroute_requests;` |

Rows the persona screens add to `review.sqlite` (queues `reroute`, `call_centre`, `admin`, and link verdicts
by the call-centre supervisor) can be removed with `DELETE FROM record_reviews WHERE queue IN ('reroute',
'call_centre', 'admin');` and by reviewer in `link_reviews`; nothing else depends on them.

### Configuration

| Setting | Where | Default |
|---|---|---|
| `ENABLE_PERSONAS` | environment or `FULL_CODE/.env` | off |
| `ENABLE_DEMO_LOGIN` | environment or `FULL_CODE/.env` | off |
| `R5_DEMO_PASSWORD` | environment or `FULL_CODE/.env` (git-ignored) | empty: random passwords, one-click only |
| Session lengths, lock-out, HR-sensitive types, designations, statuses | `configs/r5/personas.json` | as listed there |

No secret is in the code or in git; `.env.example` documents the variables.

## 4. Demo accounts (usernames only; demo data only)

| Username | Designation | Scope |
|---|---|---|
| `judge.demo` | Judge demo (all features) | everything; "View as" previews any role below |
| `vp.retail` | VP Retail | all regions |
| `rm.central` | Regional Manager, Central | region Central |
| `sm.st-b1hrp` | Store Manager, Saffron Hyper Vijay Nagar | store ST-B1HRP |
| `fo.store-ops`, `fo.supply-chain`, `fo.merchandising`, `fo.digital`, `fo.hr` | Function Owner, (function) | that function |
| `cc.supervisor` | Call-Centre Supervisor | call-centre tickets |
| `admin.analyst` | Admin / Data Analyst | all |

The region and store are the first in sorted order in the store master, so they follow the data.

## 5. Verification against the baseline (Step 4)

| Check | Baseline (`main`) | Branch | Note |
|---|---|---|---|
| Lint (ruff check) | all passed | all passed | |
| Format (ruff format --check) | 86 files formatted | 106 files formatted | 20 new files |
| Compile | ok | ok | |
| Import | 16 pages | 16 pages, persona shell imports | |
| Full test suite | 274 passed | **396 passed, 0 failed, 0 skipped** (10 min 39 s, after the master audit) | +25 core, +53 page renders, +42 browser, +2 identical-text |
| Headless launch, flag off | health 200 | health 200 | browser tests start it on a free port |
| Headless launch, flag on | n/a | health 200 | running for the owner on port 8600 |
| Official outputs | | unchanged | no diff in `submission/`, `reference/`, `detect.py`, `experiments/` against `ba9caa7` |

Browser tests (`pytest -m e2e`, Chromium, 42 tests, all pass):

- Flag off: the 5 Regional Manager smoke tests from Step 1 still pass; no sign-in; 16 navigation links; persona
  addresses show nothing.
- Flag on: the sign-in page shows six role cards and ten demo accounts with nothing to navigate to; each of the
  seven demo personas tried lands on its own page and the sidebar lists exactly its pages; typed addresses
  outside the role (store manager to Users and Regional brief, call-centre to My store, function owner to Audit
  log, executive to Users) show "no permission" and no data table; the regional manager's region list holds
  only their region and the PDF downloads; a store manager acknowledges an issue and the status count
  changes; keyboard-only sign-in (Tab, type, Enter) and sign-out; a wrong password gets the generic message;
  the admin sees sign-ins and failures in the audit log; the judge account lands on the hub with all 26 pages,
  "View as Store Manager" leaves exactly that role's two pages with the preview banner, and the audit log shows
  `view_as`.
- axe-core: no serious or critical violation on the sign-in page, the judge hub and five landing pages, at
  1440x900 and 390x844, and the main area never overflows the screen (14 runs). The persona sidebar does not have the
  pre-existing sidebar issues from section 1, because it uses page links without the grouped navigation.

## 6. Unverified and known limits

- **Not tested by a person.** All checks above are automated; nobody has used the persona screens on a real
  screen reader or a phone.
- **Sessions live in the browser tab.** Reloading the page signs the person out (Streamlit keeps no cookie).
  Expiry and idle limits are enforced on the server side for the open tab.
- **Single process, local SQLite.** Fine for a demo; concurrent editing by many people is not tested.
- **One-click demo sign-in** must stay off anywhere but a local demo; it skips the password by design. The judge
  account sees everything, including HR-sensitive text, so it is a demo account only.
- **A preview ends on reload**, with the session. Actions taken while previewing are real (saved under
  `judge.demo`), on demo data.
- **Regional Manager and Executive pages are narrower than the design proposed** (DESIGN.md explains): the
  other operations pages read chain-wide data that the access layer cannot scope without editing them.
- **Function-owner scope** uses the predicted owner function; a mispredicted record goes to the wrong owner
  until a reroute is approved.
- **Store scope** uses the display attribution of each record; records with no attributed store are seen by
  executives, admins, function owners and (for call-centre tickets) the call-centre supervisor only.
- **Customer text is shown verbatim** (after masking), so quotes may contain the customers' own emojis.
- **Pre-existing axe findings** on the flag-off app (section 1) are unchanged and not fixed.
- **The submission zip** in `dist/` does not contain any of this work and was not rebuilt.

## Sign-in redesign (branch `feat/login-redesign`, 2026-12-18)

Cut from `feat/role-personas` at `8040567`. Not merged into `main`. Design and decisions: `docs/r5/DESIGN.md`,
"Sign-in redesign".

### What changed

- New sign-in page: brand panel on the left (logo, promise, trust line); on the right one card with the six
  roles as a radio-card group, a heading that follows the chosen role ("Signing in as ..."), its scope line,
  Function Owner's five functions as chips (HR marked privacy-restricted), the form, the chosen role's demo
  account(s) under "Demo data only", and one slim "Sign in as the judge" bar.
- No sidebar or logo on the sign-in page; `/login` added as a second address for it (`/signin` unchanged).
- "You are signed out." only right after a real sign-out (shown once, within 15 s); "Your session ended" after expiry.
- Inline validation (empty fields are not sent), show/hide password, Caps Lock hint, a disabled "Signing in"
  button while the run is going, server error and lock-out messages unchanged.
- If the chosen card differs from the account's role, the landing page says so in one line. Access is decided
  by the account only, as before.

### Files touched

| File | Change |
|---|---|
| `personas/ui/login_v2.py` | new: the page |
| `personas/ui/shell.py` | wiring only: import the new page; logo only when signed in; `/login` alias; notice via `set_notice`; mismatch line; two session keys cleared on sign-out |
| `tests/r5/e2e/test_login_redesign.py` | new: 17 browser tests |
| `tests/r5/e2e/test_personas_e2e.py` | helpers choose the role card first; sign-in page test rewritten for the new layout |
| `docs/r5/DESIGN.md` | decisions, layout, states, as built |

Not touched: `auth.py`, `store.py`, `policy.py`, `roles.py`, `config.py`, every dashboard page, the detector,
`submission/`. `personas/ui/login.py` is kept, unused.

### Results against the baseline

| Check | Baseline (`8040567`) | After |
|---|---|---|
| ruff check / format | pass / 107 formatted | pass / formatted |
| compile + import | ok, 16 pages | ok, 16 pages |
| New sign-in browser tests | n/a | 17 passed (6 roles land on their page, judge bar, wrong card, Function Owner chips, keyboard radio group, validation, lock-out, signed-out notice once, `/login` and deep link, Caps Lock, show password, axe + layout on desktop and mobile with and without reduced motion) |
| All browser tests | 42 passed | 59 passed (42 existing + 17 new), 0 failed |
| Full suite | 396 passed | 413 passed, 0 failed, 0 skipped |

### Unverified

- Real screen readers (VoiceOver, NVDA) were not run; only axe-core and the ARIA roles were checked.
- Caps Lock is tested with synthetic key events; a real keyboard was not used.
- The "Signing in" button state depends on Streamlit's running indicator; it is not timed in a test.
- Safari and Firefox were not tested; Chromium only.
- Password reset is not built (no backend support); the page says to ask an admin.

## Follow-up: Home first and the sign-in animation (branch `feat/login-redesign`, 2026-12-18)

- Every sign-in opens the animated Home first (all roles and the judge). Home is scoped: figures come from the
  role's scoped data, buttons lead only to the role's pages, no feedback text is shown. The judge's all-access
  Home is the full existing page.
- The sign-in page's brand panel types its headline and runs the Home illustration.

| File | Change |
|---|---|
| `personas/ui/home.py` | new: Home for a signed-in role |
| `personas/ui/login_v2.py` | headline typed, illustration in the brand panel; flag that sends a new sign-in to Home |
| `personas/ui/shell.py` | Home allowed for every role and first in the sidebar; sign-in goes to Home; Home renders scoped |
| `tests/r5/e2e/test_personas_e2e.py` | helpers: sign-in lands on Home, then the start page; no-permission test navigates in-app |
| `tests/r5/e2e/test_login_redesign.py` | 10 new tests: Home first for 7 accounts (with axe), numbers follow the scope, HR Home shows no text |

| Check | Before the follow-up (`78629c0`) | After |
|---|---|---|
| ruff check / format | pass | pass, 110 files formatted |
| Browser tests | 59 passed | 68 passed, 0 failed |
| Full suite | 413 passed | 431 passed, 0 failed, 0 skipped |

Unverified (follow-up): the illustration's motion on real phones and in Safari; the Home numbers were checked
for order (chain > region > store, call-centre below chain), not against hand-counted totals.

## Page polish (2026-12-19)

Every page brought to the judge-demo look through one shared CSS layer; no feature, data or permission changed.
Design notes: DESIGN.md, "Page polish".

| File | Change |
|---|---|
| `product/ui/polish.py` | new: header bands, card shape, hover zoom, staggered entrances, phone carousels, reduced motion |
| `product/ui/theme.py` | loads the layer with the theme; `page_header` uses the band; floating-card row is a labelled region |
| `personas/ui/kit.py` | `header` uses the band; tile row is a labelled region |
| `personas/ui/pages.py` | one tile row is a labelled region |

Checked: all 26 pages screenshotted as the judge on desktop (1440 px) and phone (390 px) before and after. Fixed
on the way: the taxonomy page scrolled sideways on phones (a long badge), and hover lift never applied to cards
(the entrance animation held `transform`). No test was changed.

| Check | Before (`58cc279`) | After |
|---|---|---|
| ruff check / format (r5 scope) | pass | pass, 112 files formatted |
| Full suite | 431 passed | 431 passed (363 + 68 browser), 0 failed |
| Browser tests | 68 passed | 68 passed, 0 failed (first run flagged the phone carousels as not keyboard-reachable; fixed) |

Unverified: Safari and Firefox; touch swiping on a real phone; screen-reader wording of the "Key figures" regions.

## Sign-in fits one laptop screen (2026-12-19, branch `fix/login-fit`)

The sign-in page had 48 px of padding above it and grew to about 1,020 px, so it scrolled on every Mac. Now, on
screens wider than 900 px, the page is centred vertically and needs no scroll. Nothing was removed.

- Padding trimmed and the two panels centred in the window; the illustration shrinks on short windows.
- Role cards, heading, form and judge bar spaced more tightly; Username and Password sit side by side.
- A role with several demo accounts (Function Owner: five) lists them in a two-column grid of short rows
  (function name and username; the full designation is in the tooltip).
- The footer note moved under the illustration.

Measured in Chromium at browser-window sizes for MacBook screens with the menu bar and browser toolbar taken off:

| Window | No role | Function Owner | Store Manager |
|---|---|---|---|
| 1440 x 790 (13-inch, 1440 x 900 screen) | fits | fits | fits |
| 1470 x 846 (13-inch Air, 1470 x 956 screen) | fits | fits | fits |
| 1280 x 800 | fits | fits | fits |
| 1280 x 690 (1280 x 800 screen, with toolbar) | fits | scrolls 86 px | fits |

New test: `test_signin_fits_a_laptop_screen_without_scrolling_and_is_centred` (3 window sizes). Phones (900 px
and under) keep the stacked layout and scroll as before. Unverified: Safari's toolbar height; zoom other than 100%.
