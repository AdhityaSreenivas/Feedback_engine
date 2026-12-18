# Evaluation & Verification Record

> **Legacy document (pre-R5).** This describes the Feedback Engine as it was before the RT-05
> organiser data was released: synthetic demonstration data and an older schema. Statements about
> data or labels not yet released, "NOT EVALUATED" results, test counts and branch state are out of
> date. For the RT-05 submission, see the [root README](../../README.md) and the
> [project report](r5/PROJECT_REPORT.md).

This document consolidates the current verified test suite, Quality Gate 1–3 audits, Policy Guardrail v2 evaluations, statistical calibration results, uninstrumented 40,000-record throughput benchmarks, and Round 2 readiness checks for **Feedback Engine**, strictly separated by experiment type and provenance.

> **Provenance & Real-Data Boundary:** All classification benchmarks, Monte Carlo stress campaigns, challenge suites, and 40k capacity runs below use **`SYNTHETIC_DEV_ONLY`**, **`SYNTHETIC_DEMO_ONLY`**, or unreviewed candidate suites (`SYNTHETIC_CANDIDATE_UNREVIEWED_NO_HUMAN_GROUND_TRUTH` / `SYNTHETIC_CANDIDATE_AWAITING_HUMAN_REVIEW`). Real-world `RT-05` classifier accuracy remains **`NOT EVALUATED — NO VALID RT-05 LABELS`** until organiser Round 2 data arrives.

---

## 1. Automated Test Suite & Branch Coverage

### Latest Verification (`validation-sprint-post-build` @ `fac0c63`, With Optional `[muril]` Installed)
- **Full Audit Ledger:** [`POST_BUILD_VALIDATION_SPRINT.md`](verification/POST_BUILD_VALIDATION_SPRINT.md) (`WS1 dfb5da2`, `WS2 4b56850`, `WS3 fac0c63`)
- **Command:** `.venv/bin/pytest --cov=src/feedback_engine --cov-branch --cov-report=term-missing -q`
- **Result:** **`136 passed in 48.77s`** (`0` failed, `0` skipped)
- **Combined Statement + Branch Coverage:** **`90%`** across **`5,150` statements** (`346` missed) and **`1,684` branches** (`276` missed):
  - `100%`: `config.py`, `dev_fixtures.py`, `models/infer.py`, `routing/escalation.py`
  - `99%`: `contracts/schemas.py`, `dedup/exact.py`, `normalisation/cleaner.py`, `reporting/regional_brief.py`
  - `95–98%`: `anomaly/detectors.py` (`98%`), `anomaly/baseline.py` (`96%`), `anomaly/multiple_testing.py` (`96%`), `features/tfidf_features.py` (`96%`), `dashboard/data_loader.py` (`95%`), `evaluation/splits.py` (`95%`), `ingestion/loader.py` (`95%`), `logging_utils.py` (`95%`)
  - `81–94%`: `evaluation/runner.py` (`94%`), `dashboard/view_models.py` (`93%`), `models/classifier.py` (`92%`), `policy/guardrail.py` (`91%`), `annotation/workflow.py` (`89%`), `dashboard/views.py` (`88%`), `evaluation/metrics.py` (`88%`), `ingestion/readiness.py` (`88%`), `annotation/guardrail_review.py` (`87%`), `security.py` (`87%`), `models/train.py` (`85%`), `routing/dispatcher.py` (`85%`), `dashboard/app.py` (`82%`), `evaluation/model_comparison.py` (`82%`), `evaluation/official_harness.py` (`82%`), `features/muril_encoder.py` (`81%`).

### PyTorch-Free Core & CI Separation (`[dev,dashboard]`)
- Core, tests, and Streamlit UI exclude `torch` and `transformers`. GitHub Actions (`.github/workflows/ci.yml`) runs `.venv/bin/pytest` directly on `.[dev,dashboard]` alongside end-to-end demo & PDF verification.
- **Verified in isolated fresh Python `3.11.18` venv on `fac0c63` (`pip install -e ".[dev,dashboard]"`):** `pip check` clean (`No broken requirements found`), `torch` & `transformers` absent, **`129 passed, 7 skipped in 59.21s`** (all `7` skipped tests are optional `[muril]` `torch` tests via `pytest.importorskip("torch")`), plus `make demo && make clean-demo` verified.
- **PyPI Dependency Audit (`pip-audit`):** Scanned `.venv/lib/python3.11/site-packages` against PyPI advisories -> **`No known vulnerabilities found`** (`feedback-engine 0.1.0` skipped as local editable non-PyPI package).

