# Feedback Engine — Final System Audit & Promotion Record

> **Legacy document (pre-R5).** This describes the Feedback Engine as it was before the RT-05
> organiser data was released: synthetic demonstration data and an older schema. Statements about
> data or labels not yet released, "NOT EVALUATED" results, test counts and branch state are out of
> date. For the RT-05 submission, see the [root README](../../README.md) and the
> [project report](r5/PROJECT_REPORT.md).

- **Repository:** `Feedback_engine` (`https://github.com/AdhityaSreenivas/Feedback_engine.git`)
- **Frozen Level 1 Baseline (`main` pre-promotion):** `fe22206362d39c6de4722d97dda22a10a5b53d5c` (`fe22206`)
- **Development Branch (`level2/overnight-build` pre-promotion head):** `74f3a3c` (local safety backup ref: `backup/level2-overnight-build-pre-promotion` @ `effc9cd`, never pushed)
- **Audit Date:** `2026-12-06`
- **Python / OS Environment:** Python `3.11.18` on macOS Apple Silicon (`arm64`)

> **Provenance & Real-Data Scope Notice:** Organiser Round 2 RT-05 datasets (`~40k` multi-channel feedback corpus, authoritative `store_master`, ~30-class taxonomy, human-reviewed RT-05 labels, and official `evaluate.py`) have **not** been released yet. Zero human-annotated RT-05 rows exist in `data/annotations/`. All classification/pipeline runs verified here use `SYNTHETIC_DEV_ONLY` or `SYNTHETIC_DEMO_ONLY` fixtures and Monte Carlo simulations. Real-world RT-05 classifier F1, accuracy, calibration on production text, and TF-IDF vs. MuRIL model selection remain **unmeasured and blocked until Round 2 release**.

---

## 1. Evidence Provenance & Distinction

This audit explicitly distinguishes evidence categories across all checks:
- **Directly Executed Tests & Checks (current session):** `pytest --cov=src/feedback_engine --cov-branch`, clean-clone setup verification without `torch`/`transformers`, `AppTest` UI smoke/timing checks, Phase 3 edge scenarios, 40k synthetic benchmark, PDF/CSV generation, security/secret scans, and `git diff --check`.
- **Source-Code Inspection (current session):** Direct verification of `configs/*.yaml`, `src/feedback_engine/**`, `scripts/**`, `.github/workflows/ci.yml`, `Makefile`, `pyproject.toml`, and frozen diff boundaries (`git diff fe22206..level2/overnight-build`).
- **Previously Recorded Evidence (cited transparently):** Full 1,000-trial sparse-null & `M = 750` adaptive MC stress benchmarks (`docs/verification/LEVEL1_SIGNOFF.md`), and frozen `google/muril-base-cased` M4 CPU/MPS hardware latency benchmarks (`docs/LEVEL2_HANDOFF.md`).

---

## 2. Phase 1 — Eight-Iteration Audit & Commit Mapping

All eight development iterations exist linearly atop `fe22206` with clean commit boundaries (plus one dedicated pre-promotion remediation commit `74f3a3c` attached to Iteration 8):

