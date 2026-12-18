# AGENTS.md: repository guide for AI agents and automated reviewers

This repository is team ZE2K26264's submission for **ZENITH'26 RT-05 (R5): Voice of Store**. The RT-05
system lives in the `r5` package and is complete: all six build phases have been merged into `main`.

Read these first, in this order:

1. The [root README](../README.md): the problem, setup, commands, results, and a "For reviewers" table.
2. [docs/r5/PROJECT_REPORT.md](docs/r5/PROJECT_REPORT.md): the full factual report. Every number in it is
   labelled verified, estimated or unknown.
3. [docs/r5/MODEL_CARD.md](docs/r5/MODEL_CARD.md) and
   [docs/r5/RT05_AUDIT_AND_BUILD_PLAN.md](docs/r5/RT05_AUDIT_AND_BUILD_PLAN.md).

> **Legacy material.** Everything in `src/feedback_engine/` outside `r5/`, the old `configs/*.yaml`, the
> top-level `tests/*.py`, and the documents in `docs/` outside `docs/r5/` describe the **pre-R5** system.
> That system was built before the organiser data was released, uses synthetic demonstration data and an
> older schema, and is kept for history only. Statements there such as "RT-05 labels not released" or
> "NOT EVALUATED" were true when written and are now out of date. The RT-05 submission does not depend on
> that code, except that the dashboard reuses the deterministic safety word list
> (`configs/safety_lexicons.yaml`) as a second opinion.

---

## 1. Where things live (RT-05)

The repository root holds `README.md`, `submission/` (the three graded files) and `FULL_CODE/` (all code
and docs). The organiser CSVs go in `data/` at the root and are git-ignored.

