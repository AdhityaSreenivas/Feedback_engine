# Feedback Engine: RT-05 Voice of Store

Feedback Engine turns noisy store feedback (app reviews, online reviews, call-centre tickets and staff
shift notes) into labelled, routed issues, one-page regional briefs, and early warnings of problems that
are starting at a single store. This repository is our submission for **RT-05 (R5): Voice of Store**.

> **Status: work in progress (Phases 0–4 of 6 complete).** The data contracts, evaluator-exact validators,
> the classifier, the weekly emerging-issue detector, the five one-page regional briefs and the RT-05
> dashboard are built and tested, and all three graded files are in `submission/`. Packaging and the final
> review come in Phase 5. Every number below is labelled with how it was obtained.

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
| Weekly detector | Footfall-adjusted expected counts shrunk to each store's history, a ramp term, soft chain-wide context, evidence gating, at most 3 flags a week | **Built** (`r5/detector/`, `FULL_CODE/detect.py`) |
| Briefs and dashboard | One weekly view-model feeds five one-page regional PDFs and a 7-page Streamlit dashboard; P1 safety queue with the deterministic safety lexicon as a second opinion | **Built** (`r5/product/`, `FULL_CODE/r5_app.py`; [sample briefs](FULL_CODE/docs/r5/sample_briefs/)) |

The full design, with its reasoning, is in
[FULL_CODE/docs/r5/RT05_AUDIT_AND_BUILD_PLAN.md](FULL_CODE/docs/r5/RT05_AUDIT_AND_BUILD_PLAN.md).

## 3. Project status

| Phase | Scope | Status |
|---|---|---|
| 0. Ground truth | Organiser reference copies with SHA-256 manifest, data audit, baseline reproduction, plan | Done |
| 1. Layout and contracts | `FULL_CODE/` layout, data loader, taxonomy, store attribution, submission validators | Done |
| 2. Classification | Chronological validation harness, classifier heads, `R5_predictions.csv` | Done |
| 3. Detector | Weekly causal detector, injection bench, `FULL_CODE/detect.py`, `R5_emerging_flags.csv` | Done |
| 4. Product | Regional briefs, dashboard pages, safety review queue | Done |
| 5. Package | Final README, zip from a fresh clone, rehearsal on a disguised copy | Planned |

## 4. Tech stack

- Python 3.11 (`requires-python >= 3.11`; verified with 3.11.18)
- R5 runtime code: **pandas, numpy, scipy and scikit-learn only**; the detector runs offline in about
  11 seconds a week (15 at most)
- Classifier: scikit-learn (TF-IDF, logistic regression, LinearSVC, Complement NB); detector tail
  probabilities: scipy
- Pre-R5 system (kept in `FULL_CODE/`): polars, duckdb, pydantic, LightGBM, ReportLab PDFs, Streamlit
- Tests: pytest; CI: GitHub Actions (`.github/workflows/ci.yml`)

## 5. Repository layout