| Iteration | Actual Commit(s) | Main Deliverables | Verification Status |
|---|---|---|---|
| **1 — Level 1 Final Verification** | `b70c7ac` (`2026-12-06 05:15:33 +0530`) | `docs/verification/LEVEL1_SIGNOFF.md` (family invariance, FDR/FWER/per-hypothesis defs, Besag–Clifford MC, BY scope, 1,000-trial sparse null, `M=750`, baseline coverage) | **Verified Complete** (doc + `git diff fe22206..level2/overnight-build` confirms statistical/policy/dedup/routing modules untouched) |
| **2 — Operational Dashboard** | `4532e84` (`2026-12-06 05:21:03 +0530`) | 7-page Streamlit control room (`app.py`, `data_loader.py`, `view_models.py`, `views.py`), Demo & Uploaded/Local modes, 5 team queues, Safety Centre, Evidence drill-down, Trend views, PDF export, `tests/test_dashboard.py` | **Verified Complete** (UI & backend powered by `run_level1_pipeline`, not fabricated numbers) |
| **3 — Dashboard QA** | `04f5264` (`2026-12-06 05:27:24 +0530`) | Explicit `UNASSIGNED (Routing Config Problem)` alerts, `DUPLICATE_CANDIDATE` corroboration warnings, `html.escape` XSS guards, 10 business-behavior tests, `AppTest` navigation/local-load tests, `docs/dashboard/USER_GUIDE.md` | **Verified Complete** (`AppTest` cold load `1.358s`, cached nav `0.031s/page`) |
| **4 — MuRIL Encoder** | `1d75490` (`2026-12-06 05:40:09 +0530`) | Lazy `FrozenMuRILEncoder` (`google/muril-base-cased`, `trust_remote_code=false`), attention-mask mean pooling, frozen weights, CPU-first, `[muril]` extra in `pyproject.toml`, `scripts/benchmark_muril.py`, `tests/test_muril_encoder.py` | **Verified Complete** (`TF-IDF + LogReg` remains default; prior M4 benchmarks recorded in `LEVEL2_HANDOFF.md`) |
| **5 — Evaluation & Handoff** | `db8b4dc` (`2026-12-06 07:30:06 +0530`) | Leakage-free `model_comparison.py`, `scripts/evaluate_model_candidates.py`, synthetic/sentiment rejection, chronological + LSO + calibration audit, `recommend_model_decision()`, `docs/LEVEL2_HANDOFF.md`, `tests/test_model_comparison.py` | **Verified Complete** (`0` real RT-05 labels honestly surfaced; `RETAIN_TFIDF_BASELINE`) |
| **6 — Data Readiness & Annotation** | `d52f25e` (`2026-12-06 07:35:41 +0530`) | `validate_round2_data.py`, `readiness.py`, dual-annotator & adjudication (`annotation/workflow.py`), kappa agreement, provenance isolation, `splits.py` group-bridge exclusion, `DATASET_MANIFEST.yaml`, `docs/data/ROUND2_DATA_READINESS.md`, tests | **Verified Complete** (`raw_text` preserved; naive UTC canonicalized in validator) |
| **7 — Security & Privacy** | `4f98952` (`2026-12-06 07:42:05 +0530`) | `security.py` (50 MiB / 100k row fail-closed limits, traversal/URI/model-upload guards, CSV formula neutralization, PII display masking), `SanitizingLogFilter`, `.streamlit/config.toml`, `docs/SECURITY_PRIVACY.md`, `tests/test_security_privacy.py` | **Verified Complete** (all defensive tests pass; offline CVE scan caveat noted) |
| **8 — CI & Demonstration Release (+ Audit Remediation)** | `effc9cd` (`2026-12-06 07:53:49 +0530`), `74f3a3c` (`2026-12-06`) | `scripts/setup_dev.sh`, `Makefile`, `.github/workflows/ci.yml`, `scripts/generate_demo_data.py` (`SYNTHETIC_DEMO_ONLY`), `docs/DEMONSTRATION_GUIDE.md`, updated `README.md`, Polars sparse schema fix, torch-optional pytest guards, `tests/test_release_demo.py`, plus `74f3a3c` (`DEF-01` & `DEF-02` fixes) | **Verified Complete** (clean clone without `torch`/`transformers` tested end to end) |

---

## 3. Phase 2 — Complete Architecture & Module Audit

### A. Architecture & Pipeline Contracts
- Verified linear flow across all stages: `ingestion/loader.py` (`RawRecord`) → `normalisation/cleaner.py` (`NormalizedRecord`) → `dedup/exact.py` (`DeduplicationResult`) → parallel `policy/guardrail.py` (`PolicyAlert`) & `models/infer.py` (`PredictionOutput`) → `anomaly/baseline.py` + `detectors.py` + `multiple_testing.py` (`AnomalySignal`) → `routing/escalation.py` (`EscalationItem`) → `reporting/regional_brief.py` & `dashboard/data_loader.py` → `dashboard/view_models.py` / `views.py`.
- `git diff --stat fe22206..level2/overnight-build` on core modules confirms zero statistical, policy, normalisation, deduplication, or routing algorithm changes (`anomaly/`, `policy/`, `dedup/`, `normalisation/`, `routing/`, `features/tfidf_features.py`, `contracts/` have **0 lines changed**; only security path checks in `runner.py` & `classifier.py`, plus `model.yaml` CPU/remote-code defaults).

