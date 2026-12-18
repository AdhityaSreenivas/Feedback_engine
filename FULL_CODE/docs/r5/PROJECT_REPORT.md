# Feedback Engine for RT-05 (Voice of Store): project report

Team ZE2K26264 · revised 2026-12-18 after the final independent audit, and again after the master audit of
branch `feat/role-personas` (section 18) · repository
`AdhityaSreenivas/Feedback_engine`

Every number here comes from a file committed in this repository (named next to it) or from a run done on
2026-12-18. Each result is labelled:

- **Verified:** measured directly and reproducible from this repository.
- **Estimated:** out-of-fold or held-out, so it predicts unseen data, with some error.
- **Unknown:** cannot be measured before the organisers score the hidden labels.

No hidden labels were used, and no hidden-test performance is claimed. The organiser files `evaluate.py`
and `baseline.py` are unchanged. The locked-fold result is the untouched confirmation result from
Phase 2. The audit re-ran the same configuration only to get per-row predictions, and checked that it
gives the same score.

## 1. Executive summary

- **What it is:** a system that turns 39,769 store feedback records (four channels; English, Hinglish,
  and transliterated Tamil and Marathi) into four things:
  - labelled records, routed to an owner with a severity;
  - early warnings of problems starting at a single store;
  - one-page weekly briefs for each of the five regions;
  - a dashboard for the head-office teams.
- **All RT-05 deliverables are built,** including the stretch goal. That goal is met by **linking**
  records that look like the same incident; nothing is deleted. The submission zip is built and rehearsed
  offline. It has **not** been uploaded.
- **Classifier (estimated):** composite **0.942** on the locked chronological fold, which was scored once.
  On the same rows the organiser baseline scores **0.581**.
- **Precision statement (estimated, locked fold):** 97.45% of the 274 records marked actionable were truly
  actionable; 98.57% of the 70 also marked high or critical.
- **P1 safety queue (estimated, locked fold):**
  - 96.4% of queued records are truly high or critical.
  - The queue catches 58.2% of all true high/critical records, and all 8 true critical ones.
- **Detector (estimated):**
  - With the current settings, on three fresh sets of synthetic incidents never used for tuning, the mean
    incident score is **0.505, 0.412 and 0.366: 0.43 on average, range 0.37 to 0.51.** Matching the naive
    detector scores 0.333. (An earlier set scored 0.491 before the minimum score was added.) The advantage
    over the naive rule is real but smaller and less stable than the single best set suggested.
  - On the public incident EX-1 it flags one week before the naive detector.
- **Change made in the audit:** the detector now needs a minimum score of 4.0 per flag. On fresh seeds it
  lost no lead, and it removed 9 of the 75 weakest flags on the real data.
- **Hidden-split score: unknown.** The public-data primary score of 0.800 is **not** an estimate, because
  its classification part is measured on the training labels.
- **Tests (verified):** see section 18 for the current suite on `feat/role-personas` (**396 passed, 0 failed, 0 skipped**).
  The older fresh-clone result (229 passed, 8 skipped of 237) predates the dashboard and persona work.
- **Multi-user (new, optional, behind `ENABLE_PERSONAS`):** role-based sign-in with six role dashboards and a
  judge demo account; access enforced in the data layer; audit log. It is a demo-grade local system, not an
  enterprise identity system (section 18).
- **Master audit change to an official file:** identical texts now always get one issue type. 3 of 39,769
  predictions changed; the 66 flags are unchanged except one reported confidence (section 18).

## 2. Problem and deliverables

RT-05 asks for:

- a classifier;
- a weekly emerging-issue detector;
- routing with a stated escalation rule;
- one-page regional briefs;
- a score from the organiser's `evaluate.py`;
- a precision statement;
- optionally, showing one incident only once.

It is scored as `0.6 × classification + 0.4 × lead score`, which is 20% of judging.

| Deliverable | Where it lives | Status |
|---|---|---|
| Classifier: issue type, severity, actionable | `r5/heads.py`, `r5/features.py` → `submission/R5_predictions.csv` (39,769 rows) | Done |
| Weekly emerging-issue detector | `FULL_CODE/detect.py`, `r5/detector/` → `submission/R5_emerging_flags.csv` (66 flags), `submission/detector_cmd.txt` | Done |
| Routing and escalation rule | Owners and floors from `issue_taxonomy.csv`; P1/P2/P3 rule in `r5/product/view_model.py` | Done |
| One-page brief per region | `r5/product/pdf.py`; samples in `FULL_CODE/docs/r5/sample_briefs/` | Done |
| Score from `evaluate.py` | Organiser file in `FULL_CODE/reference/r5_pack/`, never edited | Done |
| Precision statement | Locked fold; on every brief and in the README | Done |
| Stretch: one incident shown once | `r5/product/association.py` links records into incident cards (Incident Explorer page). It is **not** deletion and not complete deduplication: every record stays in predictions, flags and counts | Done |
| Dashboard | `FULL_CODE/r5_app.py` (8 pages) | Done |

(`r5/` means `FULL_CODE/src/feedback_engine/r5/`.)

**RT-05 code versus legacy code.** The RT-05 system is:

- the `r5` package;
- `FULL_CODE/detect.py` and `FULL_CODE/r5_app.py`;
- `FULL_CODE/scripts/r5/`, `FULL_CODE/tests/r5/` and `FULL_CODE/docs/r5/`.

Everything else under `FULL_CODE/` is the earlier pre-R5 system, built before the organiser data existed.
Each of its documents is marked legacy. The only part the RT-05 product reuses is the safety word list,
which serves as a second opinion. `FULL_CODE/AGENTS.md` maps the repository for AI reviewers.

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
      │                   expected counts per store and type → score → evidence gate → score ≥ 4.0 →
      │                   at most 3 flags
      │     └─ FULL_CODE/detect.py (the submitted command) → scripts/r5/make_flags.py → R5_emerging_flags.csv
      └─ r5/product/view_model.py   one weekly view-model
            ├─ pdf.py          five one-page regional briefs
            ├─ app.py          Streamlit dashboard (8 pages)
            ├─ association.py  cross-channel incident cards (a link table; never removes rows)
            └─ safety.py       deterministic safety word list as a second opinion
