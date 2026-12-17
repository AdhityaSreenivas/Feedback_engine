# Feedback Engine: RT-05 Voice of Store

Feedback Engine turns noisy store feedback (app reviews, online reviews, call-centre tickets and staff
shift notes) into labelled, routed issues, one-page regional briefs, and early warnings of problems that
are starting at a single store. This repository is our submission for **RT-05 (R5): Voice of Store**.

> **Status: work in progress (Phases 0–1 of 6 complete).** The data contracts, the evaluator-exact
> validators and the project layout are built and tested. The R5 classifier and the weekly detector are
> **not built yet**, so this README reports no model score of ours. Every number below is labelled with
> how it was obtained.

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
| Classifier | TF-IDF features, logistic-regression heads for issue type, severity and actionable, with taxonomy floors | Planned (Phase 2) |
| Weekly detector | Footfall-adjusted expected counts, soft chain-wide context, evidence gating, at most 3 flags a week | Planned (Phase 3) |
| Briefs and dashboard | Five one-page regional PDFs and a Streamlit app from one shared view-model | Planned (Phase 4). A pre-R5 dashboard exists but uses the old schema |

The full design, with its reasoning, is in
[FULL_CODE/docs/r5/RT05_AUDIT_AND_BUILD_PLAN.md](FULL_CODE/docs/r5/RT05_AUDIT_AND_BUILD_PLAN.md).

## 3. Project status

| Phase | Scope | Status |
|---|---|---|
| 0. Ground truth | Organiser reference copies with SHA-256 manifest, data audit, baseline reproduction, plan | Done |
| 1. Layout and contracts | `FULL_CODE/` layout, data loader, taxonomy, store attribution, submission validators | Done |
| 2. Classification | Chronological validation harness, classifier heads, `R5_predictions.csv` | Planned |
| 3. Detector | Evidence validator, injection bench, `FULL_CODE` detector CLI, `R5_emerging_flags.csv` | Planned |
| 4. Product | Regional briefs, dashboard pages, safety review queue | Planned |
| 5. Package | Final README, zip from a fresh clone, rehearsal on a disguised copy | Planned |

## 4. Tech stack

- Python 3.11 (`requires-python >= 3.11`; verified with 3.11.18)
- R5 runtime code: **pandas and numpy only**, so the future detector stays light, offline and fast
- Planned modelling: scikit-learn (already a dependency)
- Pre-R5 system (kept in `FULL_CODE/`): polars, duckdb, pydantic, LightGBM, ReportLab PDFs, Streamlit
- Tests: pytest; CI: GitHub Actions (`.github/workflows/ci.yml`)

## 5. Repository layout

```
.
├── README.md            this file
├── .gitignore           ignores data/, models/, .env, .venv/, node_modules/ (never submission/*.csv)
├── .github/             CI workflow (development only; left out of the submission zip)
├── data/                NOT committed: put the organiser CSVs here
├── submission/          graded files (added in Phases 2–3)
└── FULL_CODE/
    ├── src/feedback_engine/r5/   R5 data layer: io, weeks, taxonomy, attribution, submission
    ├── src/feedback_engine/...   pre-R5 modules (ingestion, models, routing, policy, dashboard, ...)
    ├── tests/r5/                 R5 tests (evaluator parity, disguised copy, validators)
    ├── tests/                    pre-R5 test suite
    ├── reference/r5_pack/        untouched organiser evaluate.py, baseline.py, README, SHA256SUMS.txt
    ├── scripts/r5/               Phase 0 data audit and baseline reproduction
    ├── experiments/r5/phase0/    committed Phase 0 outputs (audit JSON, baseline score and log)
    ├── docs/r5/                  audit and build plan
    └── README.md                 documentation of the pre-R5 system
```

## 6. Setup

From the repository root (macOS or Linux):

```bash
python3.11 -m venv .venv
```

```bash
.venv/bin/python -m pip install -e "FULL_CODE[dev,dashboard]"
```

The virtual environment lives at the repository root; `FULL_CODE/Makefile` and
`FULL_CODE/scripts/setup_dev.sh` expect it at `../.venv`.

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

## 7. Commands that work today

Run these from `FULL_CODE/`. Each was run successfully on the current branch.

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

