# Feedback Engine: RT-05 Voice of Store

Feedback Engine turns noisy store feedback (app reviews, online reviews, call-centre tickets and staff
shift notes) into labelled, routed issues, one-page regional briefs, and early warnings of problems that
are starting at a single store. This repository is our submission for **RT-05 (R5): Voice of Store**.

> **Status: work in progress (Phases 0–2 of 6 complete).** The data contracts, evaluator-exact validators
> and the classifier are built and tested, and `submission/R5_predictions.csv` is generated. The weekly
> emerging-issue detector is **not built yet**. Every number below is labelled with how it was obtained.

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
| Weekly detector | Footfall-adjusted expected counts, soft chain-wide context, evidence gating, at most 3 flags a week | Planned (Phase 3) |
| Briefs and dashboard | Five one-page regional PDFs and a Streamlit app from one shared view-model | Planned (Phase 4). A pre-R5 dashboard exists but uses the old schema |

The full design, with its reasoning, is in
[FULL_CODE/docs/r5/RT05_AUDIT_AND_BUILD_PLAN.md](FULL_CODE/docs/r5/RT05_AUDIT_AND_BUILD_PLAN.md).

## 3. Project status

| Phase | Scope | Status |
|---|---|---|
| 0. Ground truth | Organiser reference copies with SHA-256 manifest, data audit, baseline reproduction, plan | Done |
| 1. Layout and contracts | `FULL_CODE/` layout, data loader, taxonomy, store attribution, submission validators | Done |
| 2. Classification | Chronological validation harness, classifier heads, `R5_predictions.csv` | Done |
| 3. Detector | Evidence validator, injection bench, `FULL_CODE` detector CLI, `R5_emerging_flags.csv` | Planned |
| 4. Product | Regional briefs, dashboard pages, safety review queue | Planned |
| 5. Package | Final README, zip from a fresh clone, rehearsal on a disguised copy | Planned |

## 4. Tech stack

- Python 3.11 (`requires-python >= 3.11`; verified with 3.11.18)
- R5 runtime code: **pandas and numpy only**, so the future detector stays light, offline and fast
- Classifier: scikit-learn (TF-IDF, logistic regression, LinearSVC, Complement NB) and scipy
- Pre-R5 system (kept in `FULL_CODE/`): polars, duckdb, pydantic, LightGBM, ReportLab PDFs, Streamlit
- Tests: pytest; CI: GitHub Actions (`.github/workflows/ci.yml`)

## 5. Repository layout

```
.
├── README.md            this file
├── .gitignore           ignores data/, models/, .env, .venv/, node_modules/ (never submission/*.csv)
├── .github/             CI workflow (development only; left out of the submission zip)
├── data/                NOT committed: put the organiser CSVs here
├── submission/          graded files: R5_predictions.csv (Phase 2); flags and detector command come in Phase 3
└── FULL_CODE/
    ├── src/feedback_engine/r5/   R5 code: io, weeks, taxonomy, attribution, submission, features, heads, experiment
    ├── src/feedback_engine/...   pre-R5 modules (ingestion, models, routing, policy, dashboard, ...)
    ├── tests/r5/                 R5 tests (evaluator parity, disguised copy, validators)
    ├── tests/                    pre-R5 test suite
    ├── reference/r5_pack/        untouched organiser evaluate.py, baseline.py, README, SHA256SUMS.txt
    ├── scripts/r5/               data audit, baseline reproduction, classifier selection and training
    ├── experiments/r5/           committed outputs: phase0/ (audit, baseline), phase2/ (fold results, locked fold, in-sample)
    ├── docs/r5/                  audit and build plan, model card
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

Classifier: re-run selection on the development folds (about 3 minutes), then retrain on all public
labels and rewrite `../submission/R5_predictions.csv` (about 15 seconds):

```bash
../.venv/bin/python scripts/r5/phase2_classifier.py dev
```

```bash
../.venv/bin/python scripts/r5/phase2_classifier.py final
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
- **Chronological validation.** Two development folds (weeks 1–7 → 8–9 and 1–9 → 10–11) for all tuning
  and selection; a change is kept only if it wins on both. One locked confirmation fold (1–11 → 12–13)
  was run once on the chosen configuration, and nothing was tuned afterwards.
- **In-sample versus out-of-fold.** The submitted model is trained on all 3,000 public labels; scoring it
  on those same labels is *in-sample* (it gives 1.0, pure memorisation) and is never quoted as
  performance. The public performance we quote is out-of-fold. The hidden-split score is unknown and
  is not claimed.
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
| Classifier, development folds (out-of-fold, used for selection) | Classification composite **0.9074** and **0.9179** | `experiments/r5/phase2/dev_summary.json` |
| Classifier, locked confirmation fold (out-of-fold, run once) | Composite **0.9422** (issue macro-F1 0.9247, severity wF1 0.9431, actionable F1 0.9762) | `experiments/r5/phase2/locked_fold.json` |
| Precision statement, locked fold | 97.5% of 274 records marked actionable were truly actionable; 98.6% of the 70 also marked high/critical | same file |
| Classifier on its own training labels | 1.0 (**in-sample memorisation, not an estimate**) | `experiments/r5/phase2/final_in_sample.json` |
| `submission/R5_predictions.csv` | 39,769 rows; passes our validators and the evaluator's loader; reproduces byte for byte | `tests/r5/test_submission_predictions.py` |
| Test suite | **205 passed** (136 pre-R5 + 69 R5) | `pytest -q` from `FULL_CODE/` |

Classification is 60% of the primary score; the other 40% (lead time) needs the detector, so no primary
score of ours exists yet. Critical-severity recall is the weakest output (9 of 19 true criticals across
the three folds); see the [model card](FULL_CODE/docs/r5/MODEL_CARD.md).

## 10. Limitations and known gaps

- The weekly detector, the flags file, `detector_cmd.txt` and the R5 regional briefs are not built yet.
- Exact critical-severity recall is low (about half); safety review is therefore driven by the taxonomy's high-floor types, not by the critical label alone.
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