---

## 2. Quality Gate 1 — Policy Guardrail v2 & Independent Blinded Review

Full audits: [`POLICY_GUARDRAIL_V2.md`](verification/POLICY_GUARDRAIL_V2.md), [`POLICY_GUARDRAIL_INDEPENDENT_REVIEW.md`](verification/POLICY_GUARDRAIL_INDEPENDENT_REVIEW.md), and [`POST_BUILD_VALIDATION_SPRINT.md`](verification/POST_BUILD_VALIDATION_SPRINT.md).

| Evaluation Suite | Provenance Tag | `N` (`Pos/Neg`) | `TP / FP / FN / TN` | Precision | Recall | `F1` | Routing Errors |
|---|---|---:|---:|---:|---:|---:|---:|
| **Frozen 56-Case Historical Regression (`v1` was `F1=0.6897`)** | `SYNTHETIC_DEV_ONLY` | `56` (`32/24`) | `32 / 0 / 0 / 24` | `1.0000` | `1.0000` | `1.0000` | `0` |
| **v2 Context & Ambiguity Dev Suite** | `SYNTHETIC_DEV_ONLY` | `22` (`10/12`) | `10 / 0 / 0 / 12` | `1.0000` | `1.0000` | `1.0000` | `0` |
| **Set 3 Unreviewed Synthetic Candidate** | `SYNTHETIC_CANDIDATE_UNREVIEWED_NO_HUMAN_GROUND_TRUTH` | `48` (`28/20`) | `28 / 4 / 0 / 16` | `0.8750` `[0.7193, 0.9503]` | `1.0000` `[0.8794, 1.0000]` | `0.9333` | `0` |
| **Quality Gate 1 Multilingual/Adversarial Blinded Kit** | `SYNTHETIC_CANDIDATE_AWAITING_HUMAN_REVIEW` | `128` (`64/64`) | `55 / 27 / 9 / 37` *(unreviewed diagnostic)* | `0.6707` *(diag.)* | `0.8594` *(diag.)* | `0.7534` *(diag.)* | `0` (`55/55` TP) |

- **Human Review Status:** **`BLOCKED_PENDING_HUMAN_REVIEW`** (`0` completed human annotations across legacy [`policy_guardrail_independent_review_blinded.csv`](../data/annotations/policy_guardrail_independent_review_blinded.csv) and the two-reviewer shuffled packet [`data/annotations/qg1_reviewer_packet/`](../data/annotations/qg1_reviewer_packet/)). [`evaluate_policy_guardrail_human_review.py`](../scripts/evaluate_policy_guardrail_human_review.py) exits `2` (`BLOCKED_PENDING_HUMAN_REVIEW`) until two independent reviewers and an adjudicator record genuine labels.
- **Root Causes Diagnosed & Queued (Unmerged Pending Human Sign-Off):** Cross-lingual stem collision (`\baag[a-z]*\b` matching Tamil `"aagiduchu"`), SOV disjunctive negation window (`X किंवा Y नाही` missing `t_end + 4`), missing Hindi `"हटाया"` / `"लेकिन"` / `"चिंगारी"` / `"धुआं"`, allergen food SKU polysemy (`peanut`/`sesame`/`moongphali`), and Hinglish SOV non-food expiry phrases remain unmerged in `guardrail.py` / `safety_lexicons.yaml`.

---

## 3. Quality Gate 2 — Statistical Calibration & Overdispersion Audit (`CONDITIONAL PASS`)

