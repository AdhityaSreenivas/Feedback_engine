# RT-05 on-site playbook

The on-site challenges are revealed on the day. This playbook covers the changes we can predict. Each one is
made in a data file or a settings file, not in code, and a test proves the system adapts. All commands run
from the repository root.

## Where the settings live

| File | What it controls | Read by |
|---|---|---|
| `data/issue_taxonomy.csv` (organiser file) | Issue types, owner functions, severity floors, actionable categories | Classifier, detector, briefs, dashboard, validators |
| `data/store_master.csv` (organiser file) | Stores, regions, formats, footfall | Attribution, detector, briefs, dashboard |
| `FULL_CODE/configs/r5/detector.json` | Flag budget, evidence count and confidence, baseline window, signal weights, repeat rule | `FULL_CODE/detect.py` (the submitted command) and the dashboard's As-of Replay |
| `FULL_CODE/configs/r5/product.json` | Brief top-N, quotes per issue, quote length, severity weights, trend thresholds, safety review target | Dashboard and `make_briefs.py` |

The two JSON files list every setting with its current value, and a test keeps them equal to the code
defaults until someone edits them. A misspelt key or a wrong type is an error, never silently ignored.
Neither file is a data file: the detector still reads all data only from the `--feedback` folder.

## Drills

"Test time" is how long the drill's test takes on a laptop CPU (M-series, 2026-12-18), including
retraining. Each edit is one row or one line.

| # | Change | File to edit | Test proving it works without code edits | Test time |
|---|---|---|---|---|
| 1 | Add an issue category (for example IT31) | Add a row to `issue_taxonomy.csv`; labelled examples go in `feedback_labels_train.csv` | `test_drill_new_issue_category`: IT31 is predicted, its high floor applied, its records routed, and predictions and flags pass the validators | 30 s |
| 2 | Change an owner function or a severity floor | Edit `owner_function` or `policy_severity_floor` in `issue_taxonomy.csv` | `test_drill_change_owner_and_severity_floor`: IT01 moves to the Digital queue and becomes a high-floor (P1-eligible) type | 15 s |
| 3 | Change the flag budget or evidence threshold | `max_flags_per_week`, `min_evidence`, `evidence_min_confidence` in `configs/r5/detector.json` | `test_drill_flag_budget_and_evidence_threshold`: at most 1 flag a week, each with at least 3 evidence records | 16 s |
| 4 | Add a channel (for example `whatsapp_business`) | Nothing to edit; new `channel` values in `feedback.csv` are accepted | `test_drill_new_channel_value`: the detector, validators, view-model and incident association all run, and the channel appears in the records | 15 s |
| 5 | Add a store or a region | Add a row to `store_master.csv` | `test_drill_new_store_and_region`: a new store in a new region gets its own one-page brief, and the detector runs | 14 s |
| 6 | Change the brief's top-N or quotes | `top_n`, `quotes_per_issue`, `trend_up` and others in `configs/r5/product.json` | `test_drill_brief_top_n`: briefs show at most 3 issues with 1 quote each, still on one page; the stated escalation rule says "top 3" | 1 s |

Run all of them:

```bash
cd FULL_CODE && ../.venv/bin/python -m pytest -q tests/r5/test_onsite_drills.py
```

## After any change: rebuild and check

1. If labels or the taxonomy changed, retrain and rewrite the predictions (about 15 seconds):

   ```bash
   cd FULL_CODE && ../.venv/bin/python scripts/r5/phase2_classifier.py final
   ```

2. Rebuild the flags by running the submitted command once per week (about 5 minutes):

   ```bash
   .venv/bin/python FULL_CODE/scripts/r5/make_flags.py
   ```

3. Score with the untouched evaluator and rebuild the briefs:

   ```bash
   .venv/bin/python FULL_CODE/reference/r5_pack/evaluate.py --submission submission/R5_predictions.csv --truth data/feedback_labels_train.csv --flags submission/R5_emerging_flags.csv --incidents data/emerging_incidents_train.csv --feedback data/feedback.csv --stores data/store_master.csv
   ```

   ```bash
   .venv/bin/python FULL_CODE/scripts/r5/make_briefs.py --as-of 2026-09-21 --out FULL_CODE/outputs/r5/briefs
   ```

4. Run the test suite. If you changed a settings file on purpose,
   `test_committed_settings_files_equal_the_code_defaults` will fail. Either update the defaults in code to
   match (`detector/config.py`, `product/config.py`) or record the change in the README.
5. Commit, rebuild the zip with `bash FULL_CODE/scripts/r5/make_zip.sh ZE2K26264`, and rehearse it with
   `rehearse_zip.py` (see the README).

## What still needs code

- **A new data file or column** (for example a new feedback field). The loader checks for the required columns
  and accepts extra ones, so a new column is safe, but using it needs a code change.
- **A new scoring rule from the organisers.** `evaluate.py` is the organiser's file and is never edited.
  Our parity tests would show any change in its rules.
- **The safety word list for a new channel.** It treats an unknown channel as an online review
  (`r5/product/safety.py`). Its word lists are in `FULL_CODE/configs/safety_lexicons.yaml`.