Pre-R5 dashboard on synthetic demo data (generate the demo first, then open http://localhost:8599):

```bash
make demo
```

```bash
../.venv/bin/streamlit run src/feedback_engine/dashboard/app.py --server.headless true --server.port 8599
```

### Detector command (planned)

The weekly detector will run as the organiser requires, from the repository root:

```
python FULL_CODE/<script>.py --feedback {feedback} --as-of {asof} --out {out}
```

It does not exist yet (Phase 3). `submission/detector_cmd.txt` will name the script, and
`r5/submission.validate_detector_cmd` already checks the exact shape.

## 8. Evaluation methodology

- **Official scorer, untouched.** `FULL_CODE/reference/r5_pack/evaluate.py` and `baseline/baseline.py`
  are byte-identical copies of the organiser files (SHA-256 in `reference/r5_pack/SHA256SUMS.txt`). We
  never edit them; tests import them read-only.
- **Evaluator-exact evidence semantics.** Our store matching, evidence-ID parsing and evidence checks
  reproduce the evaluator's rules exactly and are tested for parity against it.
- **Chronological validation (planned, Phase 2).** Two development folds (weeks 1–7 → 8–9 and
  1–9 → 10–11) for tuning, and one locked confirmation fold (1–11 → 12–13) run once on the chosen
  configuration.
- **In-sample versus out-of-fold.** Scores from a model trained on all 3,000 public labels and scored on
  those same labels are *in-sample* and will always be labelled that way. The public performance we quote
  will be the out-of-fold chronological score. The hidden-split score is unknown and will not be claimed.
- **Causality.** Every weekly detector run will drop feedback after its as-of Sunday before doing anything
  else. Tests will check this on truncated files and on a disguised copy (IDs remapped, dates shifted by
  whole weeks).

## 9. Verified results so far

| Result | Value | How it was obtained |
|---|---|---|
| Organiser baseline (control, not our model) | Primary **0.4808** (classification 0.5791, lead 0.3333) | `reproduce_baseline.sh`: organiser `baseline.py` + `evaluate.py` on the public labels; log in `FULL_CODE/experiments/r5/phase0/` |
| Data integrity audit | **8 of 8** checks pass | `phase0_data_audit.py`; report in `FULL_CODE/experiments/r5/phase0/data_audit.json` |
| Store attribution vs evaluator `Evidence.belongs` | **0 mismatches** in 150,170 (record, store) pairs on the real data and 150,148 on a disguised copy | `tests/r5/test_attribution_parity.py` |
| Evidence check vs evaluator `check_evidence` | **0 mismatches** on the baseline's 66 flags; same result on 6 synthetic flags covering every rejection reason | `tests/r5/test_submission_validators.py` |
| Loader parity | Same accept/reject decision as the evaluator on 24 good and bad fixtures | `tests/r5/test_submission_validators.py` |
| Test suite | **197 passed** (136 pre-R5 + 61 R5) | `pytest -q` from `FULL_CODE/` |

No classifier or detector score of ours exists yet. Exploratory numbers in the plan (for example
"0.88–0.91 classification" from a one-off probe) are **not verified results**.

## 10. Limitations and known gaps

- The R5 classifier, the weekly detector, `submission/` and the R5 regional briefs are not built yet.
- The Streamlit dashboard and PDF briefs in `FULL_CODE/` belong to the pre-R5 system: they use the old
  schema and show **synthetic demonstration data**, not RT-05 data.
- The RT-05 dataset is itself synthetic (organiser-generated). It has no reporter identity, so we never
  claim "distinct reporters"; related records are described as *probable* or *possible* matches.
- GitHub Actions runs on `main` and `r5/**` branches. Locally, its "no torch" check fails only when the
  optional MuRIL extras are installed in the venv.
- The final documentation and accuracy review of this README happens in Phase 5.

## 11. Further documentation

- [FULL_CODE/docs/r5/RT05_AUDIT_AND_BUILD_PLAN.md](FULL_CODE/docs/r5/RT05_AUDIT_AND_BUILD_PLAN.md): audit findings and the full build plan
- [FULL_CODE/reference/r5_pack/PACK_README.md](FULL_CODE/reference/r5_pack/PACK_README.md): the organiser's challenge description
- [FULL_CODE/README.md](FULL_CODE/README.md): the pre-R5 Feedback Engine system
