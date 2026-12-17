# Model card: RT-05 feedback classifier (Phase 2)

Produces `submission/R5_predictions.csv`: an issue type, severity and actionable flag for every one of
the 39,769 feedback records. Code: `src/feedback_engine/r5/` (`features.py`, `heads.py`,
`experiment.py`, `model_configs.py`); runner: `scripts/r5/phase2_classifier.py`; evidence:
`experiments/r5/phase2/`.

## 1. What the scores mean (read first)

| Number | Value | What it is |
|---|---|---|
| Development fold A (weeks 1–7 → 8–9) | **0.9074** | Out-of-fold. Used for selection, so slightly optimistic |
| Development fold B (weeks 1–9 → 10–11) | **0.9179** | Out-of-fold. Used for selection, so slightly optimistic |
| Locked confirmation fold (weeks 1–11 → 12–13) | **0.9422** | Out-of-fold, run **once** on the configuration chosen on the dev folds; nothing tuned afterwards |
| Full-data model on the 3,000 public labels | 1.0000 | **In-sample memorisation**: the model is scored on the labels it was trained on, and exact-text propagation copies them back. Not an estimate of anything |
| Hidden test split (weeks 14–26) | Unknown | Never claimed |

All scores are the organiser's **classification** composite, `0.5 × issue macro-F1 + 0.25 × severity
weighted-F1 + 0.25 × actionable F1`, computed by the untouched reference `evaluate.py`
(`score()`, imported read-only). The plain-LR starting point scored 0.8893 / 0.8914 on the dev folds.

Fold sizes are small (475–518 test rows; rare classes have only a handful of examples per fold), so
differences of about ±0.01 are within noise.

## 2. Intended use and limits

- **Use:** label the RT-05 feedback stream for routing, regional briefs and emerging-issue evidence.
- **Data:** synthetic, organiser-generated retail feedback (English, Hinglish and transliterated Indian
  languages). Not validated on real customers' text.
- **Labels:** 3,000 public labels from weeks 1–13, with rare types over-sampled; class frequencies
  differ from the full stream.
- **Not for:** automatic disciplinary or safety decisions. Safety items go to a human review queue
  (product layer, Phase 4); the model's labels are never treated as confirmed.

## 3. Model

**Text features** (`features.py`): NFKC + lower-case; a channel token; for call-centre tickets the
`Customer:` turns are used instead of the full transcript; word 1–2-gram TF-IDF and char_wb
2–5-gram TF-IDF (sublinear), plus rating and channel indicators. Vocabulary is fitted on training rows only.

**Issue head:** soft-vote ensemble of balanced logistic regression (C = 30), sigmoid-calibrated
LinearSVC and Complement NB. **Exact-text propagation:** a record whose normalised text is identical to a
labelled *training* record takes that record's issue type (the organiser guarantees identical texts share
an issue type). In folds, only training-fold labels are used.

**Severity head:** a 4-class impact model (logistic regression, C = 16, balanced class weights, text only),
then `final = max(impact, policy floor)` with floors read from `issue_taxonomy.csv`. A severity is
never below its floor.

**Actionable head:** rules, then a learned model.
1. Non-operational types (`is_actionable_category = 0`) → 0.
2. Operational record with no official store attribution (no `store_id`, no locality in the text) →
   0, unless its type is a **chain-level type**. Chain-level types are learned from the training labels
   as types whose unattributed records were ever actionable; on every fold this gave IT23–IT29
   (deliveries and digital). No issue IDs are written in the code.
3. Remaining routable rows → logistic regression (C = 4, balanced) on text + predicted issue type,
   threshold 0.4.

The rule part holds exactly on all 3,000 labels: 0 of 205 unattributed non-chain-level operational
records, and 0 of 497 non-operational records, are actionable.

Fixed seed 20261218; fitting is deterministic (tested). Training on 3,000 rows and predicting 39,769
takes about 15 s on a laptop CPU.

## 4. How the configuration was chosen

Protocol (`dev_summary.json`): the base (balanced LR) and 15 single-change challengers were each run on
both development folds. A change was kept only if it beat the base on **both** folds. Six changes won;
they were combined (where two winners set the same field, the winner with the higher dev mean decided).
The combination was kept because it beat the best single winner on both folds.

| Challenger | Dev A | Dev B | Verdict |
|---|---|---|---|
| lr_base (start) | 0.8893 | 0.8914 | — |
| issue_C_30 | 0.8913 | 0.8946 | kept |
| sev_balanced | 0.8960 | 0.8970 | kept |
| sev_without_issue | 0.8942 | 0.8985 | kept |
| sev_C_16 | 0.8948 | 0.8964 | kept |
| act_threshold_0.4 | 0.8915 | 0.8924 | kept |
| issue_svm_calibrated | 0.8912 | 0.9101 | won; overridden by the ensemble (higher mean) |
| issue_ensemble_lr_svm_cnb | 0.8947 | 0.9078 | kept |
| **combined (selected)** | **0.9074** | **0.9179** | selected |
| no_customer_turns | 0.8707 | 0.8791 | rejected (customer turns help) |
| no_exact_text_propagation | 0.8893 | 0.8914 | no difference: the 5 and 8 propagated rows were already predicted the same way; kept on (README guarantee) |
| issue_C_3 | 0.8835 | 0.8937 | rejected (not both folds) |
| sev_C_1 | 0.8806 | 0.8817 | rejected |
| act_threshold_0.6 | 0.8887 | 0.8908 | rejected |
| issue_complement_nb (alone) | 0.8674 | 0.8791 | rejected |
| self_training_0.9 | 0.8875 | 0.8912 | rejected |
| min_df_2 | 0.8776 | 0.8888 | rejected |

## 5. Per-fold results of the selected configuration

| Fold | Train / test rows | Issue macro-F1 | Severity wF1 | Actionable F1 | Composite |
|---|---|---|---|---|---|
| Dev A | 1,525 / 518 | 0.8842 | 0.8926 | 0.9685 | 0.9074 |
| Dev B | 2,043 / 482 | 0.8906 | 0.9202 | 0.9702 | 0.9179 |
| Locked | 2,525 / 475 | 0.9247 | 0.9431 | 0.9762 | 0.9422 |

**Precision statement** (the organiser's definitions, out-of-fold):

| Fold | Marked actionable | …truly actionable | Actionable and high/critical | …truly actionable | Recall of true high/critical |
|---|---|---|---|---|---|
| Dev A | 321 | 95.6% | 80 | 96.3% | 86.5% |
| Dev B | 292 | 94.9% | 72 | 93.1% | 85.4% |
| Locked | 274 | 97.5% | 70 | 98.6% | 89.0% |

**Severity recall (exact level):** high 0.857 / 0.856 / 0.868; **critical 3 of 5 / 3 of 6 / 3 of 8**
(dev A / dev B / locked). Critical is the weakest output: there are only 41 critical labels in total.
Across the three folds 9 of 19 true criticals were caught; of the 10 missed, 9 were predicted high and
1 low. In the other direction, 3 true-low records in dev A and 1 true-high record in the locked fold
were predicted critical. This is why the product routes every high-floor type to human safety review and does not rely on
the critical label alone.

**Weakest issue classes** (per-class F1 under 0.8 in at least one fold): IT08 slip/trip hazards,
IT07, IT06, IT22, IT02, IT11. Typical confusions: IT22 → IT14, IT08 → IT11, IT04 → IT03.
Per-class F1 and the top confusions for each fold are in the JSON files.

## 6. Risks and mitigations

- **Selection optimism:** dev scores were used to choose, so they flatter the model slightly; the locked
  fold is the cleaner estimate. Its higher score partly reflects more training data and a different two-week window.
- **Temporal drift in weeks 14–26:** not measurable without labels. The model lab will monitor the
  predicted-class mix week by week.
- **Critical under-detection:** see above; safety review is driven by type floors, not by the critical label.
- **Memorisation of labelled rows:** the 3,000 labelled rows in the submission reproduce their labels
  exactly. This is allowed (they are public labels) but makes any in-sample score meaningless.
- **Reproducibility:** `tests/r5/test_submission_predictions.py` retrains from the committed
  configuration and checks the predictions file byte for byte.

## 7. Reproduce

From `FULL_CODE/`, with the organiser CSVs in `../data/`:

```bash
../.venv/bin/python scripts/r5/phase2_classifier.py dev
```

```bash
../.venv/bin/python scripts/r5/phase2_classifier.py final
```

`dev` re-runs selection (about 3 minutes). `final` retrains on all labels and rewrites
`../submission/R5_predictions.csv` and `experiments/r5/phase2/final_in_sample.json`. The `locked` step
refuses to run again once `locked_fold.json` exists.

JSON note: `severity_confusion` is stored as `{predicted: {true: count}}` (pandas `to_dict` of a
true × predicted table).