Reproduces and expands [`STATISTICAL_VALIDATION_V2.md`](verification/STATISTICAL_VALIDATION_V2.md) (`11,760` datasets / `~30.00B` draws) via [`STATISTICAL_CALIBRATION_AUDIT.md`](verification/STATISTICAL_CALIBRATION_AUDIT.md) (`22,459,501,996` MC draws across `25,700` scenario datasets, `3,120` repeated-horizon sweeps, and `136,000` marginal draws) at exact production threshold **`q_BY <= 0.05`**:

- **Well-Specified Gamma–Poisson Global Nulls (`PASS`, `11` regimes / `10,500` datasets):** `FDR = FWER = 0.0020–0.0190 <= 0.05` across `M = 100..1,200`, weekday variation, `17x` exposure disparity, `20%` `2`-day cold starts, static correlation, sparse (`0.0125/d`) through high (`1.0/d`) baselines, and `60`-day histories — with balanced false-alert burden across Express (`0.000056`), Standard (`0.000053`), and Flagship (`0.000050`) stores.
- **GP & Correlated Mixed Alternatives (`PASS`, `13` regimes / `8,400` datasets):** Empirical **`FDR = 0.0025–0.0203 <= 0.05`** even on dense alternative families where `FWER` rises, with strong-incident recall `0.7455–0.9175` (mean delay `2.41–2.88d`).
- **Overdispersion & Repeated-Horizon Operating Envelope (`CONDITIONAL PASS`):**
  - Exact Oracle fixed-$\lambda$ isolation confirms **zero code defects** in [`src/feedback_engine/anomaly/`](../src/feedback_engine/anomaly/__init__.py); extra-Poisson daily overdispersion breaks conditional-Poisson likelihood assumptions (`NB2 phi=2.0` at `M=300` yields **`0.0580`** `[0.0486, 0.0691]` across `B=2,000`, concentrating `58.5%` in flagships and rising to `0.7550` at `1.0/d`; `Linear-VMR >= 1.25` fails nominal GP FWER `0.1440–0.9350` and breaks mixed BY FDR at `VMR >= 1.5`).
  - `26` consecutive unadjusted 14-day horizons accumulate **`0.2250`** `[0.1595, 0.3076]` yearly cumulative FWER (`LORD++`/`SAFFRON` noted for continuous multi-week deployments).
- **Deterministic Incident Challenge Re-Verification:** [`scripts/run_incident_challenge.py`](../scripts/run_incident_challenge.py) scenarios **A–H `8 / 8` passed**.

---

## 4. Quality Gate 3 — Uninstrumented `40,000`-Record Pipeline Benchmark (`PASS`)

Full report: [`FINAL_40K_PERFORMANCE.md`](verification/FINAL_40K_PERFORMANCE.md) and [`POST_BUILD_VALIDATION_SPRINT.md`](verification/POST_BUILD_VALIDATION_SPRINT.md). Measured uncontended on **Apple M4** (`10` CPU cores, `16.0 GiB` RAM, Python `3.11.18`, `SYNTHETIC_DEV_ONLY`, unreduced `monte_carlo_null_simulations = 400`, isolated fresh subprocesses **without `tracemalloc`**):

- **Latest Re-Verification (`validation-sprint-post-build` @ `fac0c63`, `3` isolated subprocesses, `40,000 × 25 × 30`):** **`22.4727s`** scoring median (`[21.7312s, 22.7043s]`, **`1,779.94 rec/s`**), **`31.5803s`** w/ chronological training (`[31.4911s, 31.8714s]`), **`1,222.59 MiB`** median RSS (`15,514,029` MC draws @ `seed=42`; stage-timed un-traced `22.35s`: `statistical_detection` `7.00s`, `policy_checks` `5.41s`, `classification` `3.55s`, `schema_validation` `3.11s`).

