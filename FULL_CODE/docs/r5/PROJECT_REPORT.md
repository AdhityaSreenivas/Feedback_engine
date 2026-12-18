# Feedback Engine for RT-05 (Voice of Store): project report

Team ZE2K26264 · report date 2026-12-18 · repository `AdhityaSreenivas/Feedback_engine`, `main` at 3e75ae2

Every number in this report comes from a file committed in this repository (named next to it) or from a run
done on 2026-12-18. Each result is labelled:

- **Verified:** measured directly and reproducible from this repository.
- **Estimated:** out-of-fold or held-out, so it predicts unseen data, with some error.
- **Unknown:** cannot be measured before the organisers score the hidden labels.

## 1. Executive summary

- **What it is:** a system that turns 39,769 store feedback records (four channels; English, Hinglish, and
  transliterated Tamil and Marathi) into four things:
  - labelled records, routed to an owner with a severity;
  - early warnings of problems starting at a single store;
  - one-page weekly briefs for each of the five regions;
  - a dashboard for the head-office teams.
- **All RT-05 deliverables are built,** including the stretch goal of showing an incident reported on
  several channels only once. The submission zip `ZE2K26264_R5.zip` is built and rehearsed offline. It has
  **not** been uploaded.
- **Classifier accuracy (estimated):** on a locked chronological fold, scored once, the classification
  composite is **0.942**:

  | Head | F1 |
  |---|---|
  | Issue-type macro | 0.925 |
  | Severity weighted | 0.943 |
  | Actionable | 0.976 |

  The organiser baseline scores 0.579 on the classification part.
- **Precision statement (estimated, locked fold):** 97.5% of the 274 records marked actionable were truly
  actionable; 98.6% of the 70 also marked high or critical.
- **Detector (estimated):**
  - On 36 fresh synthetic incidents never used for tuning, the mean incident score is **0.491**: a mean
    lead of +0.94 weeks over the organiser's naive detector. Matching the naive detector would score
    0.333.
  - On the one public incident (EX-1) it flags one week before the naive detector.
  - It raises at most 3 flags a week and runs in 11 seconds a week on average (the limit is 10 minutes).
- **Hidden-split score: unknown.** The public-data primary score of 0.800 is **not** an estimate, because
  its classification part is measured on the training labels (in-sample).
- **Tests and checks (verified):**
  - 237 automated tests, all passing on a fresh clone (one skip needs a folder outside the repository).
  - GitHub Actions passes on `main`.
  - The RT-05 code passes the ruff linter.

## 2. Problem and deliverables

RT-05 asks for a classifier, a weekly emerging-issue detector, routing with a stated escalation rule, one-page
regional briefs, a score from the organiser's `evaluate.py`, a precision statement, and optionally the
removal of duplicate cross-channel reports. It is scored as `0.6 × classification + 0.4 × lead score`. That
score is 20% of judging; the rest is problem framing, technical soundness, usability, responsibility and the
demo.

| Deliverable | Where it lives | Status |
|---|---|---|
| Classifier: issue type, severity, actionable | `r5/heads.py`, `r5/features.py` → `submission/R5_predictions.csv` (39,769 rows) | Done |
| Weekly emerging-issue detector | `FULL_CODE/detect.py`, `r5/detector/` → `submission/R5_emerging_flags.csv` (75 flags), `submission/detector_cmd.txt` | Done |
| Routing and escalation rule | Owners and floors from `issue_taxonomy.csv`; P1/P2/P3 rule in `r5/product/view_model.py` | Done |
| One-page brief per region | `r5/product/pdf.py`; samples in `FULL_CODE/docs/r5/sample_briefs/` | Done |
| Score from `evaluate.py` | Organiser file in `FULL_CODE/reference/r5_pack/`, never edited | Done |
| Precision statement | Locked fold, on every brief and in the README | Done |
| Stretch: one incident shown once | `r5/product/association.py`, Incident Explorer page | Done |
| Dashboard | `FULL_CODE/r5_app.py` (8 pages) | Done |

(`r5/` means `FULL_CODE/src/feedback_engine/r5/`.)

## 3. Architecture and data flow