### B. Level 1 Statistical Integrity (`fe22206`)
- Source inspection of `src/feedback_engine/evaluation/runner.py` confirms:
  - `active_pairs` is constructed deterministically from `sorted(stores_by_id.keys()) x configured_issues` (`configs/taxonomy.yaml`) **prior** to inspecting horizon counts.
  - Both `hist_stats` and `val_priors_in` iterate over the complete Cartesian grid (`300` pairs in a `10 x 30` family; `80` pairs in the 8-store demo; `400` pairs in the 40-store benchmark).
  - Unknown stores and taxonomy mismatches raise `ValueError` explicitly without silent drops.
  - Prior evidence recorded in `docs/verification/LEVEL1_SIGNOFF.md` (1,000-trial sparse-null `FWER = 0.0050`, `M = 750` adaptive MC runtime `0.66s–6.91s`) remains valid because `anomaly/` code is byte-identical to `fe22206`.

### C. Policy & Routing Integrity
- `evaluate_policy_batch()` executes independently of classifier volume/counts on `NormalizedRecord` text for `physical_safety`, `allergens`, `hygiene`, and `staff_misconduct`.
- Verified in unit + demo runs: single safety mentions (`vol = 1`) route to `HIGH_SAFETY_REVIEW` (`final_severity = HIGH`, `verification_status = UNVERIFIED`, `requires_human_review = True`) while preserving `pred_severity`; single-clause negation suppresses triggers; quoted denial (`"staff claimed no allergen risk, par..."`) remains flagged; single non-safety angry review routes conservatively to `WATCHLIST` (`0` operational escalations).
- `_corroboration_breakdown()` in `dashboard/view_models.py` explicitly prevents `DUPLICATE_CANDIDATE` rows from counting as verified independent corroboration.

### D. Model Integrity
- `Level1ClassifierBundle` (`TF-IDF + LogisticRegression`, optional `LightGBM`) trains 3 separate heads (`issue_type`, `pred_severity`, `actionability`), fits `sigmoid` Platt calibration on a disjoint `20%` chronological tail (`allow_isotonic: false`), and preserves identical `Level1FeaturePipeline` across training and inference.
- `FrozenMuRILEncoder` (`google/muril-base-cased`, `Apache-2.0`) is disabled by default (`level2_muril.enabled: false`), lazily imported, locked to `trust_remote_code=False`, and CPU-first.

### E. Dashboard-to-Engine & Reporting Integrity
- Every KPI, queue row, trend rate, and PDF summary in `dashboard/view_models.py` and `reporting/regional_brief.py` aggregates directly from `DashboardWorkspace` (`raw_records`, `predictions`, `dedup_results`, `policy_alerts`, `anomaly_signals`, `escalations`).
- Global filters produce immutable `FilteredView` projections without mutating workspace artifacts; missing routing mappings raise `UNASSIGNED (Routing Config Problem)`; WoW comparison renders only when >=10 days span two non-empty 7-day slices; CSV exports neutralize spreadsheet formulas (`'=`, `'+`, etc.) without mutating `RawRecord.raw_text`; ReportLab PDFs escape XML and mask display PII.

### F. Security, Privacy & Reproducibility
- Verified upload guards (`50 MiB` byte limit, `100,000` row limit, fail-closed `ValueError`), blocked model/archive uploads (`.joblib`, `.pkl`, `.pt`, `.zip`, etc.), trusted `.joblib` directory discovery (`discover_trusted_model_artifacts()`), remote URI rejection, `yaml.safe_load`, `SanitizingLogFilter`, `.streamlit/config.toml`, and `git grep` secret scan (`0` credentials/keys; only expected test/guard mentions of `trust_remote_code`).
- Clean-clone installation verified on Python `3.11.18` with `scripts/setup_dev.sh --dashboard` and zero `torch`/`transformers` packages or `/Users/`/`/home/` hardcoded paths.

---

## 4. Phase 3 — End-to-End Validation & Synthetic 40k Performance

