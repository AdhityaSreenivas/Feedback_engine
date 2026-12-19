# Feedback Engine: RT-05 Voice of Store

**Turn store chatter into a weekly action list.** Feedback Engine reads noisy, multilingual store feedback
(app reviews, online reviews, call-centre tickets and staff shift notes, in English, Hinglish and
transliterated Indian languages), labels every record, routes it to the team that owns it, escalates safety
risks, writes a one-page brief per region, and flags a problem at one store before it spreads.
Team ZE26R13's submission for **ZENITH'26 RT-05 (R5): Voice of Store**.

`python 3.11` · `pandas` · `scikit-learn` · `scipy` · `streamlit` · `offline: no network, no downloaded model, no GPU`

![Home page of the Feedback Engine dashboard](FULL_CODE/docs/r5/screenshots/home.png)

## At a glance

| | |
|---|---|
| **Input** | 39,769 feedback records, 4 channels, 60 stores, 5 regions, 26 weeks (organiser data, not in git) |
| **Classify** | Issue type (33 classes), severity and actionable for every record: TF-IDF + linear ensemble, taxonomy severity floors |
| **Detect** | A causal weekly detector flags a store-level issue that is starting (at most 3 flags a week, 2+ evidence records each) |
| **Act** | Owner team and P1/P2/P3 escalation for every issue; one-page PDF brief per region; P1 safety review queue |
| **Use** | Dashboard with role-based sign-in: Executive, Regional Manager, Store Manager, Function Owner, Call-Centre Supervisor, Admin, plus one judge account that sees everything |
| **Results** | Classification 0.942 on locked weeks (estimated; organiser baseline 0.581 on the same rows) · public `evaluate.py` primary 0.800 (verified, in-sample) · public incident flagged one week before the naive rule (verified) · hidden-split score unknown |

### For evaluators: verify in 5 minutes

With the organiser CSVs in `data/` and the install below, one command re-checks every graded claim and prints
PASS or FAIL per line (about 75 seconds on the development Mac; it writes nothing to the repository):

```bash
.venv/bin/python FULL_CODE/scripts/r5/verify_all.py --data data
```

Expected output (run on 2026-12-19):

```
PASS  predictions: 39769 rows for 39769 feedback records
PASS  submission files: schemas valid; 66 flags; detector_cmd.txt runs FULL_CODE/detect.py
PASS  evidence rule: 66 of 66 flags pass checks a-d
PASS  flag cap: at most 3 flags a week (limit 3)
PASS  organiser evaluate.py (public labels, in-sample): PRIMARY SCORE (0..1, higher is better): 0.8000
PASS  locked fold reproduced: classification 0.9422 (saved 0.9422)
PASS  detector command reproduces flags: weeks 2026-04-06, 2026-06-29, 2026-09-21 match the submitted file
PASS  Sunday cut-off: week 2026-06-29: 500 records after Sunday added, flags unchanged
```

The evaluator line is **in-sample** (the model learned from those labels). The out-of-sample figure is the locked
fold; the hidden-split score is unknown. Full tests: `cd FULL_CODE && ../.venv/bin/python -m pytest -q`.

**Known limitations (also in section 10).** Exact critical-severity recall is 3 of 8 on the locked fold;
the hidden-split score and precision are unknown; there is no runtime language tagger; seasonality is handled
only through footfall and each store's history; two display-side items from an independent review (replay-page
causality, source of per-language tags) were not changed before the deadline. The detector's mean incident score
on fresh synthetic seed sets ranges 0.37 to 0.51 (naive rule 0.333).

### Try it in two minutes

```bash
python3.11 -m venv .venv && .venv/bin/pip install -e "FULL_CODE[dev,dashboard]"
# put the six organiser CSVs in data/ (see "Data placement" below), then:
ENABLE_PERSONAS=1 ENABLE_DEMO_LOGIN=1 .venv/bin/streamlit run FULL_CODE/r5_app.py
```

On the sign-in page pick **Sign in as the judge** (every page) or choose a role and its demo account. Without
`ENABLE_PERSONAS` the dashboard opens directly with no sign-in.

| Sign-in | Operational overview |
|---|---|
| ![Sign-in page with six role cards](FULL_CODE/docs/r5/screenshots/signin.png) | ![Operational overview with filters, figures and weekly charts](FULL_CODE/docs/r5/screenshots/overview.png) |

## How it works

```
 data/feedback.csv ─┐
 issue_taxonomy.csv ├─► io + weeks ──► features (TF-IDF word + char)
 store_master.csv   │   (calendar      │
 week_calendar.csv ─┘    weeks)        ▼
                                  classifier heads ─────────────► submission/R5_predictions.csv
                                  issue · severity (+ taxonomy        (every record: issue type,
                                  floors) · actionable                 severity, actionable)
                                       │
                                       ▼
 FULL_CODE/detect.py ──► weekly causal detector (only data up to each week's Sunday)
   --as-of WEEK          store × issue counts vs footfall-adjusted expectation, ramp,
                         evidence gate (≥2 records), min score, ≤3 flags ─► submission/R5_emerging_flags.csv
                                       │
                                       ▼
                         routing + escalation (owner team and P1/P2/P3 from the taxonomy)
                                       │
               ┌───────────────────────┼─────────────────────────┐
               ▼                       ▼                         ▼
     one-page PDF brief per     Streamlit dashboard          incident association
     region (top 5, quotes,     (role-based sign-in,         (same incident across
     stores, trend arrows)      P1 safety queue, lab)        channels; no row removed)
```

Scoring is the organiser's untouched `FULL_CODE/reference/r5_pack/evaluate.py`
(`0.6 × classification + 0.4 × lead time`).

> **Status: all six build phases are complete. Team ZE26R13.** The classifier, the weekly
> emerging-issue detector, the five one-page regional briefs, the RT-05 dashboard and the incident
> association are built and tested. The three graded files are in `submission/`. The submission zip is
> built locally from a fresh clone and rehearsed offline; it has **not** been uploaded. Section 9 says, for
> every number, whether it is verified, estimated or unknown. The full report is
> [FULL_CODE/docs/r5/PROJECT_REPORT.md](FULL_CODE/docs/r5/PROJECT_REPORT.md).
>
> **RT-05 code versus legacy code.** The RT-05 system is the `r5` package
> (`FULL_CODE/src/feedback_engine/r5/`), `FULL_CODE/detect.py`, `FULL_CODE/r5_app.py`, `FULL_CODE/scripts/r5/`,
> `FULL_CODE/tests/r5/` and `FULL_CODE/docs/r5/`. Everything else under `FULL_CODE/` (other modules,
> `configs/*.yaml`, the top-level tests and the other documents) is the earlier **pre-R5** system, built
> before the organiser data existed. It is kept for history and marked legacy. The RT-05 submission does
> not depend on it, except that the dashboard reuses its safety word list as a second opinion.