```
data/ (6 organiser CSVs, git-ignored)
  └─ r5/io.py            loads and checks every file from the --feedback folder only
      ├─ r5/taxonomy.py  owners, severity floors, actionable categories (from issue_taxonomy.csv only)
      ├─ r5/attribution.py  two store-matching functions: an exact copy of the evaluator's evidence rule,
      │                     and a cautious word-boundary version for display
      ├─ r5/features.py + r5/heads.py   TF-IDF features → issue / severity / actionable heads
      │     └─ scripts/r5/phase2_classifier.py final → submission/R5_predictions.csv
      ├─ r5/detector/     per week: drop rows after Sunday → retrain on labels still present → predict →
      │                   expected counts per store and type → score → evidence gate → at most 3 flags
      │     └─ FULL_CODE/detect.py (the submitted command) → scripts/r5/make_flags.py → R5_emerging_flags.csv
      └─ r5/product/view_model.py   one weekly view-model
            ├─ pdf.py          five one-page regional briefs
            ├─ app.py          Streamlit dashboard (8 pages)
            ├─ association.py  cross-channel incident cards (a link table; never removes rows)
            └─ safety.py       deterministic safety word list as a second opinion
settings: FULL_CODE/configs/r5/detector.json, product.json (on-site changes without code edits)
```

## 4. Tech stack

Versions are as installed in the project environment (verified, 2026-12-18).

| Component | Version | Used for |
|---|---|---|
| Python | 3.11.18 | Everything (`requires-python >= 3.11`) |
| pandas | 3.1.2 | Data handling |
| NumPy | 2.4.6 | Numerics |
| SciPy | 1.17.1 | Detector tail probabilities (Gamma–Poisson) |
| scikit-learn | 1.9.1 | TF-IDF, logistic regression, calibrated LinearSVC, Complement NB |
| Streamlit | 1.68.0 | Dashboard |
| ReportLab | 5.1.3 | One-page PDF briefs |
| PyYAML | 6.0.4 | Safety word lists (dashboard only) |
| pytest | 9.2.0 | Tests |
| ruff | 0.17.8 | Lint and format |
| GitHub Actions | n/a | CI on `main` and `r5/**` branches |

- **Detector runtime dependencies:** only pandas, NumPy, SciPy and scikit-learn.
- **No downloads:** no model file is downloaded or committed. Every model is trained at run time from
  `feedback_labels_train.csv`, and the detector needs no network.

## 5. Phase-by-phase log

All phases were built on the `r5/migration` branch. Each was tested in a fresh clone with the merge applied,
passed CI, and was then merged into `main` with `--no-ff`. Individual commits are kept.

| Phase | What was done | Merge into `main` |
|---|---|---|
| 0. Ground truth | Organiser files copied with SHA-256 manifest; data audit; baseline reproduced; audit and build plan | 7e42755 |
| 1. Layout and contracts | `FULL_CODE/` layout; data loader; taxonomy; store attribution with evaluator parity; submission validators | 6206bcd |
| 2. Classifier | Chronological validation harness; classifier heads; dev-fold selection; locked fold; `R5_predictions.csv` | efe934b |
| 3. Detector | Weekly causal detector; injection bench; `detect.py`; `R5_emerging_flags.csv` | df764b3 |
| 3.1 + 4. Detector correction, product | EX-1 diagnostic; novel-text bench; evidence threshold 0.7 → 0.5; view-model, PDFs, dashboard, safety queue | ad5933f |
| 4.4 Stretch | Cross-channel incident association with validation | ca74d12 |
| 5. Packaging | Zip builder, offline zip rehearsal, README accuracy review (every command re-run from a fresh clone), demo script, judge Q&A | acf8675 |
| 6. On-site readiness | Settings files; six configuration-only drills; on-site playbook; reviewer guide; lint and format pass | 3e75ae2 |

- **History:** `main` has 76 commits, authored by AdhityaSreenivas (64) and S.Alshadh (12, GitHub account
  alshadnjr).
- **Contributor display:** GitHub's contributor data lists exactly these two accounts. The repository front
  page still shows an older cached contributor list.

## 6. Data audit (verified)

Source: `FULL_CODE/experiments/r5/phase0/data_audit.json`. All 8 acceptance checks pass: unique ids, valid
timestamps, valid store ids, labels join, labels only in training weeks, every class labelled, calendar on
Mondays, and no label below its policy floor.

- **Feedback:** 39,769 rows from 2026-03-30 to 2026-09-27.
  - By channel: in_app 13,340, online_review 9,602, call_centre_ticket 8,480, staff_shift_note 8,347.
  - 10,999 rows have no store_id. Of those, 3,652 name exactly one store locality in the text, and none
    names more than one.
  - Weekly volume is 1,400–1,650, except week 20, which has 1,989 (a chain-wide wave).