### Representative Scenario Verification (Executed Directly)
| Scenario | Observed Verification Result |
|---|---|
| Full Demo Workflow (`SYNTHETIC_DEMO_ONLY`, `seed=42`) | `363` records, `8` stores, all 4 channels & 5+ language groups, `108` safety reviews, `DEMO-ST-04` burst (`Cold_Chain_Failure` → `Supply Chain`), `DEMO-ST-06` CUSUM drift (`Billing_POS_Failure` → `Digital`, `CUSUM M=16.90`, `q_BY=2.24e-4`), all 5 teams active, `80,756 B` sanitized CSV brief, South (`4,388 B`) & West (`4,303 B`) `%PDF-1.4` briefs (including synthetic banner post-`74f3a3c`) |
| Zero-alert + single angry review (`CALM-01`) | `n_policy_alerts = 0`, `operational_escalations = 0`, non-systemic `WATCHLIST` (`0` false operational escalation) |
| Missing optional metadata (`source_channel, store_id, timestamp, raw_text` only) | Processed cleanly with explicit metadata warning & conservative dedup defaults |
| Empty filter slice / Empty dataset input | Filter slice returns `0` records & `wow_available=False` cleanly; empty `run_level1_pipeline([], ...)` raises explicit `ValueError` |
| Unknown store / Invalid taxonomy mismatch | Both fail closed with explicit `ValueError` |
| Mixed TZ-aware (`Z`, `+05:30`) + naive timestamps | Reproduced `TypeError` pre-fix (`DEF-02`), then verified normalized cleanly to naive UTC after `74f3a3c` |

### Separated Component Timings (Synthetic Benchmarks — NOT Real RT-05 Accuracy)
- **Target 40,000-Record Synthetic Batch (`40` stores, `400` store×issue hypotheses, Apple M4 CPU, `SYNTHETIC_DEMO_ONLY`):**
  - Ingestion (Parquet write + Polars read + `validate_raw_records`): **`0.246s`** (`162,600.1 rec/s`)
  - Normalisation (`normalize_batch`): **`1.2165s`**
  - Exact Deduplication (`deduplicate_exact`): **`0.5198s`**
  - Parallel Safety Policy Gate (`evaluate_policy_batch`): **`7.6036s`**
  - Level 1 TF-IDF Classification (`run_level1_inference`): **`1.4344s`** (`27,886.9 rec/s`)
  - Regional PDF Generation (`4` regions via ReportLab): **`0.0155s`**
  - **Full End-to-End 7-Stage Pipeline (`run_level1_pipeline`):** **`14.2178s`**
- **Streamlit Dashboard (`AppTest`, 239-record Demo Workspace):**
  - Cold initial load + demo train/pipeline + first page render: **`1.358s`**
  - Subsequent cached page navigation (average across 4 pages): **`0.031s`** per page
- **Optional MuRIL Encoder (`google/muril-base-cased`, prior recorded hardware benchmark in `LEVEL2_HANDOFF.md`):**
  - CPU best: `91.41 rec/s` (`batch_size=4`, `64` texts, `max_length=160`); MPS best: `186.33 rec/s` (`batch_size=4`).

---

## 5. Phase 4 — Automated Testing & Coverage Results

- **Full Repo Suite With Optional `[muril]` (`78` tests collected, executed on post-fix code `74f3a3c`):**
  - **Result:** **`78 passed in 26.94s`** (`0` failed, `0` skipped)
  - **Branch Coverage (`.venv/bin/pytest --cov=src/feedback_engine --cov-branch --cov-report=term-missing -ra`):**
    - **Total:** **`4,177` statements (`293` missed), `1,296` branches (`214` missed), `90%` combined branch coverage**
    - Key modules: `regional_brief.py` (`100%`), `escalation.py` (`100%`), `config.py` (`100%`), `dev_fixtures.py` (`100%`), `cleaner.py` (`99%`), `exact.py` (`99%`), `guardrail.py` (`97%`), `data_loader.py` (`97%`), `multiple_testing.py` (`96%`), `runner.py` (`95%`), `loader.py` (`95%`), `view_models.py` (`93%`), `classifier.py` (`91%`), `security.py` (`87%`), `views.py` (`87%`), `readiness.py` (`83%`), `app.py` (`82%`), `muril_encoder.py` (`81%`), `model_comparison.py` (`80%`)
