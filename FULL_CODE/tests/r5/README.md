# RT-05 tests

Run from `FULL_CODE/`: `../.venv/bin/python -m pytest -q tests/r5`.

| Area | Files |
|---|---|
| Data, weeks, taxonomy, no hard-coded values | `test_io_and_weeks.py`, `test_taxonomy.py`, `test_no_literals.py` |
| Evaluator parity and submission files | `test_attribution_parity.py`, `test_submission_validators.py`, `test_submission_predictions.py` |
| Classifier and detector (causal, disguised copy, CLI) | `test_classifier_heads.py`, `test_detector_core.py`, `test_detector_cli.py` |
| Product, briefs, review store, credibility | `test_product.py`, `test_review_store.py`, `test_credibility.py`, `test_wider_p1.py`, `test_traceability.py` |
| On-site config drills, custom dataset lab | `test_onsite_drills.py`, `test_lab_ingest.py`, `test_lab_runs.py` |
| Sign-in, roles and persona pages | `test_personas_core.py`, `test_personas_pages.py`, `test_app_pages.py` |
| Hosting: SQLite and PostgreSQL stores, restart, concurrency, append-only audit log, private data zip | `test_db_backends.py` (PostgreSQL cases need `R5_TEST_DATABASE_URL` pointing at a throwaway database) |
| Browser (Playwright, axe accessibility scan) | `e2e/` (needs the `[e2e]` extra and `playwright install chromium`) |