| Area | Path (under `FULL_CODE/`) |
|---|---|
| Data loading, weeks, taxonomy | `src/feedback_engine/r5/io.py`, `weeks.py`, `taxonomy.py` |
| Store attribution (exact copy of the evaluator's rule, plus a cautious display version) | `src/feedback_engine/r5/attribution.py` |
| Submission validators (same checks as the evaluator, plus stricter ones) | `src/feedback_engine/r5/submission.py` |
| Classifier: features and three heads | `src/feedback_engine/r5/features.py`, `heads.py`, `model_configs.py` |
| Weekly emerging-issue detector | `src/feedback_engine/r5/detector/` (`core.py`, `config.py`); command `detect.py` |
| Settings files (on-site changes without code edits) | `configs/r5/detector.json`, `configs/r5/product.json`, loaded by `src/feedback_engine/r5/settings.py` |
| Product: view-model, PDF briefs, dashboard, incident association, safety, masking | `src/feedback_engine/r5/product/`; dashboard entry `r5_app.py` |
| Dashboard UI (Feedback Engine): pages, design system, charts, judge demo, issue taxonomy | `src/feedback_engine/r5/product/ui/`; fonts in `static/fonts/`; notes in `docs/r5/DESIGN.md` |
| Custom dataset lab (isolated from the RT-05 submission; gitignored workspace) | `src/feedback_engine/r5/lab/`; `configs/r5/lab*.json`; `docs/r5/CUSTOM_DATASET_GUIDE.md` |
| Human review store (decisions saved beside predictions, never overwriting them) | `src/feedback_engine/r5/product/review_store.py` |
| Role-based sign-in and persona dashboards (behind `ENABLE_PERSONAS`, off by default) | `src/feedback_engine/r5/personas/`; `configs/r5/personas.json`; `scripts/r5/seed_demo_users.py`; `.env.example`; `REPORT.md` |
| Synthetic incident bench (for estimates only) | `src/feedback_engine/r5/bench/` |
| Read-only loader for the organiser evaluator (experiments and tests only) | `src/feedback_engine/r5/evalref.py` |
| Organiser files (never edited; SHA-256 manifest) | `reference/r5_pack/` (`evaluate.py`, `baseline/`, `PACK_README.md`, `SHA256SUMS.txt`) |
| Scripts | `scripts/r5/` (classifier training, flags, briefs, benches, zip build and rehearsal) |
| Saved experiment results | `experiments/r5/phase0/` … `phase4/`, and `audit/` (final audit) |
| Tests | `tests/r5/` (254 tests, of which 40 browser tests in `tests/r5/e2e/`) |
| Docs | `docs/r5/` (report, model card, plan, demo script, judge Q&A, on-site playbook, sample briefs) |

---

## 2. Commands

Run from the repository root after the setup in README section 6
(`python3.11 -m venv .venv && .venv/bin/pip install -e "FULL_CODE[dev,dashboard]"`), with the organiser
CSVs in `data/`.

- **All tests:** `cd FULL_CODE && ../.venv/bin/python -m pytest -q`. The suite has 390 tests: 254 for RT-05
  (40 of them browser tests, which skip without the `[e2e]` extra and `playwright install chromium`) and 136
  legacy. In the development environment (with the optional `[muril]` extra and the organiser pack
  folder beside the repository) all 390 pass. Without `[muril]` the 7 legacy PyTorch tests skip; without the
  organiser pack folder the sample-predictions check skips.
- **RT-05 tests only:** `cd FULL_CODE && ../.venv/bin/python -m pytest -q tests/r5`
- **Detector for one week:**
  `.venv/bin/python FULL_CODE/detect.py --feedback data/feedback.csv --as-of 2026-07-13 --out week.csv`.
  The submitted command template is `submission/detector_cmd.txt`.
- **Official score** (organiser file, untouched):
  `.venv/bin/python FULL_CODE/reference/r5_pack/evaluate.py --submission submission/R5_predictions.csv --truth data/feedback_labels_train.csv --flags submission/R5_emerging_flags.csv --incidents data/emerging_incidents_train.csv --feedback data/feedback.csv --stores data/store_master.csv`
- **Regional briefs:**
  `.venv/bin/python FULL_CODE/scripts/r5/make_briefs.py --as-of 2026-09-21 --out FULL_CODE/outputs/r5/briefs`
- **Dashboard:** `.venv/bin/streamlit run FULL_CODE/r5_app.py`
- **Lint:** `cd FULL_CODE && ../.venv/bin/ruff check src/feedback_engine/r5 detect.py r5_app.py scripts/r5 tests/r5`

---

## 3. Rules the code must keep

1. **Organiser files are read-only.** Never edit anything in `reference/r5_pack/`. To check them, run
   `shasum -a 256 -c SHA256SUMS.txt` in that folder: `evaluate.py` and `baseline/baseline.py` must report
   OK. The manifest also lists the organiser data files, which are kept in `data/` and not in the pack
   folder.
2. **The detector is causal.** For an as-of date it drops every row created after that week's Sunday and
   retrains only on labels still present. Tests check three things:
   - a file cut at the Sunday gives identical flags;
   - adding future rows changes nothing;
   - a disguised copy of the data (remapped ids, shifted dates, shuffled rows) gives the same flags.
3. **No hard-coded data values.** RT-05 runtime code holds no literal store ids, record ids, dates or week
   numbers; a test scans for them. Owners, severity floors and operational types come only from
   `issue_taxonomy.csv`.
4. **Detector dependencies:** pandas, NumPy, SciPy and scikit-learn only. It needs no network and
   downloads no model.
5. **Flag limits:** at most 3 flags a week, each with a score of at least 4.0 and at least 2 evidence
   records that pass the evaluator's checks. Store attribution must match the evaluator exactly; parity tests cover this.
6. **Honest numbers.** Say whether a result is in-sample, estimated (out-of-fold or held-out) or unknown.
   - The public-data primary score of 0.800 is **in-sample** and is not an estimate.
   - The hidden-split score is **unknown**.
   - The detector held-out seed sets 1001–1036, 2001–2036 and 3001–3036 are spent: each was scored once.
     Any new detector setting must be chosen on tuning seeds 1–36 and confirmed once on a new seed set.
7. **Never commit data or secrets.** Organiser data, model files and secrets stay out of git.

---

## 4. Current results (from committed files; see the project report for sources)

| Result | Value | Label |
|---|---|---|
| Classification composite, locked fold (weeks 12–13, scored once) | 0.942 (issue macro-F1 0.925, severity weighted F1 0.943, actionable F1 0.976) | Estimated |
| Precision statement, locked fold | 97.45% of 274 escalated records truly actionable; 98.57% of the 70 marked high or critical | Estimated |
| Organiser baseline on the same locked-fold rows | Composite 0.581 (rule-based, no training) | Estimated |
| P1 safety queue, locked fold | Precision 96.4%; recall 58.2% of true high/critical; 8 of 8 true critical | Estimated |
| Detector, fresh held-out synthetic incidents | Mean incident score 0.491 (seeds 2001–2036) and 0.505 (seeds 3001–3036); matching the naive detector = 0.333 | Estimated |
| EX-1 (public incident) | Flagged one week before the naive detector (lead +1) | Verified |
| Public evaluate.py run | Primary 0.800; 28 valid flags in the 13 scored weeks, 2.15 a week, flood factor 1.0 | Verified, in-sample |
| Organiser baseline, reproduced | Primary 0.4808, classification 0.5791 | Verified |
| Detector runtime | 10.9 s a week on average, 15.4 s at most (limit 10 minutes) | Verified |
| Hidden-split score | n/a | Unknown |
