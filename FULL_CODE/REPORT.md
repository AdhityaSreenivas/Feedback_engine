# Role-based login and persona dashboards: working report

Branch `feat/role-personas`, cut from `main` at `ba9caa7`. This branch is not merged into `main` without the
owner's approval. This file lives in `FULL_CODE/` because the submission layout allows only `README.md`,
`submission/`, `FULL_CODE/` and `.gitignore` at the top level.

Status: Step 1 (safety net) done. Step 2 (design, `docs/r5/DESIGN.md`) written and waiting for approval.
Steps 3 to 5 not started.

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

## 3. Steps 3 to 5

Not started. Sections for what was added, files touched (existing versus new), migrations with rollback,
results against this baseline, demo account usernames and an Unverified section will be filled in then.