- **Stores:** 60, in five regions (South 14, West 13, North 13, Central 11, East 9) and three formats
  (Market 26, Express 20, Hyper 14). No duplicate or nested localities.
- **Labels:** 3,000 rows from weeks 1–13, covering all 33 classes.
  - By severity: low 1,696, medium 743, high 520, critical 41.
  - Actionable: 1,776.
- **Organiser baseline, reproduced** (`phase0/score_baseline.json`): primary **0.4808**, classification
  0.5791, lead 0.3333.

## 7. Classifier

### Method

- **Features:** TF-IDF on normalised text, using only the customer's turns in call transcripts.
- **Issue type:** an ensemble of logistic regression (C = 30), calibrated LinearSVC and Complement Naive
  Bayes.
- **Severity:** a class-balanced logistic regression (C = 16). The taxonomy's severity floor is then
  applied.
- **Actionable:** a model with threshold 0.4, combined with rules: a non-issue type is never actionable,
  and a store-level issue needs a known store.
- **Identical texts:** they always take the same issue type (exact-text propagation).

### How the configuration was chosen

- **Development folds:** train on weeks 1–7 and test on 8–9 (dev A); train on 1–9 and test on 10–11
  (dev B).
- **Rule:** a challenger is kept only if it beats the base model on **both** folds. Seven challengers won,
  and their combination won on both folds.
- **Locked fold:** train on weeks 1–11 and test on 12–13. It was run **once**, on the chosen
  configuration, and nothing was tuned afterwards.

### Results (estimated, out-of-fold)

Sources: `phase2/dev_summary.json`, `phase2/dev/*.json`, `phase2/locked_fold.json`.

| Fold | Model | Issue macro-F1 | Severity weighted F1 | Actionable F1 | Composite |
|---|---|---|---|---|---|
| Dev A (518 records) | Base (LR) | 0.8746 | 0.8514 | 0.9567 | 0.8893 |
| Dev A | Selected | 0.8842 | 0.8926 | 0.9685 | **0.9074** |
| Dev B (482 records) | Base (LR) | 0.8551 | 0.8925 | 0.9630 | 0.8914 |
| Dev B | Selected | 0.8906 | 0.9202 | 0.9702 | **0.9179** |
| **Locked (475 records, run once)** | Selected | **0.9247** | **0.9431** | **0.9762** | **0.9422** |

Composite = 0.5 × issue macro-F1 + 0.25 × severity weighted F1 + 0.25 × actionable F1, as in `evaluate.py`.
The organiser baseline scores 0.5791 on the same composite, measured on the training labels.

**Precision statement, locked fold:**

| Records | Count | Truly actionable |
|---|---|---|
| Marked actionable | 274 | 97.45% |
| Marked actionable and high or critical | 70 | 98.57% |

The model found 89.0% of the true high-or-critical records.

**Severity recall, locked fold (exact level):**

| True severity | Recall |
|---|---|
| High | 86.75% |
| Critical | 37.5% (3 of 8; the other 5 were predicted high) |

Across the two development folds and the locked fold together, 9 of 19 true critical records were
predicted exactly critical. Critical is the weakest output, so safety review is driven by the taxonomy's
high-floor types, not by the critical label alone.

**Issue-type F1 per class, locked fold:**

| Range | Classes |
|---|---|
| 1.00 | IT05, IT17, IT18, IT19, IT20, IT25, IT29, NI03 |
| 0.95–0.99 | IT01 0.966, IT02 0.963, IT21 0.960, IT23 0.981, IT24 0.960, IT26 0.966, IT27 0.955, IT28 0.963, NI01 0.971, NI02 0.980 |
| 0.85–0.94 | IT03 0.882, IT06 0.889, IT07 0.889, IT12 0.900, IT13 0.923, IT15 0.895, IT16 0.903, IT22 0.889, IT30 0.857 |
| Below 0.85 | IT04 0.800, IT08 0.800, IT09 0.815, IT10 0.842, IT11 0.750, IT14 0.818 |

**In-sample (not an estimate):** the submitted model is trained on all 3,000 labels. Scored on those same
labels it gets 1.0, which is memorisation (`phase2/final_in_sample.json`).

## 8. Weekly emerging-issue detector

### Method