## For reviewers (human and AI)

Each RT-05 deliverable, where it lives, and one command to check it. Commands run from the repository root
after the setup in section 6, with the organiser CSVs in `data/`.

| Deliverable | Where it lives | Check it |
|---|---|---|
| Classifier (issue type, severity, actionable for every record) | `FULL_CODE/src/feedback_engine/r5/heads.py`, `features.py`; output `submission/R5_predictions.csv` | `cd FULL_CODE && ../.venv/bin/python -m pytest -q tests/r5/test_submission_predictions.py tests/r5/test_classifier_heads.py` |
| Weekly emerging-issue detector (causal, at least 2 evidence records, score at least 4.0, at most 3 flags a week) | `FULL_CODE/detect.py`, `FULL_CODE/src/feedback_engine/r5/detector/`; output `submission/R5_emerging_flags.csv`; command `submission/detector_cmd.txt` | `.venv/bin/python FULL_CODE/detect.py --feedback data/feedback.csv --as-of 2026-07-13 --out week.csv` |
| Score from `evaluate.py` | `FULL_CODE/reference/r5_pack/evaluate.py` (organiser file, untouched) | the evaluator command in section 7 |
| Precision statement | Printed by `evaluate.py`; our out-of-fold version in `FULL_CODE/experiments/r5/phase2/locked_fold.json`, shown on every brief | section 9 |
| Routing and escalation rule (owner and severity for every issue) | Owners and floors from `issue_taxonomy.csv` (`r5/taxonomy.py`); rule in `r5/product/view_model.py` (`escalation_rule`) | `cd FULL_CODE && ../.venv/bin/python -m pytest -q tests/r5/test_product.py` |
| Weekly one-page brief per region (top 5, quotes, stores, trend) | `r5/product/view_model.py`, `pdf.py`; samples in `FULL_CODE/docs/r5/sample_briefs/` | `.venv/bin/python FULL_CODE/scripts/r5/make_briefs.py --as-of 2026-09-21 --out FULL_CODE/outputs/r5/briefs` |
| Stretch: records that look like the same incident on several channels are linked and shown as one card (no row is deleted) | `r5/product/association.py`; dashboard page Incident Explorer | `cd FULL_CODE && ../.venv/bin/python -m pytest -q tests/r5/test_product.py -k association` |
| Dashboard | `FULL_CODE/r5_app.py`, `r5/product/app.py` | `.venv/bin/streamlit run FULL_CODE/r5_app.py --server.headless true --server.port 8599` |
| No future data, disguised-data run | `r5/weeks.py`, detector step 1 | `cd FULL_CODE && ../.venv/bin/python -m pytest -q tests/r5/test_detector_core.py tests/r5/test_detector_cli.py` |
| On-site changes without code edits | `FULL_CODE/configs/r5/detector.json`, `product.json`, the taxonomy and store CSVs; [on-site playbook](FULL_CODE/docs/r5/ONSITE_PLAYBOOK.md) | `cd FULL_CODE && ../.venv/bin/python -m pytest -q tests/r5/test_onsite_drills.py` |
| Final audit measurements (baseline on the same folds, P1 queue, out-of-time evidence, minimum score, new-category labels) | `FULL_CODE/scripts/r5/audit_final.py`, `audit_min_score.py`; results in `FULL_CODE/experiments/r5/audit/` | `.venv/bin/python FULL_CODE/scripts/r5/audit_final.py classifier` |
| Code quality | RT-05 code is ruff-clean (lint and format, settings in `FULL_CODE/pyproject.toml`); public functions are typed and documented | `cd FULL_CODE && ../.venv/bin/ruff check src/feedback_engine/r5 detect.py r5_app.py scripts/r5 tests/r5` |

---

## 1. The problem

A retail chain of 60 stores in five regions receives about 40,000 feedback records over 26 weeks, in
English, Hinglish and other transliterated Indian languages. Most of it is routine. A few records point
to real operational problems (a broken freezer, a mislabelled allergen, pests) that need the right team
quickly. RT-05 asks for four things:

1. **Classify** every record: issue type (33 classes from the organiser taxonomy), severity
   (low/medium/high/critical) and whether it is actionable.