- **Isolated Clean-Clone Verification Without `torch`/`transformers` (prior to `74f3a3c`, verifying core/CI extra separation):**
  - `bash scripts/setup_dev.sh --dashboard`: installed cleanly without `torch` or `transformers` (`pip check` clean)
  - `make test`: **`70 passed, 7 skipped in 49.23s`** (all 7 skipped tests explicitly reported `Optional [muril] extra ('torch') not installed`)
  - `make test-cov`: **`70 passed, 7 skipped in 21.48s`**, `88%` statement coverage (`4,170` statements)

---

## 6. Phase 5 — Consolidated Defect Register

| ID | Severity | File & Function | Reproduction & Evidence | Impact | Resolution / Status |
|---|---|---|---|---|---|
| `DEF-01` | **P1** | `src/feedback_engine/reporting/regional_brief.py`: `build_regional_summary()`, `export_regional_brief_pdf()` | Checking `rec.provenance_tag == "SYNTHETIC_DEV_ONLY"` returned `is_synthetic_dev = False` on `SYNTHETIC_DEMO_ONLY` datasets (`make demo`). | Demo PDFs omitted synthetic fixture disclaimer banner. | **Fixed in `74f3a3c`:** detect any `SYNTHETIC_*` tag, expose `synthetic_tags`, render detected tag(s) in PDF banner; regression assertion added in `tests/test_release_demo.py`. |
| `DEF-02` | **P1** | `src/feedback_engine/ingestion/loader.py`: `validate_raw_records()` | Loading CSV/JSONL mixing `2026-11-01T10:00:00Z` with naive timestamps raised `TypeError: can't compare offset-naive and offset-aware datetimes` in `run_level1_pipeline()`. | Organiser mixed-channel feeds passing `readiness.py` crashed pipeline & dashboard loader. | **Fixed in `74f3a3c`:** convert tz-aware `RawRecord.timestamp` cleanly to naive UTC inside `validate_raw_records()`; regression test added in `tests/test_release_demo.py`. |
| `DEF-03` | **P3** | `src/feedback_engine/dashboard/data_loader.py:506` & `views.py:114` | Log line and header badge print `"SYNTHETIC_DEV_ONLY"` when `is_synthetic_demo=True`, even when loaded data carries `SYNTHETIC_DEMO_ONLY`. | Minor label wording nuance; prominent yellow `SYNTHETIC DEMONSTRATION DATA` warning still displays on all pages. | **Recorded as P3** (left untouched so existing UI copy expectations stay stable). |
| `DEF-04` | **P3** | `anomaly/multiple_testing.py` & `evaluate_model_candidates.py` | Seed stride `seed + 100003 + batch_idx * 7919` is collision-free for `M <= 7,919`; Apple Silicon dual `libomp` requires `torch` import before `lightgbm` (handled in CLI script). | Scale / platform operational boundary only. | **Documented** in `LEVEL1_SIGNOFF.md` & `LEVEL2_HANDOFF.md`. |
| `DEF-05` | **Blocker (External)** | Organiser Round 2 inputs & offline wheel audit | Real RT-05 `~40k` corpus, ~30-class taxonomy, human labels (`0` rows), `evaluate.py`, and online `pip-audit` CVE feed unavailable locally. | Real-world accuracy & CVE scan unverified until Round 2 release / CI online run. | **Documented honestly** (no fake metrics generated). |

---

## 7. Pre-Promotion Plan (Strict One-Iteration-at-a-Time to `origin/main`)

Base on `origin/main`: `fe22206` (`main` untouched). Source commits promoted strictly sequentially in an isolated `git worktree`:
1. **Iteration 1:** `b70c7ac` (`docs(level1): record final statistical sign-off evidence`)
2. **Iteration 2:** `4532e84` (`feat(dashboard): build operational Voice-of-Store dashboard`)
3. **Iteration 3:** `04f5264` (`test(dashboard): harden interactions, validation and operational workflows`)
4. **Iteration 4:** `1d75490` (`feat(muril): add optional frozen multilingual encoder and benchmark`)
5. **Iteration 5:** `db8b4dc` (`docs(level2): add model evaluation and project handoff`)
6. **Iteration 6:** `d52f25e` (`feat(data): prepare RT-05 validation and annotation workflows`)
7. **Iteration 7:** `4f98952` (`fix(security): harden feedback ingestion and data handling`)
8. **Iteration 8:** `effc9cd` (`chore(release): add reproducible setup, CI and demo workflow`) + `74f3a3c` (`fix(release): detect SYNTHETIC_DEMO_ONLY PDF banners and normalize ingestion timestamps`)