1. Drop every row created after the as-of Sunday.
2. Retrain the classifier on the labels still present, so a replay of the public weeks is walk-forward.
3. Predict every row.
4. Attribute rows to stores using the evaluator's exact rule.
5. Count records per store, issue type and week.
6. Score each count with:
   - a Gamma–Poisson tail probability against an expected count (footfall exposure × the chain rate of the
     type, shrunk toward the store's own 8-week history);
   - a two-week ramp term;
   - a soft down-weight when the same type rises chain-wide (computed without the store itself);
   - small bonuses when the records come from several channels or several days.
7. Keep only candidates with at least 2 records predicted at confidence 0.5 or more (the evidence gate).
8. Take the top 3 a week; repeat flags for the same store and type need clearly stronger evidence.
9. Break ties by store name, never by id, so a disguised copy of the data gives the same flags.

Every setting is in `FULL_CODE/configs/r5/detector.json`.

### Results on injected incidents (estimated)

- **Why a synthetic bench:** the three scored incidents are hidden, and the single public example is too few
  to tune on.
- **How the incidents are built:**
  - They are injected into copies of the hidden-period stream: single-store bursts, ramps, multi-store
    spreads, cross-channel copies, and small and large stores.
  - Half of them come with a chain-wide decoy wave.
  - Each is scaled so the naive rule fires 1–6 weeks after onset.
  - Each is scored with the organiser's lead rule: incident score = (lead + 2) / 6, where matching the
    naive detector = 0.333.

| Bench and seeds | Setting | Mean incident score | Mean lead (weeks) | Flagged | With decoy wave | Decoy flags per scenario |
|---|---|---|---|---|---|---|
| First bench (familiar texts), tuning seeds 1–36 | 0.7 evidence threshold (selected) | 0.495 | +0.97 | 29/36 | 0.357 | 0.79 |
| First bench, held-out seeds 1001–1036 (**spent**) | 0.7 | 0.472 | +0.83 | 31/36 | 0.458 | 0.50 |
| Novel-text bench, tuning seeds 1–36 | 0.7 (previous) | 0.366 | +0.19 | 23/36 | 0.226 | 0.50 |
| Novel-text bench, tuning seeds 1–36 | **0.5 (adopted)** | 0.444 | +0.67 | 25/36 | 0.274 | 0.43 |
| **Novel-text bench, fresh held-out seeds 2001–2036 (run once)** | 0.7 (previous) | 0.417 | +0.50 | 28/36 | 0.417 | 0.56 |
| **Novel-text bench, fresh held-out seeds 2001–2036 (run once)** | **0.5 (adopted)** | **0.491** | **+0.94** | **31/36** | **0.542** | **0.50** |
| Novel-text bench, fresh held-out | Safety boost (not adopted) | 0.403 | +0.42 | 27/36 | 0.427 | 0.56 |

Sources: `phase3/tuning.json`, `heldout.json`, `tuning_v2.json`, `heldout_v2.json`.

- **Why there are two benches:** the first bench reused texts the classifier had trained on, which made it
  overconfident. The novel-text bench withholds those labels.
- **The first held-out set is reported as spent.**
- **By incident kind** (adopted setting, fresh held-out):

  | Kind | Incident score |
  |---|---|
  | Express (small) store | 0.694 |
  | Ramp | 0.528 |
  | Hyper (large) store | 0.500 |
  | Cross-channel | 0.444 |
  | Burst | 0.389 |
  | Spread | 0.389 |

  Large stores dropped from 0.611 with the old threshold.

### Results on the public data (verified with the untouched evaluator; in-sample classification)

Sources: `phase3/score_public.json`, `phase3/EX1_DIAGNOSTIC.md`.

- **EX-1** (the public worked example): flagged on 2026-05-11, one week before the naive detector
  (lead **+1**, incident score 0.5). The lead was 0 before the Phase 3.1 fix; +2 was the best possible from
  the data.
- **Flags:** 36 flags in the 13 scored weeks, 2.77 a week, so there is no flooding penalty (flood factor
  1.0). All 36 are valid and none is rejected.
- **Primary score:** 0.800 (lead score 0.5, classification 1.0 in-sample). **Not an estimate.**
- **Flag precision:** the evaluator reports 0.056 here. The public data holds only one incident, so almost
  every flag is, by construction, not that incident. This number says little about the hidden incidents.

### Evidence validity and runtime

- **Evidence validity (estimated, `phase3/evidence_oof.json`):** the organisers check cited evidence against
  the **true** labels. Using 5-fold out-of-fold precision by confidence band, about **99.9%** of our cited
  evidence is expected to pass. No flag has an estimated pass chance below 0.9. Precision by band:

  | Confidence | Precision |
  |---|---|
  | 0.5–0.7 | 0.983 |
  | 0.7–0.9 | 0.999 |
  | 0.9 and above | 1.000 |

- **Runtime (verified, `phase3/cli_run_log.json`):** 10.9 seconds a week on average, 15.4 at most, over all
  26 weeks. The organiser limit is 10 minutes a week.

## 9. Product

- **One weekly view-model** feeds both the PDFs and the dashboard, and a test checks every number in each
  PDF table against it.
- **Regional brief (one page × 5):**
  - top 5 issues, ranked by actionable records per 1,000 weekly footfall × mean severity weight (low 1,
    medium 2, high 4, critical 8), with a trend against last week (UP / DOWN beyond ±20%, NEW);
  - two masked quotes per issue;
  - affected stores;
  - the region's detector flags and P1 safety items;
  - the precision statement and the escalation rule.

  Every PDF is checked to be exactly one page.
- **Escalation rule:**
  - **P1 safety review:** a record in a high-floor type with severity at least high, or any record predicted
    critical. One record is enough, and it stays Unverified until a person confirms it. The "same day"
    target is our recommendation, not an organiser requirement.
  - **P2:** a detector flag.
  - **P3:** the regional top 5.
- **Dashboard, 8 pages:**
  - Regional Brief (with PDF download)
  - Emerging Issues (why each flag was raised)
  - Safety Review Queue
  - Team Action Queues
  - Incident Explorer
  - Store Network
  - Model & Evaluation Lab
  - As-of Replay: reruns the detector live and reported "Identical to the submitted flags".
- **Safety word list:** the existing deterministic list runs as a second opinion and never changes a
  prediction.
- **Masking:** personal details (emails, phone numbers, long numbers, self-introduced names) are masked
  in quotes.
- **Incident association (stretch goal):**
  - Records that look like the same incident become cards listing every feedback id, labelled probable or
    possible, never confirmed.
  - It reads nothing after the as-of Sunday and removes no rows.
  - **Blinded check (estimated; judged by the AI assistant that built the system, blinded to the link
    state, not by a person),** `phase4/association_manual_sample.json`:

    | Link type | Judged the same incident |
    |---|---|
    | Probable | 23 of 28 (3 unclear) |
    | Possible | 6 of 30 (10 unclear) |
    | Unlinked, same store and issue | 0 of 20 |

  - **Injected copies (estimated),** `phase4/association_bench.json`: 88.4% of 829 known copy pairs were
    linked as probable or exact. 76.3% of probable or exact links touching injected records were true copy
    pairs.

## 10. Compliance with the organiser rules (verified by tests, except the last item)

- **Causality (as-of):**
  - A feedback file cut at the Sunday gives identical flags.
  - Adding future rows changes nothing.
  - The submitted flags file equals the command run week by week.

  Tests: `test_detector_core.py`, `test_detector_cli.py`.
- **Disguised copy:**
  - With ids remapped, dates shifted by whole weeks and rows shuffled, the 13 scored weeks give the same
    flags once the mapping is reversed.
  - A fresh injected incident is caught on the disguised copy.
- **Offline:** the command test and the zip rehearsal run with the network blocked.
- **No hard-coded ids, dates or week numbers:** a test scans the runtime code for them.
- **Evaluator parity:**
  - 0 mismatches in 150,170 (record, store) pairs on the real data, and 150,148 on a disguised copy.
  - 0 mismatches on the baseline's 66 flags.
  - The same accept/reject decision as the evaluator on 24 file fixtures.
- **Organiser files untouched:** `evaluate.py` and `baseline/baseline.py` match their SHA-256 manifest.
  This was checked with `shasum -a 256 -c SHA256SUMS.txt` on 2026-12-18. No automated test covers it.

## 11. Test results (verified, 2026-12-18)

| Suite | Tests |
|---|---|
| RT-05 (`FULL_CODE/tests/r5`) | 101 |
| Pre-R5 system (`FULL_CODE/tests`) | 136 |
| **Total** | **237** |

| Where it ran | Result |
|---|---|
| Fresh clone of `main` with the Phase 6 merge, project environment | **236 passed, 1 skipped**. The skipped test needs the organiser pack folder beside the repository. |
| Fresh clone set up exactly as the README says (before Phase 6) | 221 passed, 8 skipped. 7 tests need the optional `[muril]` extra of the pre-R5 code. |
| GitHub Actions on `main` (3e75ae2) | Passed |

- **README commands:** every command in the README was re-run from a fresh clone. All succeeded.
  - Retraining and rebuilding the flags reproduced both submission files byte for byte.
  - Both detector benches reproduced their committed results.
- **On-site drills:** 8 tests (6 drills plus 2 settings checks), all passing in 92 seconds.

## 12. Code quality

- **Lint and format:** the RT-05 code (package, `detect.py`, dashboard, scripts, tests) passes
  `ruff check` and `ruff format`. The ruleset is pycodestyle, pyflakes, isort, pyupgrade, bugbear, simplify
  and ruff's own rules, with a line length of 120.
- **Documentation:** public functions and classes in the RT-05 package have docstrings and type hints.
- **Consistency:**
  - Organiser data is read in one place (`r5/io.py`).
  - The organiser's rules (attribution, evidence check, validators) are implemented once and tested for
    parity with `evaluate.py`.
  - All thresholds live in configuration dataclasses mirrored by JSON settings files.

## 13. On-site readiness

Six drills, each done by editing a data or settings file only, each proven by a test (see
`FULL_CODE/docs/r5/ONSITE_PLAYBOOK.md`):

| Drill | What to edit | Test time |
|---|---|---|
| New issue category | Taxonomy row (plus labels) | 30 s |
| Owner or severity-floor change | Taxonomy | 15 s |
| Flag budget or evidence threshold | `detector.json` | 16 s |
| New channel | Nothing | 15 s |
| New store in a new region | Store master | 14 s |
| Brief top-N or quotes | `product.json` | 1 s |

## 14. Submission status

- **Zip:** `dist/ZE2K26264_R5.zip`, built from `main` at 3e75ae2 through a fresh clone.
  - 1,310,603 bytes, 319 files.
  - SHA-256 `375ca7cf03c67aed3432b9b282ffce135f2eca862603fd62c457a9ceb352d4e8`.
  - Top level: `README.md`, `.gitignore`, `submission/`, `FULL_CODE/` only.
- **Offline rehearsal (verified):**
  - Unzipped into a temporary folder with the data added, and the submitted command run for all 26 weeks
    with the network blocked and the code loaded only from the unzipped copy.
  - 75 flags rebuilt, **identical** to the submitted file; 15.7 seconds a week at most.
  - The untouched evaluator ran cleanly (36 valid flags in the scored weeks, lead 0.5).
- **Not uploaded.** Submission is the owner's step.
- **Note:** the zip was built before this report was added. It contains everything except this file.
  Rebuilding it from the latest `main` adds this file.

## 15. Known weaknesses and limitations

- **Hidden-split score unknown.** The detector estimate comes from synthetic incidents; the three hidden
  incidents may be shaped differently.
- **Critical severity recall is low** (about half across all folds).
- **Detector weak spots:** large (Hyper) stores, short bursts and multi-store spreads. Chain-wide decoy
  waves still take about half a flag in their week.
- **Briefs use in-sample predictions:** they use the submitted predictions, which are in-sample on the
  public weeks. The detector itself is strictly causal.
- **Dashboard review statuses** are kept for the browser session only.
- **The safety word list** is noisy on Tamil and Hindi text, which is why it only adds "possible" items.
- **The association check was judged by the AI assistant,** not a person. The blind sheet is committed for a
  human review.
- **Rule 12 of the Participant Coding Guidelines** (README contents) has not been published. The README
  follows the organiser pack's list.
- **The older pre-R5 dashboard and briefs** in `FULL_CODE/src/feedback_engine/dashboard` and `reporting` use
  the old schema and synthetic demo data. The RT-05 product is `r5/product/`.

## 16. Open items

- **Upload `ZE2K26264_R5.zip`:** the owner's step, after a final rebuild from `main` if anything changes.
- **Contributor display:** GitHub's front-page list still shows an older cached list. GitHub's contributor
  data already lists only AdhityaSreenivas and alshadnjr, so no history change is needed. If the cache does
  not refresh, GitHub Support can refresh it.
- **README check against rule 12** once it is published.
- **Optional:** a person reviews the association blind sheet.
