# Judge-ready product upgrade: implementation plan

Branch `r5/judge-demo` (off `main` at b519727). The work stays uncommitted until the owner asks for a commit.

## What does not change

- The organiser files `evaluate.py`, `baseline.py` and `reference/r5_pack/*`, the data and the labels.
- The submission files: `R5_predictions.csv`, `R5_emerging_flags.csv` (66 flags) and `detector_cmd.txt`.
- The locked-fold result and every existing file in `experiments/r5/`.
- The detector, the classifier and `detect.py`. The new features only read their outputs or call them.
- No new heavy dependencies. Charts use Streamlit's built-in Vega-Lite charts, persistence uses the
  standard-library `sqlite3`, and the PDF uses the existing ReportLab renderer.

## Audit findings that shape the plan

- **Data contract** (`r5/io.py`): six organiser files with fixed names and columns.
  - `feedback.csv`: `feedback_id`, `channel`, `created_at`, `store_id`, `rating`, `text`.
  - `feedback_labels_train.csv`: `feedback_id`, `issue_type_id`, `severity`, `actionable`.
  - `store_master.csv`, `issue_taxonomy.csv` and `week_calendar.csv`.

  Custom uploads are checked against this same contract, so the existing loader and models run on them
  unchanged.
- **One weekly view-model** (`view_model.py`) already feeds both the PDFs and the dashboard. The new
  Overview page uses a whole-period frame built from the same predictions and attribution, so its
  numbers agree with the weekly pages.
- **Model and safety metrics** are already in committed JSON files:
  - `phase2/locked_fold.json` and `audit/classifier.json` (baseline, P1, exact critical recall);
  - `audit/evidence.json`;
  - `phase3/heldout_v2.json` and `audit/min_score_confirm.json`;
  - `phase4/association_*`.

  The dashboard reads these files. It hard-codes no metric.
- **The existing dashboard** (`product/app.py`, 308 lines) has eight pages. Review status lasts only
  for the browser session.

## Changes

| Step | Change | Where |
|---|---|---|
| 2 | Design system: a CSS theme, metric cards, badges, section headers, empty states | `r5/product/ui/theme.py` |
| 2 | Landing page and Operational Overview with filters | `r5/product/ui/pages_home.py`, `r5/product/overview.py` |
| 3 | The eight existing pages rebuilt on the theme, with the same functionality | `r5/product/ui/pages_ops.py`, `pages_model.py` |
| 4 | Custom Dataset Lab: safe upload, schema templates, column mapping, validation report, predict-only and train-and-evaluate modes, workspaces, run comparison | `r5/lab/` (`ingest.py`, `validate.py`, `workspace.py`, `runner.py`), `ui/pages_lab.py` |
| 5 | Model Credibility: six dimensions, each marked measured, estimated or unknown | `r5/product/credibility.py` |
| 6 | Persistent human review in SQLite: record decisions with corrections, and incident-link decisions; model predictions never overwritten | `r5/product/review_store.py` |
| 7 | Guided Judge Demo Mode, with steps that drive the real pages | `ui/demo.py` |
| 8 | Requirement Coverage page and `REQUIREMENT_TRACEABILITY.md` | `r5/product/requirements.py` |
| 9 | Separate ML experiments, which never change the submitted files | `scripts/r5/exp_*.py` → `experiments/r5/judge_demo/` |
| 10 | Tests and docs: `CUSTOM_DATASET_GUIDE.md`, `JUDGE_DEMO_GUIDE.md`, README | `tests/r5/test_lab_*.py`, `test_app_pages.py` |

- **Workspace.** Uploads, runs and the review database go to `.r5_workspace/` at the repository root.
  That folder is git-ignored, kept apart from the official files, and can be changed with
  `R5_WORKSPACE_DIR`.
- **Demo bundle.** `FULL_CODE/demo/sample_bundle/` is a small synthetic bundle made by a seeded script.
  It is labelled synthetic in its file names, its README and the UI.

## Honesty rules the UI follows

- **Hidden-split score:** always shown as unknown.
- **In-sample 1.0:** never shown as accuracy.
- **Flags:** called candidates, never confirmed incidents.
- **Predictions:** labelled AI predictions until a person confirms them.
- **Predict-only runs:** state that their accuracy cannot be checked without labels.
- **Custom train-and-evaluate runs:**
  - split by time, with the test weeks after the training weeks;
  - never tuned on the test weeks;
  - carry a domain-shift caveat.