---

## 8. Final Post-Promotion Verification & Release Record (`RELEASE COMPLETE`)

- **Final Status:** **`RELEASE COMPLETE`** — All eight iterations independently verified, sequentially cherry-picked onto `main`, tested against quality gates, and separately pushed and verified on `origin/main`.
- **Final `main` (`origin/main`) Commit Hash:** `21b455096d55184cdae554868013aaea25547ab6` (`21b4550`, atop frozen Level 1 baseline `fe22206`)
- **Development Branch Pre-Audit Code Parity:** `level2/overnight-build` code matches `origin/main` cleanly (`git diff main level2/overnight-build -- ':!docs/FINAL_SYSTEM_AUDIT.md'` empty; local backup ref `backup/level2-overnight-build-pre-promotion` retained at `effc9cd`).

| Iteration | Commit(s) (Source -> Promoted) | Tests Passed | Separate Push Successful | Remote `main` Hash |
|---|---|---|---|---|
| **1 — Level 1 Sign-off** | `b70c7ac` -> `a812c0c` | `36 passed in 3.57s` | Yes (`fe22206..a812c0c`) | `a812c0c` |
| **2 — Operational Dashboard** | `4532e84` -> `4dc0c6e` | `43 passed in 5.46s` + `AppTest` | Yes (`a812c0c..4dc0c6e`) | `4dc0c6e` |
| **3 — Dashboard QA** | `04f5264` -> `150320a` | `44 passed in 5.43s` + `AppTest` | Yes (`4dc0c6e..150320a`) | `150320a` |
| **4 — MuRIL Encoder** | `1d75490` -> `31fd6e2` | `54 passed in 7.65s` + lazy load & CLI `--help` | Yes (`150320a..31fd6e2`) | `31fd6e2` |
| **5 — Evaluation & Handoff** | `db8b4dc` -> `75a9723` | `60 passed in 14.52s` + `--mode check-data` (exit `2`) | Yes (`31fd6e2..75a9723`) | `75a9723` |
| **6 — Data Readiness & Annotation** | `d52f25e` -> `b6a560f` | `66 passed in 16.62s` + `validate_round2_data --help` | Yes (`75a9723..b6a560f`) | `b6a560f` |
| **7 — Security & Privacy** | `4f98952` -> `6273673` | `73 passed` + `AppTest` + secret scan | Yes (`b6a560f..6273673`) | `6273673` |
| **8 — CI, Demo Release & Fixes** | `effc9cd`, `74f3a3c` -> `2aacb87`, `21b4550` | `78 passed` + Demo E2E + PDFs + `AppTest` + secret scan | Yes (`6273673..21b4550`) | `21b4550` |

### Final Post-Promotion Verification Summary (`origin/main` @ `21b4550`)
- **Full Pytest Suite (with `[muril]`):** **`78 passed in 18.17s`** (`0` failed, `0` skipped); branch coverage recorded prior on identical source `74f3a3c` (`78 passed in 26.94s`, **`90%`** combined branch coverage across `4,177` statements / `1,296` branches).
- **Clean-Clone Separation (without `torch`/`transformers`, recorded on `effc9cd`):** `70 passed, 7 skipped` (`88%` statement coverage), explicitly reporting `Optional [muril] extra ('torch') not installed`.
- **End-to-End Demo & PDF Verification on Final `main` (`21b4550`):** `363` `SYNTHETIC_DEMO_ONLY` records across `8` stores (`108` policy alerts, `80` hypotheses, `160` escalations); South (`4,547 B`) & West (`4,458 B`) `%PDF` briefs verified with `synthetic_tags=['SYNTHETIC_DEMO_ONLY']`; headless Streamlit `AppTest` smoke check passed.
- **MuRIL Status:** Optional `google/muril-base-cased` encoder disabled by default; recommendation remains `RETAIN_TFIDF_BASELINE` until real organiser RT-05 annotations become available.
- **Git & Hygiene Verification:** `git diff main origin/main` empty, `git diff --check` clean, secret scan clean, zero unpromoted iterations, `level2/overnight-build` preserved intact.
