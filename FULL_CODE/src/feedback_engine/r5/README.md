# `feedback_engine.r5`: the RT-05 system

Everything the RT-05 submission and dashboard run on. Pure Python on pandas, NumPy, SciPy and scikit-learn; no
network and no downloaded model.

| Module | What it does |
|---|---|
| `io.py`, `weeks.py`, `taxonomy.py` | Read the five organiser CSVs; calendar weeks; owners, severity floors and actionable types from `issue_taxonomy.csv` |
| `attribution.py` | Store attribution: an exact copy of the evaluator's rule, and a cautious version for display |
| `features.py`, `heads.py`, `model_configs.py` | Classifier: TF-IDF features and the issue, severity and actionable heads |
| `detector/` | The causal weekly emerging-issue detector behind `FULL_CODE/detect.py` |
| `submission.py` | Validators for the three graded files (the evaluator's checks plus stricter ones) |
| `product/` | Weekly view-model, PDF briefs, incident association, safety queue, review store, and the Streamlit dashboard (`product/ui/`) |
| `personas/` | Role-based sign-in, six persona dashboards and the judge account (`ENABLE_PERSONAS`) |
| `lab/` | Custom dataset lab: upload, validate and run on your own data, isolated from the official files |
| `db.py` | Storage for the review and persona stores: SQLite by default, PostgreSQL when `DATABASE_URL` is set |
| `hosting.py` | Hosted start-up only: download the organiser data from a private link, checked by SHA-256 |
| `bench/`, `experiment.py`, `evalref.py`, `settings.py` | Synthetic incident bench, experiment records, read-only evaluator loader, settings files |

Rules the code keeps (tested): no literal store ids, record ids, dates or week numbers; the detector only sees
feedback up to each week's Sunday; organiser files are never edited. See `FULL_CODE/AGENTS.md`.