settings: FULL_CODE/configs/r5/detector.json, product.json (on-site changes without code edits)
```

## 4. Tech stack

Versions are as installed (verified, 2026-12-18).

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
- **Optional extra:** `[muril]` (PyTorch, transformers) belongs to the legacy code only. RT-05 never uses
  it.

## 5. Phase-by-phase log and git history

All work was done on `r5/migration`. Each phase was tested in a fresh clone with the merge applied, passed
CI, and was merged into `main` with `--no-ff`. Individual commits are kept.

| Phase | What was done | Merge into `main` |
|---|---|---|
| 0. Ground truth | Organiser files copied with a SHA-256 manifest; data audit; baseline reproduced; plan | 7e42755 |
| 1. Layout and contracts | `FULL_CODE/` layout; loader; taxonomy; store attribution with evaluator parity; validators | 6206bcd |
| 2. Classifier | Chronological validation; classifier heads; dev-fold selection; locked fold; `R5_predictions.csv` | efe934b |
| 3. Detector | Weekly causal detector; injection bench; `detect.py`; flags file | df764b3 |
| 3.1 + 4. Detector correction, product | EX-1 diagnostic; novel-text bench; evidence threshold 0.7 → 0.5; view-model, PDFs, dashboard, safety queue | ad5933f |
| 4.4 Stretch | Cross-channel incident association with validation | ca74d12 |
| 5. Packaging | Zip builder, offline zip rehearsal, README accuracy review, demo script, judge Q&A | acf8675 |
| 6. On-site readiness | Settings files; six drills; playbook; reviewer guide; lint and format pass | 3e75ae2 |
| First project report | This report's first version | 253f026 |
| Final audit | This revision: the audit items in section 15, min_score 4.0, AGENTS.md, legacy-doc banners | see the release record (section 14) |

**3e75ae2 versus 253f026:**

- 3e75ae2 is the Phase 6 merge. The first zip was built from it.
- 253f026 is the merge of the first version of this report, made after that zip. That zip therefore did
  not contain the report.
- The final zip is rebuilt from the latest `main` after this audit.

**Authors (verified on `origin`, 2026-12-18):**

- Every commit on the remote branches is authored by AdhityaSreenivas or S.Alshadh (GitHub account
  alshadnjr). One AdhityaSreenivas commit was committed through GitHub's web interface.
- No commit on any remote branch carries a Claude or other AI co-author trailer.
- Two local backup branches from the earlier attribution clean-up still hold such trailers. They were
  never pushed.
- History was not rewritten, and the genuine commits by S.Alshadh are kept as they are.
- Future commits use the AdhityaSreenivas identity. A local commit-msg hook strips co-author trailers.
- GitHub's contributor data lists exactly these two accounts. The repository front page still shows an
  older cached list.

## 6. Data audit (verified)

Source: `FULL_CODE/experiments/r5/phase0/data_audit.json`. All 8 acceptance checks pass.

- **Feedback:** 39,769 rows from 2026-03-30 to 2026-09-27.
  - By channel: in_app 13,340, online_review 9,602, call_centre_ticket 8,480, staff_shift_note 8,347.
  - 10,999 rows have no store_id; 3,652 of those name exactly one store locality in the text.
  - Weekly volume is 1,400–1,650, except week 20 with 1,989 (a chain-wide wave).
- **Stores:** 60, in five regions (South 14, West 13, North 13, Central 11, East 9) and three formats
  (Market 26, Express 20, Hyper 14).
- **Labels:** 3,000 rows from weeks 1–13, covering all 33 classes.
  - By severity: low 1,696, medium 743, high 520, critical 41.
  - Actionable: 1,776.
- **Organiser baseline, reproduced on all public labels** (`phase0/score_baseline.json`): primary
  **0.4808**, classification 0.5791, lead 0.3333.

## 7. Classifier

### Method

- **Features:** TF-IDF on normalised text, using only the customer's turns in call transcripts.
- **Issue type:** an ensemble of logistic regression (C = 30), calibrated LinearSVC and Complement Naive
  Bayes.
- **Severity:** a class-balanced logistic regression (C = 16). The taxonomy's severity floor is then
  applied.
- **Actionable:** a model with threshold 0.4, plus rules: a non-issue type is never actionable, and a
  store-level issue needs a known store.
- **Identical texts** always take the same issue type.

### How the configuration was chosen

- **Development folds:** train on weeks 1–7 and test on 8–9 (dev A); train on 1–9 and test on 10–11
  (dev B). A challenger was kept only if it beat the base model on **both** folds.
- **Locked fold:** train on weeks 1–11 and test on 12–13. It was run once on the chosen configuration,
  and nothing was tuned afterwards. The audit did not tune anything either.

### Results (estimated, out-of-fold), with the organiser baseline on the same rows

Sources: `phase2/dev_summary.json`, `phase2/locked_fold.json` and `audit/classifier.json`
(`scripts/r5/audit_final.py classifier`).

The baseline is rule-based and has **no training**, so it is scored directly on each fold's test rows,
with the same metric code (the evaluator's own `score` function).

| Fold (test rows) | Model | Issue macro-F1 | Severity weighted F1 | Actionable F1 | Composite |
|---|---|---|---|---|---|
| Dev A (518) | Organiser baseline | 0.5788 | 0.4424 | 0.7813 | 0.5953 |
| Dev A | Our base model (LR) | 0.8746 | 0.8514 | 0.9567 | 0.8893 |
| Dev A | Selected | 0.8842 | 0.8926 | 0.9685 | **0.9074** |
| Dev B (482) | Organiser baseline | 0.5476 | 0.4447 | 0.7281 | 0.5670 |
| Dev B | Our base model (LR) | 0.8551 | 0.8925 | 0.9630 | 0.8914 |
| Dev B | Selected | 0.8906 | 0.9202 | 0.9702 | **0.9179** |
| **Locked (475, run once)** | Organiser baseline | 0.5670 | 0.4562 | 0.7326 | **0.5807** |
| **Locked** | Selected | **0.9247** | **0.9431** | **0.9762** | **0.9422** |

Composite = 0.5 × issue macro-F1 + 0.25 × severity weighted F1 + 0.25 × actionable F1. On all 3,000 public
labels the baseline scores 0.5791. Our model cannot be scored fairly on those, because it trains on them.

### Three different safety measures (locked fold; report only; no model change)

Source: `audit/classifier.json`.

| Measure | Value | What it means |
|---|---|---|
| Actionable precision (precision statement) | **97.45%** (267 of 274) | Records we mark actionable that truly are |
| Exact critical recall | **37.5%** (3 of 8) | True critical records predicted exactly "critical"; the other 5 were predicted high |
| P1 queue precision | **96.4%** (53 of 55) | Records in the P1 safety queue that are truly high or critical |
| P1 queue recall, true high/critical | **58.2%** (53 of 91) | True high/critical records that reach the P1 queue |
| P1 queue recall, true critical | **100%** (8 of 8) | Every true critical record reaches the P1 queue |
| P1 queue recall against the same rule on true labels | **88.1%** (52 of 59) | Records that would be P1 if their true type and severity were known |

- **Why P1 misses 42% of true high/critical records.** P1 takes records in a type whose taxonomy floor is
  high, plus anything predicted critical. Of the 38 missed records:
  - 31 are in lower-floor types (for example IT11 equipment and IT03 staff). They go to the owner queues
    (P3) by design.
  - 7 are in high-floor types but were predicted as another type: 5 IT08 safety hazards, 1 IT04 and
    1 IT16. These are the classifier misses that matter most for safety.
- **Comparison:** the evaluator's own figure, recall of true high/critical among records marked
  actionable and high/critical, is 89.0%.
- **Baseline on the same rows:**
  - P1 precision 66.1%, recall 45.1%;
  - actionable precision 65.7%;
  - exact critical recall 50% (4 of 8).
- **Critical recall over time:** across dev A, dev B and locked together, 9 of 19 true critical records
  were predicted exactly critical.

**Issue-type F1 per class (locked fold):**

| Range | Classes |
|---|---|
| 1.00 | IT05, IT17, IT18, IT19, IT20, IT25, IT29, NI03 |
| 0.95–0.99 | IT01 0.966, IT02 0.963, IT21 0.960, IT23 0.981, IT24 0.960, IT26 0.966, IT27 0.955, IT28 0.963, NI01 0.971, NI02 0.980 |
| 0.85–0.94 | IT03 0.882, IT06 0.889, IT07 0.889, IT12 0.900, IT13 0.923, IT15 0.895, IT16 0.903, IT22 0.889, IT30 0.857 |
| Below 0.85 | IT04 0.800, IT08 0.800, IT09 0.815, IT10 0.842, IT11 0.750, IT14 0.818 |

**In-sample (not an estimate):** the submitted model is trained on all 3,000 labels. On those same labels
it scores 1.0, which is memorisation.

## 8. Weekly emerging-issue detector

### Method

1. Drop every row created after the as-of Sunday.
2. Retrain the classifier on the labels still present, so a replay of the public weeks is walk-forward.
3. Predict every row.
4. Attribute rows to stores with the evaluator's exact rule.
5. Count records per store, issue type and week.
6. Score each count with:
   - a Gamma–Poisson tail probability against a footfall-adjusted expected count, shrunk toward the
     store's own 8-week history;
   - a two-week ramp term;
   - a soft down-weight when the same type rises chain-wide;
   - small bonuses for several channels or several days.
7. Keep only candidates that have at least 2 records predicted at confidence ≥ 0.5, **and a score of at
   least 4.0** (`min_score`, new in the final audit).
8. Take at most 3 a week. Repeat flags need clearly stronger evidence. Ties are broken by store name,
   never by id.

All settings are in `FULL_CODE/configs/r5/detector.json`.

### Injected-incident benches (estimated)

- **Why a synthetic bench:** the three scored incidents are hidden, and one public example is too few to
  tune on.
- **How the incidents are built:**
  - They are injected into copies of the hidden-period stream.
  - Kinds: bursts, ramps, multi-store spreads, cross-channel copies, small and large stores.
  - Half come with a chain-wide decoy wave.
  - Each is scaled so the naive rule fires 1–6 weeks after onset.
  - Each is scored with the organiser's lead rule: incident score = (lead + 2) / 6, and matching the naive
    detector = 0.333.
- **Seed sets:**
  - The novel-text bench withholds the labels of the texts it paraphrases.
  - Each held-out set was scored once and is now spent.

| Bench and seeds | Setting | Mean incident score | Mean lead (weeks) | Flagged | Decoy flags per scenario |
|---|---|---|---|---|---|
| First bench, tuning 1–36 | evidence 0.7 | 0.495 | +0.97 | 29/36 | 0.79 |
| First bench, held-out 1001–1036 (**spent**) | evidence 0.7 | 0.472 | +0.83 | 31/36 | 0.50 |
| Novel-text, tuning 1–36 | evidence 0.7 | 0.366 | +0.19 | 23/36 | 0.50 |
| Novel-text, tuning 1–36 | evidence 0.5 | 0.444 | +0.67 | 25/36 | 0.43 |
| Novel-text, held-out 2001–2036 (**spent**) | evidence 0.7 | 0.417 | +0.50 | 28/36 | 0.56 |
| Novel-text, held-out 2001–2036 (**spent**) | evidence 0.5 (adopted in Phase 3.1) | **0.491** | **+0.94** | **31/36** | 0.50 |
| Novel-text, tuning 1–36 (audit) | evidence 0.5, min_score 4.0 | 0.444 | +0.67 | 25/36 | 0.43 |
| Novel-text, tuning 1–36 (audit) | evidence 0.5, min_score 5.0 (rejected) | 0.426 | +0.56 | 25/36 | 0.29 |
| **Novel-text, new fresh seeds 3001–3036 (audit, run once)** | evidence 0.5, min_score 0.0 | 0.5046 | +1.03 | 29/36 | 0.53 |
| **Novel-text, new fresh seeds 3001–3036 (audit, run once)** | **evidence 0.5, min_score 4.0 (adopted)** | **0.5046** | **+1.03** | **29/36** | 0.53 |

Sources: `phase3/tuning.json`, `heldout.json`, `tuning_v2.json`, `heldout_v2.json`,
`audit/min_score_tuning.json` and `audit/min_score_confirm.json`.

**By incident kind** (adopted setting, fresh seeds 3001–3036):

| Kind | Incident score |
|---|---|
| Cross-channel | 0.639 |
| Express (small) store | 0.583 |
| Ramp | 0.556 |
| Hyper (large) store | 0.556 |
| Burst | 0.361 |
| Spread | 0.333 |

Short bursts and multi-store spreads are the weakest kinds.

### Minimum score and alert quality (final audit, item 5)

- **The problem.** With `min_score = 0.0` the detector filled all 3 weekly slots in 25 of 26 weeks,
  quiet or not. The evaluator's flood factor does not penalise 3 or fewer flags a week, so a threshold
  cannot raise the official score. It can only improve the quality of operational alerts, at some risk to
  lead.
- **Real stream, before the change:**
  - Every emitted flag already had a score of at least 3.55.
  - In the 13 public weeks, 34 of 36 flags were not the one known incident. They are not necessarily
    false: the public data labels only one incident.
- **How the threshold was chosen.**
  - Candidates 4.0 and 5.0 and the adoption rule were declared in `scripts/r5/audit_min_score.py` before
    any run.
  - On tuning seeds 1–36:
    - 4.0 tied the current setting (0.444) with fewer flags;
    - 5.0 lost lead (0.426) and was rejected.
  - 4.0 was then run **once** on a new seed set, 3001–3036. It tied again (0.5046 both) with 2.6% fewer
    flags, so it was adopted.
  - The spent sets 1001–1036 and 2001–2036 were not reused.
- **Effect on the real stream:**
  - The flags file went from 75 to **66** flags; the 9 removed flags were the weakest.
  - No other flag changed.
  - Weeks now carry 0–3 flags: 1 week with 0, 3 with 1, 3 with 2, 19 with 3.
  - EX-1's flag (score 5.97) is kept.
- **Alert volume on the bench:** flags not on the injected incident are 2.47 a week (fresh seeds). They
  include real organic anomalies in the stream, so this is an upper bound on false alerts, not a false-alert
  rate.

### Public data (verified with the untouched evaluator; classification in-sample)

Sources: `phase3/score_public.json`, `phase3/EX1_DIAGNOSTIC.md`.

- **EX-1:** flagged 2026-05-11, one week before the naive detector (lead +1, incident score 0.5). The
  lead was 0 before Phase 3.1; +2 was the best possible.
- **Flags:** 28 flags in the 13 scored weeks, 2.15 a week, flood factor 1.0. All 28 are valid.
- **Primary score:** 0.800 (lead 0.5, classification 1.0 in-sample). **Not an estimate.**
- **Flag precision:** 0.071 (2 of 28 flags are on the single public incident). This says little about the
  hidden incidents.

### Evidence validity (estimated; audit item 4)

- **Why it matters.** The organisers check cited evidence against the **true** labels.
- **First estimate** (`phase3/evidence_oof.json`):
  - It used **shuffled stratified 5-fold** folds, so it is **not** an out-of-time estimate.
  - It gives 99.9%.
- **Out-of-time estimate** (`audit/evidence.json`):
  - Precision of a predicted issue type by confidence band, measured on the later weeks of the three
    chronological folds:

    | Confidence | Precision |
    |---|---|
    | Below 0.5 | 0.73 |
    | 0.5–0.7 | 0.98 |
    | 0.7–0.9 | 1.00 |
    | 0.9 and above | 1.00 |

  - Applied to the 66 submitted flags, about **99.9%** are expected to pass. The lowest single flag is 0.98.
- **Caveats:**
  - The hidden weeks lie up to 13 weeks after the last label, while the folds test 1–2 weeks ahead.
  - The calculation treats cited records as independent.
  - So 99.9% may be optimistic.

### Runtime (verified)

`phase3/cli_run_log.json`: 10.9 s a week on average, 15.4 s at most. The organiser limit is 10 minutes.

## 9. Product

- **One weekly view-model** feeds the PDFs and the dashboard, and a test checks that they agree.
- **Regional brief (one page × 5):**
  - top 5 issues by actionable records per 1,000 footfall × mean severity weight, with a trend;
  - two masked quotes per issue;
  - affected stores;
  - flags and P1 items;
  - the precision statement and the escalation rule.

  Each brief is checked to be exactly one page.
- **Escalation rule and what is measurable:**

  | Level | Rule | Operational precision |
  |---|---|---|
  | P1 safety review | A record in a high-floor type with severity at least high, or any record predicted critical; Unverified until a person confirms | **Measured** (locked fold): 96.4% precision, 58.2% recall of true high/critical, 100% of true critical (section 7) |
  | P2 emerging store issue | A detector flag | **Partly measurable.** On injected incidents, 29 of 36 were flagged (fresh seeds). Flags not on the injected incident run at 2.47 a week, an upper bound on false alerts. On public data 2 of 28 flags are on the one known incident. True P2 precision is **unknown** without labelled incidents |
  | P3 weekly operational | The regional top 5 | **Not measurable as a ranking:** there is no ground truth for "top issues". Its inputs are records marked actionable, with 97.45% precision (locked fold) |

  The "same day" P1 target is our recommendation, not an organiser requirement.
- **Dashboard, 8 pages:**
  - Regional Brief
  - Emerging Issues
  - Safety Review Queue
  - Team Action Queues
  - Incident Explorer
  - Store Network
  - Model & Evaluation Lab
  - As-of Replay
- **Masking:** personal details are masked in quotes. The safety word list is a second opinion only.
- **Incident association (stretch goal): linking, not deletion.**
  - Records that look like the same incident become cards listing every feedback id, labelled probable
    or possible, never confirmed.
  - Nothing is deleted, and it is not complete deduplication.
  - It reads nothing after the as-of Sunday.
  - **Blinded pair check, judged by an AI assistant, not a person** (`phase4/association_manual_sample.json`):

    | Link type | Judged the same incident |
    |---|---|
    | Probable | 23 of 28 (3 unclear) |
    | Possible | 6 of 30 (10 unclear) |
    | Unlinked, same store and issue | 0 of 20 |

    The judge was the AI assistant that built the system, blinded to the link state.
  - **Injected copies (estimated),** `phase4/association_bench.json`:
    - 88.4% of 829 known copy pairs were linked as probable or exact.
    - 76.3% of probable or exact links touching injected records were true copy pairs.

## 10. Compliance with the organiser rules

**Verified by tests:**

- **Causality:**
  - A file cut at the Sunday gives identical flags.
  - Adding future rows changes nothing.
  - The flags file equals the command run week by week.
- **Disguised copy:**
  - Ids remapped, dates shifted and rows shuffled give the same flags once the mapping is reversed.
  - A fresh injected incident is caught on the copy.
- **Offline:** the command runs with the network blocked.
- **No literals:** runtime code holds no ids, dates or week numbers.
- **Evaluator parity:**
  - 0 mismatches in 150,170 (record, store) pairs, and 150,148 on a disguised copy.
  - 0 mismatches on the baseline's 66 flags.
  - The same accept/reject decision as the evaluator on 24 file fixtures.

**Checked by hand, not by a test:** `evaluate.py` and `baseline/baseline.py` match their SHA-256 manifest.
Checked with `shasum -a 256 -c SHA256SUMS.txt` on 2026-12-18.

## 11. Test results (verified, 2026-12-18)

| Suite | Tests |
|---|---|
| RT-05 (`FULL_CODE/tests/r5`) | 101 |
| Legacy pre-R5 (`FULL_CODE/tests`) | 136 |
| **Total** | **237** |

**Canonical result:** a fresh clone installed exactly as README section 6 says (`python3.11 -m venv .venv`,
then `pip install -e "FULL_CODE[dev,dashboard]"`), with the six CSVs in `data/`.

| Setup | Result |
|---|---|
| **README install (canonical)** | **229 passed, 8 skipped** |
| Same plus the optional `[muril]` extra (PyTorch) | 236 passed, 1 skipped |

The 8 skipped tests:

| Count | Test | Reason |
|---|---|---|
| 7 | Legacy MuRIL tests (`tests/test_muril_encoder.py`, `tests/test_model_comparison.py`) | Need PyTorch from the `[muril]` extra |
| 1 | RT-05 test `tests/r5/test_submission_validators.py:145` | Compares against the organiser's sample predictions, which live in the organiser pack folder outside the repository |

- **Why earlier reports differed:**
  - "236 passed, 1 skipped" came from the development environment, which has `[muril]` installed.
  - "221 passed, 8 skipped" was the README install before the 8 Phase 6 drill tests existed.
- **README commands** were re-run from that fresh clone on 2026-12-18. All exited 0:
  - data audit;
  - baseline reproduction (0.480764);
  - classifier `dev` and `final`;
  - ruff;
  - legacy `make demo`;
  - briefs;
  - the detector command;
  - `make_flags.py`;
  - the evaluator.

  Both submission files were rewritten byte for byte; only timing fields changed in the experiment logs.
  The detector benches (15–30 minutes each) were re-run for this audit through the new audit scripts.
- **Final run:** the test output for the final release is in section 14.

## 12. Code quality

- **Lint and format:** the RT-05 code (package, `detect.py`, dashboard, scripts, tests) passes
  `ruff check` and `ruff format --check`. The ruleset is pycodestyle, pyflakes, isort, pyupgrade, bugbear,
  simplify and ruff's own rules, with a line length of 120.
- **Documentation:** public functions and classes have docstrings and type hints.
- **One implementation per rule:** organiser data is read in one place, and the organiser's rules are
  implemented once and tested for parity with `evaluate.py`.

## 13. On-site readiness

Six drills, each an edit to a data or settings file and each proven by a test (`ONSITE_PLAYBOOK.md`):

1. a new category;
2. an owner or floor change;
3. the flag budget or evidence threshold;
4. a new channel;
5. a new store or region;
6. the brief's top-N.

**What the drills do not prove (audit item 7, now in the playbook):**

- **New category.** It needs labelled examples. With 0 labels it is never predicted.

  Measured on dev fold B (`audit/newcategory.json`), with IT12 standing in for a new type:

  | Labelled examples | F1 |
  |---|---|
  | 0 | 0.00 |
  | 5 | 0.14 |
  | 10 | 0.56 |
  | 20 | 0.78 |
  | 35 | 0.80 |

  The drill test itself uses the best case of 57 relabelled examples. Plan for about 20 or more.
- **New channel.** It runs, but the model has no feature for an unseen channel, so classification uses
  the text alone. Two more things depend on the channel name:
  - only channels named "call…" get the transcript turn split;
  - the safety word list treats an unknown channel as an online review.

  Accuracy on a new channel cannot be measured without labels.

## 14. Submission status and release record

- **Zip:** `dist/ZE2K26264_R5.zip`, built by `make_zip.sh` from a fresh clone of the latest `main`.
  - It contains only `README.md`, `.gitignore`, `submission/` and `FULL_CODE/`.
  - It is **not uploaded**; submission is the owner's step.
- **Offline rehearsal** (`rehearse_zip.py`, extended in this audit):
  - unzip into a clean temporary folder and add the six CSVs;
  - block the network, and import code only from the unzipped copy;
  - run the submitted detector command for all 26 weeks, and check the flags file byte for byte;
  - retrain the classifier, and check `R5_predictions.csv` byte for byte;
  - record the SHA-256 of `detector_cmd.txt`;
  - run the untouched `evaluate.py`.
- **Why the release record is outside this file.** A file inside the zip cannot contain the zip's own
  hash, and this report is committed before the final merge. The final `main` commit SHA, the archive
  SHA-256, the rehearsal result and the final test output are therefore recorded in
  `dist/ZE2K26264_R5.release.json` and `dist/ZE2K26264_R5.rehearsal.json` beside the zip. They are also
  sent to the owner with this report.

## 15. Final audit: items and outcomes

| # | Item | Outcome |
|---|---|---|
| 1 | Test consistency | One canonical result (229 passed, 8 skipped, README install); the differences are explained (section 11) |
| 2 | Baseline on the same chronological folds | Locked 0.5807 vs ours 0.9422; dev A 0.5953 vs 0.9074; dev B 0.5670 vs 0.9179 (section 7) |
| 3 | Safety routing | P1 precision 96.4%, recall 58.2% of true high/critical and 100% of true critical; exact critical recall 37.5%; actionable precision 97.45%. No model change (section 7) |
| 4 | Evidence validation | The first estimate used shuffled folds; the out-of-time version gives the same 99.9%, with stated caveats (section 8) |
| 5 | Detector alert quality | `min_score` 4.0 adopted after tuning seeds and one fresh seed set; no lead lost; 75 → 66 flags (section 8) |
| 6 | Product claims | Association described as linking, not deletion; P1/P2/P3 measurability stated; AI-judged sample labelled (section 9) |
| 7 | On-site readiness | Playbook states the label and channel limits, with a label-count measurement (section 13) |
| 8 | Documentation | README clarified (status, RT-05 vs legacy, demo week corrected to EX-1's flag week 2026-05-11, every command re-run); AGENTS.md rewritten; 30 legacy documents marked; no Rule 12 compliance claimed |
| 9 | Git and release | Authors verified; 3e75ae2 vs 253f026 explained; no history rewrite (section 5) |
| 10 | Final archive | Built and rehearsed from the latest `main`; record beside the zip (section 14) |

## 16. Known limitations

- **Hidden-split score unknown.** The detector estimates come from synthetic incidents; the hidden
  incidents may be shaped differently.
- **Exact critical recall is low** (9 of 19 across folds). P1 catches every true critical record on the
  locked fold, but only 58% of true high/critical records. 31 of the 38 misses are high-severity records in
  lower-floor types, which go to owner queues by design. 7 are high-floor records given the wrong type
  (5 of them IT08 safety hazards).
- **Detector estimate varies by seed set** (0.37 to 0.51 across three fresh sets, naive 0.333).
- **Detector weak spots:** multi-store spreads (3 of 6 detected on seeds 5001-5036), express stores and short bursts. Chain-wide decoy waves still take about
  half a flag in their week.
- **True P2 precision is unknown;** P3 ranking quality cannot be measured.
- **The evidence-validity estimate may be optimistic** for weeks far beyond the last label.
- **Briefs use in-sample predictions** on the public weeks. The detector itself is causal.
- **Review decisions and persona actions** are saved in local SQLite files: single machine, tested with 8
  simultaneous writers, not under real load. Persona sessions end on a browser reload; there is no password
  reset or single sign-on.
- **The safety word list is noisy** on Tamil and Hindi text.
- **The association check was judged by an AI assistant,** not a person.
- **A new category needs labelled examples,** and a new channel gets no channel-specific handling.
- **Rule 12 of the Participant Coding Guidelines** has not been published, and the README has not been
  checked against it.
- **The legacy pre-R5 code and documents** use synthetic demonstration data.

## 17. Remaining open items

- **Merge `feat/role-personas` into `main`** (owner's decision), then rebuild `ZE2K26264_R5.zip` from `main`
  and rehearse it; the current zip predates the dashboard, persona and identical-text work.
- **Upload `ZE2K26264_R5.zip`:** the owner's step.
- **Check the README against Rule 12** once it is published.
- **Optional:** a person reviews the association blind sheet.
- **Optional:** a decision on whether high-severity records in lower-floor types should also enter P1.
  This would be a product-rule change. It was not made, because it would be decided on the locked fold.
- **Contributor display:** if GitHub's front-page cache does not refresh, ask GitHub Support to refresh it.

## 18. Master audit of `feat/role-personas` (2026-12-18)

Scope: the branch with the dashboard, review store, dataset lab, judge demo, traceability page and the
role-based sign-in, 42 commits after the previous report plus the audit's own fixes. Each result names the
command that produced it. **V** verified, **E** estimated, **U** unknown.

### 18.1 State

- Organiser files unchanged: `evaluate.py` and `baseline/baseline.py` match `SHA256SUMS.txt`; the six data
  CSVs in `data/` are byte-identical to the organiser folder (`cmp`). **V**
- The Participant Coding Guidelines (rule 12) are still not in the organiser folder; the instructions only
  refer to them. README compliance with rule 12 stays **unverified**. **U**
- Outdated before this audit: the executive-summary detector figures (now a range), the test counts, the
  "review statuses last for the session" limitation, and the zip, which was built from `b519727` and holds none
  of the dashboard or persona work.

### 18.2 Organiser compliance (independent check plus tests)

| Requirement | How it is met | Evidence | Result |
|---|---|---|---|
| One prediction per record, no duplicates, valid values | `phase2_classifier.py final` | independent check; `test_submission_predictions.py`; evaluator loader | 39,769 rows in feedback order, 0 duplicates, 33 of 33 types, 0 invalid values **V** |
| Severity floors; non-actionable types never actionable | `Taxonomy.apply_floor`, routability rule | independent check; `test_classifier_heads.py` | 0 below floor, 0 violations **V** |
| Identical texts carry one issue type | group rule in `heads.py` (fixed in this audit) | `test_identical_texts_carry_one_issue_type`, `test_identical_unlabelled_texts_get_one_issue_type` | 0 inconsistent groups (was 2 groups, 3 rows) **V** |
| Flags: causal, as-of weekly, no leakage | `detect.py` reads only rows up to the Sunday | `test_truncated_file_gives_identical_flags`, `test_future_rows_cannot_change_a_week`, `test_submitted_flags_file_equals_week_by_week_runs` | pass **V** |
| At least 2 valid evidence ids per flag, evaluator-exact attribution | `attribution.py`, evidence filter | independent four-check recount; `test_attribution_parity.py`; untouched `evaluate.py` | 66 of 66 flags have at least 2 valid ids; evaluator: 28 scored, 0 rejected **V** |
| No duplicate (week, store, type); valid dates, stores, types; budget | detector config | independent check | 0 duplicates; at most 3 a week; 2.92 a week over scored weeks; flood factor 1.000 **V** |
| Reads everything from `--feedback`'s folder; no literal ids, dates or weeks | `io.load_bundle` | `test_no_literals.py`, disguised-copy tests | pass **V** |
| Disguised ids, shifted dates, shuffled rows, fresh incidents | | `test_disguised_rehearsal_gives_the_same_flags`, `test_fresh_incident_is_detected_on_the_disguised_copy` | pass **V** |
| Five one-page briefs matching the dashboard view; trends, top 5, quotes, masking | `product/brief_pdf.py`, shared view model | `test_each_region_pdf_is_one_page_and_matches_the_view`, `test_brief_numbers_reconcile_with_an_independent_recount`, `test_pii_masking` | pass **V** |
| Routing, escalation (P1), association keeps every record | `view_model.py`, `association.py` | `test_p1_queue_follows_the_escalation_rule`, `test_association_keeps_every_record_and_lineage` | pass **V** |
| Submission interface intact | `detector_cmd.txt` unchanged; candidate zip rehearsal (18.8) | `rehearse_zip.py` | see 18.8 |

### 18.3 Classifier (`scripts/r5/audit_master.py classifier`; report only)

| Fold | Rows | Ours: composite / issue macro-F1 / severity wF1 / actionable F1 | Baseline composite | Kind |
|---|---|---|---|---|
| Dev A | 518 | 0.9074 / 0.8842 / 0.8926 / 0.9685 | 0.5953 | **E**, used for selection |
| Dev B | 482 | 0.9179 / 0.8906 / 0.9202 / 0.9702 | 0.5670 | **E**, used for selection |
| Locked | 475 | **0.9422** / 0.9247 / 0.9431 / 0.9762 | **0.5807** | **E**, reproduced exactly; not tuned on |

The identical-text fix leaves all three folds unchanged (same composites to six decimals). On its own training
labels the classifier scores 1.0 (in-sample, not an estimate). Locked P1 queue: precision 96.4%, recall of true
high/critical 58.2%, all 8 true criticals caught; exact critical recall 37.5%. No issue type has fewer than 30
labels; the high-floor types are IT04, IT06, IT08, IT10, IT16, IT17 and IT18. Fit is deterministic
(`test_fit_is_deterministic`). Hidden-split performance: **U**.

### 18.4 Detector (`scripts/r5/audit_master.py detector`; seeds 5001-5036, never used before)

Current settings, unchanged; 30% of incident text paraphrased from records whose labels are withheld.
Synthetic incidents only: **not** hidden-incident performance. **E**

| Measure | Value |
|---|---|
| Mean incident score (naive rule 0.333) | **0.366** |
| Detected | 29 of 36 (80.6%); median lead +1 week when detected; mean lead +0.19 weeks |
| By kind (detected) | burst 6/6, ramp 6/6, cross-channel 5/6, hyper 5/6, express 4/6, spread 3/6 |
| Scenarios with a chain-wide decoy wave | score 0.356; the decoy takes 0.73 flags in its week on average |
| Runtime and memory | 14.9 s per scenario for the bench; one real week through `detect.py`: 19.4 s, 1.3 GB peak (`/usr/bin/time -l`) |

Across the three fresh sets run with the current settings: 0.505, 0.412 and 0.366. No threshold was changed;
any change would need yet another new seed set.

### 18.5 Multi-user security (roles from `personas/roles.py`)

| Area | Finding | Evidence |
|---|---|---|
| Passwords | scrypt (n 2^14, r 8, p 1, 16-byte salt), constant-time compare, at least 10 characters | `test_personas_core.py` **V** |
| Sessions | random token kept server-side in the Streamlit session; only its SHA-256 stored; 8 h absolute, 30 min idle; ended on sign-out, deactivation and role change; lock-out after 5 failures in 10 min | core tests **V** |
| Page access | hidden navigation, per-page re-check; typed addresses show "no permission", logged, no data | e2e forbidden-page tests **V** |
| Action access (**fixed, P2**) | was enforced by the pages only; now also in `PersonaStore`: status changes (store manager limited to own store), reroutes, decisions, user and role management, one-click sign-in only while enabled | `test_actions_are_refused_on_the_server_outside_the_role_or_scope` **V** |
| Data scope and HR rule | every frame scoped in `policy.py` before rendering; IT04/IT05 text withheld outside HR, executive, admin | core and page tests; judge "View as" tests **V** |
| Cross-user isolation, simultaneous users | two browsers at once through request, decision and audit | `test_two_people_at_once_reroute_workflow_end_to_end` **V** |
| SQLite concurrency (**fixed, P2**) | 15 s busy timeout and WAL; 8 simultaneous writers lose nothing | `test_simultaneous_writers_lose_nothing` **V** |
| Session fixation, CSRF | no cookie or URL token exists to fix or forge; Streamlit's XSRF protection is on by default; a reload starts a new session | design review **E** |
| Malformed input | parameterised SQL; usernames limited to letters, digits, dots, dashes, underscores; duplicate usernames refused | core tests **V** |
| Secrets | none in git (scan of tracked files); `.env` ignored; `.env.example` documents the settings | `git ls-files` scan **V** |
| Logs | audit details and reroute reasons masked on display (**fixed, P3**); a failed sign-in logs the typed username | review **V** |
| Dependencies | `pip-audit` 2.10.1 on the project venv: 102 packages, **no known vulnerabilities** (online advisory lookup, 2026-12-18) | `pip-audit --skip-editable` **V** |
| Not available | password reset, single sign-on, multi-factor, rate limiting beyond the per-username lock-out | **U** (not claimed) |

This is a sound demo-grade local design; it is not presented as enterprise-grade security.

### 18.6 End to end, product and integrity

- Browser tests (Chromium, `pytest -m e2e`): the original Regional Manager flow with the flag off; sign-in and
  landing page for every role; forbidden pages; region and store scope; store actions; keyboard-only sign-in;
  wrong password; judge account with "View as"; two people at once through the reroute workflow with audit;
  Back keeps the session and a reload signs out; axe scans (no serious or critical issue) and no horizontal
  overflow at 1440x900 and 390x844 on the persona screens. All 16 existing pages render without error
  (`test_app_pages.py`). **V**
- Predictions are never presented as confirmed: flags are "candidates, not confirmed incidents", every issue
  view shows evidence count and channels with "Unverified feedback", links are "probable" or "possible". **V**
  (wording review)
- Records and ids are preserved; association and reviews write separate tables; the PDF and dashboard share
  one view model. **V** (tests in 18.2)

### 18.7 Tests, lint and static checks

| Check | Result | Command |
|---|---|---|
| Full suite | **396 passed, 0 failed, 0 skipped** in 10 min 39 s (260 RT-05 including 42 browser tests, 136 legacy) | `pytest -q -rs` from `FULL_CODE/` (dev environment) |
| Lint, format | all checks passed; files formatted | `ruff check` / `ruff format --check` on `src/feedback_engine/r5 detect.py r5_app.py scripts/r5 tests/r5` |
| Untouched evaluator on the public data | primary 0.8000 (classification 1.0 in-sample; lead 0.500; 28 flags scored, 0 rejected) | `evaluate.py` with the regenerated files |
| Clean-clone install | not re-run in this audit (it needs a PyPI download of every dependency); last verified before the dashboard work | **U** |

### 18.8 Candidate zip (branch build; the existing `dist/ZE2K26264_R5.zip` is untouched)

Built from a fresh clone of the branch commit with `git archive` and the same file list as `make_zip.sh`
(`README.md`, `.gitignore`, `submission/`, `FULL_CODE/`) into `dist/candidate/ZE2K26264_R5.zip`, then
rehearsed with `rehearse_zip.py`: clean extraction, network blocked, imports only from the unzipped copy, the
submitted detector command for all 26 weeks compared byte for byte, the classifier retrained and compared byte
for byte, and the untouched `evaluate.py`. A file inside the zip cannot hold the zip's own hash, so the commit,
the SHA-256 and the rehearsal result are recorded beside the candidate in `dist/candidate/` (not committed)
and in the report to the owner. **V** once that record exists.

### 18.9 Findings

| Id | Severity | Finding | Status |
|---|---|---|---|
| F1 | P2 | Persona actions enforced by the pages only, not in the data layer | Fixed, tested |
| F2 | P2 | SQLite had no busy timeout: simultaneous writers could fail with "database is locked" | Fixed, tested |
| F3 | P2 | Identical texts could get different issue types (2 groups, 3 rows), against the organiser guarantee | Fixed in code; submission regenerated; tested |
| F4 | P2 | Detector claims quoted the best fresh seed set; on 5001-5036 the score is 0.366 | Docs corrected to the range; no tuning |
| F5 | P2 | The zip predates the dashboard, persona and identical-text work | Candidate built and rehearsed; final rebuild after the merge |
| F6 | P3 | README missing the multi-user launch and demo accounts; stale "session only" limitation | Fixed |
| F7 | P3 | Free text in the audit log and reroute reasons shown unmasked | Fixed (masked on display) |
| F8 | P3 | Failed sign-ins log the typed username (could be a mistyped password) | Open, recorded |
| F9 | P3 | Function-owner scope uses the predicted owner; a wrong prediction goes to the wrong owner until rerouted | Open, by design |
| F10 | P3 | Clean-clone install not re-run (needs downloads); rule 12 unavailable | Open |

No P0 or P1 finding was found.

### 18.10 Readiness verdict

The submission files comply with every checked organiser rule. The official command, the evaluator and the
locked result are intact. The branch is ready to merge after the owner's approval. After the merge, `main`
needs a fresh zip build and rehearsal before upload. The hidden-split score is unknown.