### Historical Gate 3 Cross-Scale Latency & Memory (`scripts/run_final_40k_benchmark.py`)
| Matrix (`Records × Stores × Cats`) | Reps | Hypotheses (`M`) | MC Draws (`seed=42`) | Scoring Wall Median `[Min, Max]` | w/ Train Median | Throughput (`rec/s`) | Peak RSS Median (`MiB`) |
|---|---:|---:|---:|---|---|---|---|
| `1,000 × 10 × 10` | `3` | `100` | `63,685` | `0.5478s` `[0.5449, 0.5508]` | `0.6886s` | `1,825.5` | `313.53` |
| `10,000 × 10 × 10` | `3` | `100` | `330,010` | `3.8410s` `[3.8079, 3.8457]` | `4.7483s` | `2,603.5` | `620.86` |
| `40,000 × 10 × 10` | `3` | `100` | `591,075` | `15.4102s` `[15.4030, 15.4974]` | `19.5533s` | `2,595.7` | `1,402.78` |
| **`40,000 × 25 × 30`** | **`3`** | **`750`** | **`15,514,029`** | **`21.8347s`** `[21.3180, 21.9550]` | **`30.8849s`** | **`1,831.95`** | **`1,450.34`** |
| `40,000 × 40 × 30` *(stress)* | `1` | `1,200` | `34,646,511` | `27.1544s` | `35.9860s` | `1,473.1` | `1,428.19` |

- **Resolved Earlier `223.21s` Discrepancy & Lossless `5.4x` Policy Speedup:** Removing `tracemalloc` overhead (`5.13x` artificial slowdown on pre-opt code: `233.25s -> 44.69s`) plus applying pre-compiled batch union prefilters, skipped redundant normalizations, fuzzy memoization, and lazy tokenization in [`guardrail.py`](../src/feedback_engine/policy/guardrail.py) cut `policy_checks` from **`28.95s -> 5.37s`** (`5.4x`, **SHA-256 bit-for-bit identical** outputs across `40k` clean & incident batches).
- **Un-Traced Stage Share (`40k × 25 × 30`, `21.78s` stage-timed `seed=42`):** `statistical_detection` `6.93s` (`31.8%`) -> `policy_checks` `5.37s` (`24.7%`) -> `classification` `3.26s` (`15.0%`) -> `schema_validation` `3.02s` (`13.9%`) -> `normalisation` `1.82s` (`8.4%`) -> `dashboard_preparation` `0.60s` -> `deduplication` `0.56s` -> `pdf_generation` `0.10s` -> `routing` `0.08s` -> `ingestion` `0.04s`. *(Separate `tracemalloc` run measured `852.52 MiB` traced heap peak.)*

### Dashboard & Optional MuRIL Latency Checks
- **Demo E2E (`SYNTHETIC_DEMO_ONLY`, `363` records, `8` stores):** `READY_FOR_PIPELINE` (`accepted=363/363`), `108` policy alerts, `2` statistical `OPERATIONAL_ESCALATION` alerts (`DEMO-ST-04` burst + `DEMO-ST-06` drift), `South` (`4,658 B`) & `West` (`4,548 B`) `%PDF-1.4` briefs carrying explicit `SYNTHETIC_DEMO_ONLY` banner; `AppTest` 7-page checks passing in pytest suite.
- **Optional MuRIL Benchmark (`google/muril-base-cased`, recorded in [`LEVEL2_HANDOFF.md`](LEVEL2_HANDOFF.md) & [`MODEL_READINESS.md`](verification/MODEL_READINESS.md)):** `64`-record compact run peaked at `91.41 rec/s` CPU (`186.33 rec/s` MPS); `128`-record `batch_size=8` M4 CPU achieved **`70.27 rec/s`** (`~9.5 min` extrapolated at `40k`, `1,167.27 MiB` max RSS).

---

## 5. Real-Data Classification Gap (Unresolved)

Because genuine organiser Round 2 datasets, the ~30-class operational taxonomy, human-adjudicated RT-05 labels (`0` rows today), and `evaluate.py` are not yet available:
- **Real-world classification metrics (`F1`, `HIGH` severity recall, `P(actionable)` Brier/ECE) remain unmeasured.**
- When labels arrive, execute the leakage-free gate:
  ```bash
  .venv/bin/python scripts/evaluate_model_candidates.py --mode evaluate \
    --annotations-file path/to/adjudicated_rt05.csv \
    --feedback-file path/to/round2_feedback.parquet \
    --store-master path/to/store_master.csv \
    --json-out outputs/model_comparison_report.json
  ```