2. **Detect emerging issues** each week: a small but sharply rising problem at one store, flagged early,
   causally (using only feedback up to that week's Sunday) and backed by at least two pieces of evidence.
3. **Route and brief**: every issue goes to an owner function with a severity, under a stated escalation
   rule. Each region gets a one-page weekly brief with its top five issues, verbatim quotes, affected
   stores and trend arrows.
4. **Be honest about precision**: state what share of escalated records are truly actionable.

The official score is `0.6 × classification + 0.4 × lead time`, computed by the organiser's `evaluate.py`.
It is 20% of judging; the rest covers problem framing, technical soundness, usability, responsibility
and the demo.

## 2. Our approach (overview)

| Stage | What it does | Status |
|---|---|---|
| Data contracts | Reads all five organiser files from the `--feedback` folder only; naive timestamps; calendar-derived weeks | **Built** (`FULL_CODE/src/feedback_engine/r5/io.py`, `weeks.py`) |
| Taxonomy | Owners, severity floors and operational types read only from `issue_taxonomy.csv` | **Built** (`r5/taxonomy.py`) |
| Store attribution | Two functions: an exact copy of the evaluator's evidence rule, and a cautious word-boundary version for display | **Built** (`r5/attribution.py`) |
| Submission validators | Check predictions, flags and the detector command exactly as the evaluator does, plus stricter checks | **Built** (`r5/submission.py`) |
| Classifier | TF-IDF features; issue ensemble (LR + calibrated SVM + Complement NB); severity model + taxonomy floors; actionable rules + specificity model | **Built** (`r5/features.py`, `heads.py`; [model card](FULL_CODE/docs/r5/MODEL_CARD.md)) |
| Weekly detector | Footfall-adjusted expected counts shrunk to each store's history, a ramp term, soft chain-wide context, evidence gating, a minimum score, at most 3 flags a week | **Built** (`r5/detector/`, `FULL_CODE/detect.py`) |
| Briefs and dashboard | One weekly view-model feeds five one-page regional PDFs and a Streamlit dashboard (16 analysis pages, plus 10 role pages when sign-in is on); P1 safety queue with the deterministic safety lexicon as a second opinion | **Built** (`r5/product/`, `FULL_CODE/r5_app.py`; [sample briefs](FULL_CODE/docs/r5/sample_briefs/)) |
| Incident association | Links records that look like the same incident (exact repeat, probable cross-channel copy, possible same incident) into cards; never removes a row | **Built** (`r5/product/association.py`) |
| Packaging | Builds `ZE26R13_RT05.zip` from a fresh clone and rehearses it offline with the untouched evaluator | **Built** (`FULL_CODE/scripts/r5/make_zip.sh`, `rehearse_zip.py`) |

The full design, with its reasoning, is in
[FULL_CODE/docs/r5/RT05_AUDIT_AND_BUILD_PLAN.md](FULL_CODE/docs/r5/RT05_AUDIT_AND_BUILD_PLAN.md).

## 3. Project status

| Phase | Scope | Status |
|---|---|---|
| 0. Ground truth | Organiser reference copies with SHA-256 manifest, data audit, baseline reproduction, plan | Done |
| 1. Layout and contracts | `FULL_CODE/` layout, data loader, taxonomy, store attribution, submission validators | Done |
| 2. Classification | Chronological validation harness, classifier heads, `R5_predictions.csv` | Done |
| 3. Detector | Weekly causal detector, injection bench, `FULL_CODE/detect.py`, `R5_emerging_flags.csv` | Done |
| 4. Product | Regional briefs, dashboard pages, safety review queue, incident association | Done |
| 5. Package | README accuracy review (every command re-run from a fresh clone), zip from a fresh clone, offline zip rehearsal, demo script, judge Q&A | Done |
| 6. On-site | Settings files for the detector and briefs; six config-only drills with tests; on-site playbook | Done |
| 7. Multi-user | Role-based sign-in, six persona dashboards and a judge demo account, behind `ENABLE_PERSONAS` (off by default) | Done, in `main`; see `FULL_CODE/REPORT.md` |
| 8. Hosting (branch `deploy/render-prep`) | Shared PostgreSQL for users, statuses, reviews and the audit log (SQLite stays the local default); private data download checked by SHA-256; view-only demo; free Render Blueprint | Ready; steps in [FULL_CODE/docs/r5/DEPLOY_CHECKLIST.md](FULL_CODE/docs/r5/DEPLOY_CHECKLIST.md) |

## 4. Tech stack

- Python 3.11 (`requires-python >= 3.11`; verified with 3.11.18)
- R5 runtime code: **pandas, numpy, scipy and scikit-learn only**; the detector runs offline in about
  11 seconds a week (15 at most) on the development Mac; runtime is machine-dependent
- Classifier: scikit-learn (TF-IDF, logistic regression, LinearSVC, Complement NB); detector tail
  probabilities: scipy
- Pre-R5 system (kept in `FULL_CODE/`): polars, duckdb, pydantic, LightGBM, ReportLab PDFs, Streamlit
- Dashboard: Streamlit 1.68, Altair charts, IBM Plex type and Phosphor icons; role-based sign-in with salted
  password hashes and server-side sessions
- Storage: SQLite (users, sessions, statuses, reviews, audit log) in a local workspace folder; PostgreSQL when
  hosted (`DATABASE_URL`, psycopg 3)
- Tests: pytest, Playwright browser tests with an axe accessibility scan; CI: GitHub Actions (`.github/workflows/ci.yml`)

## 5. Repository layout

```
.
├── README.md            this file
├── .gitignore           ignores data/, models/, .env, .venv/, node_modules/ (never submission/*.csv)
├── .github/             CI workflow (development only; left out of the submission zip)
├── data/                NOT committed: put the organiser CSVs here
├── dist/                NOT committed: the built submission zip
├── submission/          graded files: R5_predictions.csv, R5_emerging_flags.csv, detector_cmd.txt
└── FULL_CODE/
    ├── src/feedback_engine/r5/   RT-05 code: io, weeks, taxonomy, attribution, submission, features, heads,
    │                             experiment, settings; detector/, product/ (briefs, dashboard, association), bench/
    ├── src/feedback_engine/...   legacy pre-R5 modules (ingestion, models, routing, policy, dashboard, ...)
    ├── detect.py                 the detector command (submission/detector_cmd.txt runs it)
    ├── r5_app.py                 the RT-05 dashboard
    ├── tests/r5/                 R5 tests (evaluator parity, disguised copy, validators, detector, product)
    ├── tests/                    legacy pre-R5 test suite (still run in CI)
    ├── reference/r5_pack/        untouched organiser evaluate.py, baseline.py, README, SHA256SUMS.txt
    ├── scripts/r5/               audit, baseline, classifier, detector bench, flags, briefs, zip build and rehearsal
    ├── experiments/r5/           committed results: phase0/ (audit, baseline), phase2/ (classifier folds),
    │                             phase3/ (detector bench, EX-1 diagnostic, public score), phase4/ (association checks),
    │                             audit/ (final audit: baseline on the same folds, P1 queue, out-of-time evidence,
    │                             min_score bench, new-category label counts)
    ├── configs/r5/               detector.json and product.json: settings to change on site without code edits
    ├── docs/r5/                  project report, build plan, model card, demo script, judge Q&A, on-site playbook,
    │                             sample briefs
    ├── deploy/                   Render Blueprint (render.yaml) and the hosting guide
    ├── requirements-render.txt   pinned packages for the hosted dashboard
    ├── docs/                     legacy pre-R5 documents (each marked as legacy)
    ├── AGENTS.md                 repository map for AI agents and automated reviewers
    └── README.md                 documentation of the legacy pre-R5 system
```

## 6. Setup

From the repository root (macOS or Linux):

```bash
python3.11 -m venv .venv
```

```bash
.venv/bin/python -m pip install -e "FULL_CODE[dev,dashboard]"   # or exact versions: -r FULL_CODE/requirements.txt
```

The virtual environment lives at the repository root; `FULL_CODE/Makefile` and
`FULL_CODE/scripts/setup_dev.sh` expect it at `../.venv`. The install step is the only one that uses the
network.

**Models: nothing to download.** Every model is trained at run time with scikit-learn from
`feedback_labels_train.csv` in the data folder. No model file is committed and no pretrained or embedding
model is used. The detector needs only pandas, numpy, scipy and scikit-learn in the Python that runs it; it
adds `FULL_CODE/src` to its own import path, so it does not need the editable install.

### Data placement

Copy the six organiser CSVs **directly** into the root `data/` folder (it is git-ignored):

```
data/feedback.csv
data/feedback_labels_train.csv
data/store_master.csv
data/issue_taxonomy.csv
data/week_calendar.csv
data/emerging_incidents_train.csv
```

The R5 loader reads every file from the folder that contains the feedback file, and from nowhere else.
It never reads `emerging_incidents_train.csv`, which is used only for local scoring. Tests that need the
real data skip cleanly when `data/` is empty; set `R5_DATA_DIR` to use another folder.

## 7. Commands

Every command in this section was re-run from a fresh clone, after the setup above, on 2026-12-18 (see
section 9). Run the commands in this first group from `FULL_CODE/`.

Full test suite:

```bash
../.venv/bin/python -m pytest -q
```

R5 tests only (evaluator parity, validators, disguised copy):

```bash
../.venv/bin/python -m pytest -q tests/r5
```

Data integrity audit (the output folder must exist first):

```bash
mkdir -p outputs/r5 && ../.venv/bin/python scripts/r5/phase0_data_audit.py --data ../data --out outputs/r5/data_audit.json
```

Reproduce the organiser baseline score. Point the first argument at the organiser pack folder. The pack
is copied to a temporary folder and never modified.

```bash
PYTHON="$PWD/../.venv/bin/python" scripts/r5/reproduce_baseline.sh <path-to-organiser-pack> outputs/r5/baseline
```

Classifier: re-run selection on the development folds (about 3 minutes), then retrain on all public
labels and rewrite `../submission/R5_predictions.csv` (about 15 seconds):

```bash
../.venv/bin/python scripts/r5/phase2_classifier.py dev
```

```bash
../.venv/bin/python scripts/r5/phase2_classifier.py final
```

### RT-05 dashboard and regional briefs

Run these from the repository root. The dashboard reads `data/` (or `R5_DATA_DIR`) and the files in
`submission/`; open http://localhost:8599. It works offline. Pages, grouped in the sidebar:

- **Start:** Home (typed headline with a looping illustration of records being routed, a moving row of proof
  numbers, how it works, routing rules, trust model) and the **Guided judge demo** (12 numbered steps with Previous / Next / Reset / Exit; see
  [JUDGE_DEMO_GUIDE.md](FULL_CODE/docs/r5/JUDGE_DEMO_GUIDE.md)).
- **Operations:** Operational overview (chip filters with live counts; weekly volume and risk charts, a 3D risk
  skyline of the high/critical share by region and week, severity and channel donuts; every value from the data), Regional brief (with a one-page PDF),
  Emerging issues (why each flag was raised), Safety review queue, Team action queues, Incident explorer,
  Store network. Human decisions on records and links are saved in SQLite next to the prediction, which is never
  overwritten.
- **Model:** Classify a record, Model & evaluation lab, Model credibility (six dimensions, each Measured,
  Estimated or Unknown; no single score), As-of replay (reruns the detector for a week, optionally on a file cut
  at that Sunday), and **Issue taxonomy**: what every code means (IT01-IT30 issue types, NI01-NI03 non-issues),
  with owner team, severity floor and its reason, examples, and label and prediction counts, read from the
  organiser's `issue_taxonomy.csv`. A "What do IT / NI codes mean?" button links to it from Home, Overview and
  Model lab.
- **Data:** Custom dataset lab: upload CSVs or a ZIP, map columns, validate (Passed / Warning / Failed), then
  predict-only or train & evaluate on a leak-free time split, in an isolated, gitignored workspace (see
  [CUSTOM_DATASET_GUIDE.md](FULL_CODE/docs/r5/CUSTOM_DATASET_GUIDE.md)).
- **Assurance:** Requirement coverage (each RT-05 requirement with its feature, page, code, tests and status;
  generated document: [REQUIREMENT_TRACEABILITY.md](FULL_CODE/docs/r5/REQUIREMENT_TRACEABILITY.md)).

Optional **wider P1 rule** (sidebar toggle, or `p1_escalate_all_high` in `FULL_CODE/configs/r5/product.json`;
off by default): every predicted high-severity record also goes to P1. It changes the dashboard only, never the
submission files, `detect.py` or the default briefs. Its trade-off, measured on development folds, is in
[JUDGE_DEMO_EXPERIMENTS.md](FULL_CODE/docs/r5/JUDGE_DEMO_EXPERIMENTS.md).

The interface is branded **Feedback Engine**; "RT-05 (Voice of Store)" remains the challenge title. It uses IBM
Plex Sans and Mono, bundled in `FULL_CODE/static/fonts/` under the SIL Open Font License, so the dashboard
needs no network. Motion is CSS only and switches off under the operating system's Reduce Motion setting.
Design notes (tokens, type, charts, motion): [DESIGN.md](FULL_CODE/docs/r5/DESIGN.md). Lab workspaces are stored in
`.r5_workspace/` at the repository root, or in `R5_WORKSPACE_DIR` if set.

```bash
.venv/bin/streamlit run FULL_CODE/r5_app.py --server.headless true --server.port 8599
```

The five regional briefs for one week (each must be exactly one page, or the script exits non-zero):

```bash
.venv/bin/python FULL_CODE/scripts/r5/make_briefs.py --as-of 2026-09-21 --out FULL_CODE/outputs/r5/briefs
```

**Escalation rule.** It is shown on every brief and in the dashboard.
- **P1 safety review:** any record predicted in a type whose taxonomy severity floor is high or above
  (with severity at least high), or any record predicted critical. One record is enough, and it stays
  Unverified until a person confirms it. The "same day" review target is our configurable
  recommendation, not an organiser SLA.
- **P2 emerging store issue:** a detector flag, routed to the owner function.
- **P3 weekly operational:** the regional top 5.

**Incident association (linking, not deletion).** This is the stretch goal "one incident shown once". It
is done by linking records, not by deleting them, and it is not complete deduplication: links are
estimates (probable or possible), and every record stays in predictions, flags, evidence and counts.
- **What it does:** it links records that look like the same incident, within the as-of week and the 7
  days before it. It reads no data after the as-of Sunday.
- **The five states:**
  - `EXACT_TEXT_REPEAT`
  - `PROBABLE_CROSS_CHANNEL_COPY`: same store and issue, another channel, within 3 days, high text
    similarity
  - `POSSIBLE_SAME_INCIDENT`
  - `INDEPENDENT_LOOKING`
  - `UNRESOLVED` (no attributable store)
- **Incident cards:** the Incident Explorer page shows each group as one card listing every underlying
  feedback id, labelled probable or possible, never confirmed.
- **Nothing is removed:** it is a separate link table. Predictions, flags and evidence lists keep every
  row.

**Regional top 5.**
- **Rate:** actionable records per 1,000 weekly footfall of the region's stores.
- **Ranking:** by rate × mean severity weight (low 1, medium 2, high 4, critical 8). Ties go to more P1
  records, then more affected stores, then the lower issue id.
- **Trend:** compares this week's rate with last week's. "UP" or "DOWN" means a change of more than
  20%, and "NEW" means the issue had no records last week.

Pre-R5 dashboard on synthetic demo data (generate the demo first, then open http://localhost:8599):

```bash
make demo
```

```bash
../.venv/bin/streamlit run src/feedback_engine/dashboard/app.py --server.headless true --server.port 8599
```

### Role-based sign-in and persona dashboards (optional)

Off by default: with `ENABLE_PERSONAS` unset the dashboard above is unchanged and has no sign-in. To run the
multi-user version (from the repository root):

```bash
ENABLE_PERSONAS=1 ENABLE_DEMO_LOGIN=1 .venv/bin/streamlit run FULL_CODE/r5_app.py --server.headless true --server.port 8600
```

- **Roles:** Executive (VP Retail), Regional Manager, Store Manager, Function Owner (Store Ops, Supply Chain,
  Merchandising, Digital, HR), Call-Centre Supervisor and Admin / Data Analyst. Each sees only its scope; the
  data is filtered in Python before a page receives it, actions are checked again in the data layer, and a
  page outside the role shows "no permission" (logged). HR-sensitive issues (IT04, IT05) are counted for every
  role but their text is shown only to HR, executives and admins; names and phone numbers are masked.
- **Demo accounts (demo data only), one click each when `ENABLE_DEMO_LOGIN=1`:** `judge.demo` (every page and
  every feature, with "View as" any role), `vp.retail`, `rm.<region>`, `sm.<store>`, `fo.store-ops`,
  `fo.supply-chain`, `fo.merchandising`, `fo.digital`, `fo.hr`, `cc.supervisor`, `admin.analyst`. Usernames
  follow the store master; `FULL_CODE/scripts/r5/seed_demo_users.py` creates them and prints the usernames.
  With `R5_DEMO_PASSWORD` set (in the environment or `FULL_CODE/.env`, which is git-ignored) they can also
  sign in with that password; otherwise their passwords are random. Keep `ENABLE_DEMO_LOGIN` off anywhere
  but a local demo.
- **Storage:** passwords (scrypt), sessions (8 h, 30 min idle), work items, reroute requests and an
  append-only audit log live in `personas.sqlite` in the workspace folder (`R5_WORKSPACE_DIR`, default
  `.r5_workspace/`, git-ignored). Reloading the browser signs the person out. Settings are in
  `FULL_CODE/.env.example` and `FULL_CODE/configs/r5/personas.json`.

### Detector command

`submission/detector_cmd.txt` holds the organiser-shaped command. Run it from the repository root (the
organiser placeholders are `{feedback}`, `{asof}` and `{out}`):

```bash
.venv/bin/python FULL_CODE/detect.py --feedback data/feedback.csv --as-of 2026-07-13 --out week.csv
```

It writes the flags for the Monday–Sunday week containing `--as-of`. It uses only feedback created up to
that Sunday, reads every file from the folder of `--feedback`, trains its classifier at run time from
`feedback_labels_train.csv` in that folder, needs no network and no install step, and logs its runtime.
Its settings (flag budget, evidence threshold and the rest) are in `FULL_CODE/configs/r5/detector.json`;
the brief settings (top-N, quotes, trend thresholds) are in `FULL_CODE/configs/r5/product.json`. Both equal
the code defaults; the [on-site playbook](FULL_CODE/docs/r5/ONSITE_PLAYBOOK.md) says when to change them.

Rebuild `submission/R5_emerging_flags.csv` by running that exact command once per calendar week (about
5 minutes), then score everything with the untouched organiser evaluator:

```bash
.venv/bin/python FULL_CODE/scripts/r5/make_flags.py
```

```bash
.venv/bin/python FULL_CODE/reference/r5_pack/evaluate.py --submission submission/R5_predictions.csv --truth data/feedback_labels_train.csv --flags submission/R5_emerging_flags.csv --incidents data/emerging_incidents_train.csv --feedback data/feedback.csv --stores data/store_master.csv
```

Detector bench (injected incidents; tuning seeds about 15 minutes, held-out seeds about 5 minutes and
refused once their result exists), run from `FULL_CODE/`:

```bash
../.venv/bin/python scripts/r5/phase3_bench.py tune
```

Novel-text bench (Phase 3.1; the held-out step refuses to run again once its result exists):

```bash
../.venv/bin/python scripts/r5/phase3_bench.py tune2
```

### Building the submission zip

From the repository root, with our zip name `ZE26R13_RT05`. The script
clones the repository into a temporary folder, checks out `main` (or the ref given as the second
argument) and zips only the tracked `README.md`, `.gitignore`, `submission/` and `FULL_CODE/`, so `.git/`,
`.github/`, `data/` and `.venv/` stay out. It writes `dist/ZE26R13_RT05.zip` and uploads nothing.

```bash
bash FULL_CODE/scripts/r5/make_zip.sh ZE26R13_RT05
```

Rehearse the organisers' check on that zip (about 6 minutes). It unzips into a temporary folder, copies
the CSVs from `data/` into the unzipped `data/`, runs the one line of `submission/detector_cmd.txt` from
the unzipped top folder for every calendar week with the network blocked, checks the rebuilt flags equal
the submitted file, and runs the untouched `evaluate.py`. The report is written next to the zip.

```bash
.venv/bin/python FULL_CODE/scripts/r5/rehearse_zip.py dist/ZE26R13_RT05.zip --data data
```

### Demo

Start the dashboard command above and click **Start the judge demo** on Home: the guided mode walks through 12
steps in 8 to 10 minutes and sets the right week (2026-05-11, EX-1's flag week) for each. The click-by-click
script, with what to say at each step and where each deliverable is proven, is
[FULL_CODE/docs/r5/JUDGE_DEMO_GUIDE.md](FULL_CODE/docs/r5/JUDGE_DEMO_GUIDE.md). The earlier page-by-page
walk-through is [FULL_CODE/docs/r5/DEMO_SCRIPT.md](FULL_CODE/docs/r5/DEMO_SCRIPT.md). Answers to
likely judge questions are in [FULL_CODE/docs/r5/JUDGE_QA.md](FULL_CODE/docs/r5/JUDGE_QA.md).

## 8. Evaluation methodology

- **Official scorer, untouched.** `FULL_CODE/reference/r5_pack/evaluate.py` and `baseline/baseline.py`
  are byte-identical copies of the organiser files. We never edit them; our code and tests only import
  them read-only. To check them, run `shasum -a 256 -c SHA256SUMS.txt` in `FULL_CODE/reference/r5_pack/`:
  `evaluate.py` and `baseline/baseline.py` report OK. The data files in the manifest live in `data/`, so they
  show as missing there. No automated test runs this check.
- **Evaluator-exact evidence semantics.** Our store matching, evidence-ID parsing and evidence checks
  reproduce the evaluator's rules exactly and are tested for parity against it.
- **Chronological validation.** Two development folds (weeks 1–7 → 8–9 and 1–9 → 10–11) for all tuning
  and selection; a change is kept only if it wins on both. One locked confirmation fold (1–11 → 12–13)
  was run once on the chosen configuration, and nothing was tuned afterwards.
- **In-sample versus out-of-fold.** The submitted model is trained on all 3,000 public labels; scoring it
  on those same labels is *in-sample* (it gives 1.0, pure memorisation) and is never quoted as
  performance. The public performance we quote is out-of-fold. The hidden-split score is unknown and
  is not claimed.
- **Causality (as-of).** Each week's flags use only feedback created up to that week's Sunday
  23:59:59, never later data. Every weekly detector run drops feedback after its as-of Sunday before doing anything
  else, then trains on the public labels whose records remain (so a replay of the public weeks is
  walk-forward, and the hidden weeks use every public label). Tests check that a file cut at the
  Sunday, or one with extra future rows, gives identical flags, and that the submitted flags file equals
  the command run week by week.
- **Disguised rehearsal.** A test builds a disguised copy (IDs remapped, dates shifted by whole weeks,
  rows shuffled), runs the 13 scored weeks, and gets the same flags after reversing the mapping; a fresh
  injected incident is caught on the copy. The command test runs with the network blocked.
- **Detector estimate from injected incidents.** The three scored incidents are hidden, and the one public
  example (EX-1) is too few to tune on, so it is only a sanity check. Incidents built from paraphrased
  training texts are injected into copies of the hidden-period stream (single-store bursts, ramps,
  multi-store spreads, cross-channel copies, small and large stores, half with a chain-wide decoy wave),
  scaled so the organiser's naive rule fires 1–6 weeks after onset, and scored with the organiser's lead
  rule. A pre-declared grid was tuned on 36 tuning seeds; 36 held-out seeds were then scored once.
- **Phase 3.1 bench correction.** A diagnostic of the public example showed that the first bench had used
  paraphrases of texts the classifier had trained on, which made it overconfident. The corrected bench
  withholds the labels of the source texts. Candidates were tuned on the tuning seeds and decided once on
  a fresh held-out set (seeds 2001–2036). The first held-out set is reported as spent.

## 9. Results: verified, estimated and unknown

**Precision statement (one wording, used everywhere).**
(a) The `evaluate.py` scores below come from the public labels the model also learned from: they are
*in-sample* and are not an estimate of the hidden split.
(b) Out of sample, on the locked fold (weeks 12 to 13, scored once): 267 of 274 records we marked actionable
were truly actionable (97.45%), and 69 of the 70 also marked high/critical (98.57%).
(c) Precision on the hidden split is **unknown** until the organisers score it.

**Flag budget, stated plainly.** The detector keeps at most 3 flags a week, so the flood factor stays 1.0. In
weeks 14 to 26 it raised 38 flags (2.92 a week) and hit the cap in 12 of those 13 weeks. On the public labels flag
precision is 0.071 (2 of 28 scored flags are on the one public incident), which says little about the hidden
incidents but is reported as measured.

- **Verified** (measured directly, reproducible from this repository): the baseline reproduction,
  evaluator parity, the format and reproducibility of the three submission files, the detector runtime,
  causality and disguise tests, and the zip rehearsal.
- **Estimated** (out-of-fold or held-out, so they predict unseen data with some error): the classifier's
  locked-fold composite and precision statement, the detector's held-out bench score, the expected
  evidence validity, and the association checks.
- **Unknown:** the score on the hidden labels and the three hidden incidents. We do not claim one. The
  public-data primary of 0.800 is **not** an estimate, because its classification part is in-sample.

| Result | Value | How it was obtained |
|---|---|---|
| Organiser baseline (control, not our model) | Primary **0.4808** (classification 0.5791, lead 0.3333) | `reproduce_baseline.sh`: organiser `baseline.py` + `evaluate.py` on the public labels; log in `FULL_CODE/experiments/r5/phase0/` |
| Data integrity audit | **8 of 8** checks pass | `phase0_data_audit.py`; report in `FULL_CODE/experiments/r5/phase0/data_audit.json` |
| Store attribution vs evaluator `Evidence.belongs` | **0 mismatches** in 150,170 (record, store) pairs on the real data and 150,148 on a disguised copy | `tests/r5/test_attribution_parity.py` |
| Evidence check vs evaluator `check_evidence` | **0 mismatches** on the baseline's 66 flags; same result on 6 synthetic flags covering every rejection reason | `tests/r5/test_submission_validators.py` |
| Loader parity | Same accept/reject decision as the evaluator on 24 good and bad fixtures | `tests/r5/test_submission_validators.py` |
| Classifier, development folds (out-of-fold, used for selection) | Classification composite **0.9074** and **0.9179** | `experiments/r5/phase2/dev_summary.json` |
| Classifier, locked confirmation fold (out-of-fold, run once) | Composite **0.9422** (issue macro-F1 0.9247, severity wF1 0.9431, actionable F1 0.9762) | `experiments/r5/phase2/locked_fold.json` |
| Precision statement, locked fold | 97.45% (267 of 274) records marked actionable were truly actionable; 98.57% (69 of the 70) also marked high/critical | same file |
| Organiser baseline on the same folds (apples to apples) | Locked fold composite **0.5807** (issue macro-F1 0.5670, severity wF1 0.4562, actionable F1 0.7326) against our **0.9422**; dev A 0.5953 vs 0.9074; dev B 0.5670 vs 0.9179. The baseline is rule-based and has no training, so it is scored directly on each fold's test rows | `FULL_CODE/experiments/r5/audit/classifier.json` (`scripts/r5/audit_final.py classifier`) |
| P1 safety queue, locked fold (report only, no change made) | 55 records in the queue; **96.4%** are truly high or critical (53 of 55). The queue holds **58.2%** of the true high/critical records (53 of 91) and **all 8** true critical records. Exact critical recall of the classifier is 37.5% (3 of 8), and actionable precision is 97.45%. These are three different measures | same file |
| Classifier on its own training labels | 1.0 (**in-sample memorisation, not an estimate**) | `experiments/r5/phase2/final_in_sample.json` |
| `submission/R5_predictions.csv` | 39,769 rows; passes our validators and the evaluator's loader; reproduces byte for byte | `tests/r5/test_submission_predictions.py` |
| Detector, fresh held-out injected incidents, novel-text bench (scored once; **our main detector estimate**) | Mean incident score **0.491** (mean lead +0.94 weeks; 31 of 36 flagged no later than one week after the naive week). The previous ≥ 0.7 evidence setting scored 0.417 on the same seeds; matching the naive rule scores 0.333 | `FULL_CODE/experiments/r5/phase3/heldout_v2.json` |
| Detector, current settings on fresh seed sets (report only; nothing tuned) | Mean incident score **0.505** (seeds 3001–3036), **0.412** (4001–4036) and **0.366** (5001–5036, master audit): **0.43 on average, range 0.37 to 0.51**, against 0.333 for matching the naive rule. On 5001–5036: 29 of 36 detected, median lead +1 week when detected; spread incidents 3 of 6 and express stores 4 of 6. The single-set figure 0.491 above is at the top of this range | `experiments/r5/audit/min_score_confirm.json`, `experiments/r5/judge_demo/detector.json`, `experiments/r5/master_audit/detector.json` (`scripts/r5/audit_master.py detector`) |
| Detector, tuning seeds, novel-text bench (used for selection) | 0.444 adopted, 0.366 previous | `experiments/r5/phase3/tuning_v2.json` |
| Detector minimum score (final audit) | With no minimum, the detector filled all 3 slots in 25 of 26 weeks. A minimum of 4.0 was declared with its rule in advance, tied on tuning seeds (0.444), and was run once on a new seed set 3001–3036: **0.5046 with and without it** (lead +1.03 weeks, 29 of 36 flagged), with 2.6% fewer flags. It was adopted, and the real flags went from 75 to 66 (the 9 weakest removed; EX-1 kept). 5.0 lost lead and was rejected | `experiments/r5/audit/min_score_tuning.json`, `min_score_confirm.json` |
| Detector, Phase 3 held-out seeds (familiar-text bench; **spent**) | 0.472 | `experiments/r5/phase3/heldout.json` |
| Detector on the public data, untouched `evaluate.py` | Lead score **0.5000**: EX-1 flagged one week before its naive week (lead +1; it was 0 before Phase 3.1, and +2 was possible); 28 flags in the 13 scored weeks (2.15 a week, flood factor 1.0), 28 valid, 0 rejected. Primary 0.8000, but its classification part (1.0) is in-sample, so **this primary is not an estimate** | `experiments/r5/phase3/score_public.json`, `EX1_DIAGNOSTIC.md` |
| Evidence validity under true labels (estimate) | Expected **99.9%** of the 66 flags pass the hidden check (d); the lowest single flag is 0.98. The first estimate used **shuffled** 5-fold folds, so it was not out-of-time. Recomputed on the three chronological folds (train on earlier weeks, test on the next 2), it gives the same 99.9%. Caveat: the hidden weeks lie up to 13 weeks after the last label. Local validity is optimistic because our predictions equal the true labels on labelled rows | `experiments/r5/phase3/evidence_oof.json` (shuffled), `experiments/r5/audit/evidence.json` (out-of-time) |
| Incident association, blinded pair sample | Probable links: 23 of 28 sampled pairs judged the same incident (3 unclear, 2 not). Possible links: 6 of 30 (10 unclear), which is why they are labelled only "possible" and hidden by default. Unlinked same-store, same-issue pairs: 0 of 20. **Judged by the AI assistant, blinded to the link state, not by a person** | `FULL_CODE/experiments/r5/phase4/association_manual_sample.json`, blind sheet and key beside it |
| Incident association, injected cross-channel copies | 88.4% of 829 known copy pairs linked as probable or exact. 76.3% of probable or exact links touching an injected record were true copy pairs; most of the rest link two different injected customers whose texts were paraphrased from the same source text | `experiments/r5/phase4/association_bench.json` |
| Detector runtime | 10.9 s per week on average, 15.4 s at most (limit 10 minutes) | `experiments/r5/phase3/cli_run_log.json` |
| `submission/R5_emerging_flags.csv` | 66 flags over 26 weeks (none in week 1, which has no history; at most 3 a week, fewer in quiet weeks since the minimum score of 4.0); equals the command run week by week | `tests/r5/test_detector_cli.py` |
| Submission zip rehearsal | `ZE26R13_RT05.zip` (top level only `README.md`, `.gitignore`, `submission/`, `FULL_CODE/`): detector command run from the unzipped folder for all 26 weeks with the network blocked and imports pinned to the unzipped code; rebuilt flags **identical** to the submitted file; the predictions file also rebuilt byte for byte; untouched `evaluate.py` exits cleanly with the same scores as above | `rehearse_zip.py` (report written next to the zip) |
| README commands | Every command in sections 6 and 7 re-run from a fresh clone on 2026-12-18 after the documented setup (venv and install: 30 s). All exited 0. Classifier selection, `final` and `make_flags.py` rewrote `R5_predictions.csv` and `R5_emerging_flags.csv` **byte for byte**; both detector benches reproduced their committed results (only timing fields differ); the baseline reproduced 0.4808; the held-out steps refused to run again, as designed | Phase 5 note in the [build plan](FULL_CODE/docs/r5/RT05_AUDIT_AND_BUILD_PLAN.md) |
| Test suite | 444 tests: 308 RT-05 (including 71 Playwright browser tests with an axe accessibility scan) and 136 legacy. Fresh clone of `main`, 2026-12-19: **443 passed, 1 skipped** (the skipped check needs the organiser pack folder beside the repository; it passes when present). Runtime about 14 minutes on the development Mac, machine-dependent | `pytest -q -rs` from `FULL_CODE/` |

Critical-severity recall is the weakest classifier output (9 of 19 true criticals across the three
folds); see the [model card](FULL_CODE/docs/r5/MODEL_CARD.md).

## 10. Limitations and known gaps

- Review decisions (Confirmed, Resolved, label corrections, incident links) are saved in a local SQLite file
  beside the predictions, which are never overwritten. It is a single-machine store: concurrent use by many
  people has been tested with 8 simultaneous writers only, not under real load.
- The role-based sign-in (optional) keeps the session in the browser tab: a reload signs the person out.
  There is no password reset or single sign-on; an admin sets a new account instead.
- The briefs use the submitted classifier's predictions, which were trained on all public labels. For
  the public weeks those labels are in-sample. The detector itself is strictly causal.
- The deterministic safety lexicon is noisy, especially on Tamil and Hindi text. That is why its matches
  are listed as *possible* items only, and never change a prediction.
- The detector's lead-time estimate comes from synthetic injected incidents; the three hidden incidents
  may be shaped differently. On EX-1 the best possible lead is +2 (three records can be attributed to its store in the week after onset, only one in the onset week); we reach +1 (it was 0 before Phase 3.1). Chain-wide decoy waves still take about half a flag in their week, and large (Hyper) stores are the hardest case.
- Seasonality is handled only in part: expected counts adjust for footfall and each store's own history, but there
  is no explicit seasonal model, so a chain-wide seasonal rise can still look like a store-level ramp.
- Raised by an independent review and not changed before the deadline: the causality of the dashboard's replay
  view (a display page; the submission detector itself is causal and tested on a disguised copy), and how the
  per-language figures obtain their language tags. Both are display-side and do not affect the submission files.
- Exact critical-severity recall is low (3 of 8 true criticals on the locked fold, 37.5%); safety review is therefore driven by the taxonomy's high-floor types, not by the critical label alone.
- The older Streamlit dashboard and PDF briefs under `src/feedback_engine/dashboard` and `reporting` belong
  to the pre-R5 system: they use the old schema and show **synthetic demonstration data**. The RT-05
  product is `r5/product/` and `FULL_CODE/r5_app.py`.
- The RT-05 dataset is itself synthetic (organiser-generated). It has no reporter identity, so we never
  claim "distinct reporters"; related records are described as *probable* or *possible* matches.
- GitHub Actions runs on `main` and `r5/**` branches. Locally, its "no torch" check fails only when the
  optional MuRIL extras are installed in the venv.
- The incident-association sample was judged by the AI assistant that built the system, blinded to the
  link state; a human review of the same blind sheet (`experiments/r5/phase4/association_blind_sheet.csv`)
  is still to do.
- Rule 12 of the *Participant Coding Guidelines* (what this README must cover) has not been published, and
  this README has **not** been checked against it. It follows the organiser pack's own list: setup, data
  placement, model setup (trained at run time, nothing to download), generating the outputs, re-running
  the detector, and the causal statement.

## 11. Further documentation

- [FULL_CODE/docs/r5/PROJECT_REPORT.md](FULL_CODE/docs/r5/PROJECT_REPORT.md): the complete project report: tech stack, phase log, accuracy, detector results, tests and limitations, every number labelled
- [FULL_CODE/AGENTS.md](FULL_CODE/AGENTS.md): a short map of the repository and its rules for AI agents and automated reviewers
- [FULL_CODE/docs/r5/RT05_AUDIT_AND_BUILD_PLAN.md](FULL_CODE/docs/r5/RT05_AUDIT_AND_BUILD_PLAN.md): audit findings and the full build plan
- [FULL_CODE/docs/r5/MODEL_CARD.md](FULL_CODE/docs/r5/MODEL_CARD.md): classifier and detector model card
- [FULL_CODE/docs/r5/JUDGE_DEMO_GUIDE.md](FULL_CODE/docs/r5/JUDGE_DEMO_GUIDE.md): the 8 to 10 minute guided judge demo, click by click
- [FULL_CODE/docs/r5/REQUIREMENT_TRACEABILITY.md](FULL_CODE/docs/r5/REQUIREMENT_TRACEABILITY.md): each requirement mapped to feature, code, page, tests and status (generated)
- [FULL_CODE/docs/r5/CUSTOM_DATASET_GUIDE.md](FULL_CODE/docs/r5/CUSTOM_DATASET_GUIDE.md): bringing your own dataset into the Custom dataset lab
- [FULL_CODE/docs/r5/JUDGE_DEMO_EXPERIMENTS.md](FULL_CODE/docs/r5/JUDGE_DEMO_EXPERIMENTS.md): separate safety-recall, per-language and detector experiments (proposals only; nothing adopted)
- [FULL_CODE/docs/r5/DESIGN.md](FULL_CODE/docs/r5/DESIGN.md): dashboard design tokens, type scale, motion and UX principles
- [FULL_CODE/docs/r5/DEMO_SCRIPT.md](FULL_CODE/docs/r5/DEMO_SCRIPT.md) and [JUDGE_QA.md](FULL_CODE/docs/r5/JUDGE_QA.md): earlier demo walk-through and judge Q&A
- [FULL_CODE/docs/r5/ONSITE_PLAYBOOK.md](FULL_CODE/docs/r5/ONSITE_PLAYBOOK.md): which file to edit for each likely on-site change, and how to rebuild
- [FULL_CODE/reference/r5_pack/PACK_README.md](FULL_CODE/reference/r5_pack/PACK_README.md): the organiser's challenge description
- [FULL_CODE/README.md](FULL_CODE/README.md) and the documents in `FULL_CODE/docs/` outside `docs/r5/`: the pre-R5 Feedback Engine system (legacy; each is marked as such)