```
.
├── README.md            this file
├── .gitignore           ignores data/, models/, .env, .venv/, node_modules/ (never submission/*.csv)
├── .github/             CI workflow (development only; left out of the submission zip)
├── data/                NOT committed: put the organiser CSVs here
├── submission/          graded files: R5_predictions.csv, R5_emerging_flags.csv, detector_cmd.txt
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

### RT-05 dashboard and regional briefs

Run these from the repository root. The dashboard reads `data/` (or `R5_DATA_DIR`) and the files in
`submission/`; open http://localhost:8599. Pages: Regional Brief (with a one-page PDF download), Emerging
Issues (why each flag was raised), Safety Review Queue, Team Action Queues (five owners, status
workflow), Store Network, Model & Evaluation Lab, and As-of Replay (reruns the detector live for a week
and checks it against the submitted flags).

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

**Incident association (one incident shown once).**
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

### Detector command

`submission/detector_cmd.txt` holds the organiser-shaped command. Run it from the repository root (the
organiser placeholders are `{feedback}`, `{asof}` and `{out}`):

```bash
.venv/bin/python FULL_CODE/detect.py --feedback data/feedback.csv --as-of 2026-07-13 --out week.csv
```

It writes the flags for the Monday–Sunday week containing `--as-of`. It uses only feedback created up to
that Sunday, reads every file from the folder of `--feedback`, trains its classifier at run time from
`feedback_labels_train.csv` in that folder, needs no network and no install step, and logs its runtime.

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
- **Causality.** Every weekly detector run drops feedback after its as-of Sunday before doing anything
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
| Detector, fresh held-out injected incidents, novel-text bench (scored once; **our honest detector estimate**) | Mean incident score **0.491** (mean lead +0.94 weeks; 31 of 36 flagged no later than one week after the naive week). The previous ≥ 0.7 evidence setting scored 0.417 on the same seeds; matching the naive rule scores 0.333 | `FULL_CODE/experiments/r5/phase3/heldout_v2.json` |
| Detector, tuning seeds, novel-text bench (used for selection) | 0.444 adopted, 0.366 previous | `experiments/r5/phase3/tuning_v2.json` |
| Detector, Phase 3 held-out seeds (familiar-text bench; **spent**) | 0.472 | `experiments/r5/phase3/heldout.json` |
| Detector on the public data, untouched `evaluate.py` | Lead score **0.5000**: EX-1 flagged one week before its naive week (lead +1; it was 0 before Phase 3.1, and +2 was possible); 36 flags in the 13 scored weeks (2.77 a week, flood factor 1.0), 36 valid, 0 rejected. Primary 0.8000, but its classification part (1.0) is in-sample, so **this primary is not an estimate** | `experiments/r5/phase3/score_public.json`, `EX1_DIAGNOSTIC.md` |
| Evidence validity under true labels (estimate) | Expected 99.9% of the 75 flags pass the hidden check (d); local validity is optimistic because our predictions equal the true labels on labelled rows | `experiments/r5/phase3/evidence_oof.json` (5-fold out-of-fold precision by confidence) |
| Incident association, blinded pair sample | Probable links: 23 of 28 sampled pairs judged the same incident (3 unclear, 2 not). Possible links: 6 of 30 (10 unclear), which is why they are labelled only "possible" and hidden by default. Unlinked same-store, same-issue pairs: 0 of 20. **Judged by the AI assistant, blinded to the link state, not by a person** | `FULL_CODE/experiments/r5/phase4/association_manual_sample.json`, blind sheet and key beside it |
| Incident association, injected cross-channel copies | 88.4% of 829 known copy pairs linked as probable or exact. 76.3% of probable or exact links touching an injected record were true copy pairs; most of the rest link two different injected customers whose texts were paraphrased from the same source text | `experiments/r5/phase4/association_bench.json` |
| Detector runtime | 10.9 s per week on average, 15.4 s at most (limit 10 minutes) | `experiments/r5/phase3/cli_run_log.json` |
| `submission/R5_emerging_flags.csv` | 75 flags over 26 weeks (none in week 1, which has no history; 3 in every other week); equals the command run week by week | `tests/r5/test_detector_cli.py` |
| Test suite | **226 passed** (136 pre-R5 + 90 R5) | `pytest -q` from `FULL_CODE/` |

Critical-severity recall is the weakest classifier output (9 of 19 true criticals across the three
folds); see the [model card](FULL_CODE/docs/r5/MODEL_CARD.md).

## 10. Limitations and known gaps

- Dashboard status changes (Confirmed, Resolved, and so on) are kept for the browser session only; there
  is no shared store of review decisions yet.
- The briefs use the submitted classifier's predictions, which were trained on all public labels. For
  the public weeks those labels are in-sample. The detector itself is strictly causal.
- The deterministic safety lexicon is noisy, especially on Tamil and Hindi text. That is why its matches
  are listed as *possible* items only, and never change a prediction.
- The detector's lead-time estimate comes from synthetic injected incidents; the three hidden incidents
  may be shaped differently. On EX-1 the best possible lead is +2 (three records can be attributed to its store in the week after onset, only one in the onset week); we reach +1 (it was 0 before Phase 3.1). Chain-wide decoy waves still take about half a flag in their week, and large (Hyper) stores are the hardest case.
- Exact critical-severity recall is low (about half); safety review is therefore driven by the taxonomy's high-floor types, not by the critical label alone.
- The older Streamlit dashboard and PDF briefs under `src/feedback_engine/dashboard` and `reporting` belong
  to the pre-R5 system: they use the old schema and show **synthetic demonstration data**. The RT-05
  product is `r5/product/` and `FULL_CODE/r5_app.py`.
- The RT-05 dataset is itself synthetic (organiser-generated). It has no reporter identity, so we never
  claim "distinct reporters"; related records are described as *probable* or *possible* matches.
- GitHub Actions runs on `main` and `r5/**` branches. Locally, its "no torch" check fails only when the
  optional MuRIL extras are installed in the venv.
- The final documentation and accuracy review of this README happens in Phase 5.

## 11. Further documentation

- [FULL_CODE/docs/r5/RT05_AUDIT_AND_BUILD_PLAN.md](FULL_CODE/docs/r5/RT05_AUDIT_AND_BUILD_PLAN.md): audit findings and the full build plan
- [FULL_CODE/reference/r5_pack/PACK_README.md](FULL_CODE/reference/r5_pack/PACK_README.md): the organiser's challenge description
- [FULL_CODE/README.md](FULL_CODE/README.md): the pre-R5 Feedback Engine system
