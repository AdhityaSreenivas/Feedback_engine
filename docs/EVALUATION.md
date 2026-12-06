# Evaluation & Verification Record

This document consolidates current test, statistical verification, benchmark throughput, and data-validation results for **Feedback Engine**, cleanly separated by experiment type and dataset provenance.

---

## 1. Automated Test Suite & Branch Coverage

### Final `main` Verification (With Optional `[muril]` Installed)
- **Branch / Commit:** `main` (`21b4550`, identical source tree to `level2/overnight-build` pre-audit code `74f3a3c`)
- **Command:** `.venv/bin/pytest -v -ra`
- **Result:** **`78 passed in 18.17s`** (`0` failed, `0` skipped)
- **Branch Coverage (`.venv/bin/pytest --cov=src/feedback_engine --cov-branch --cov-report=term-missing -ra` executed on identical source `74f3a3c`):**
  - **`78 passed in 26.94s`**
  - **Combined Total:** **`90%`** coverage across **`4,177` statements** (`293` missed) and **`1,296` branches** (`214` missed)
  - Selected modules: `reporting/regional_brief.py` (`100%`), `routing/escalation.py` (`100%`), `config.py` (`100%`), `evaluation/dev_fixtures.py` (`100%`), `normalisation/cleaner.py` (`99%`), `dedup/exact.py` (`99%`), `policy/guardrail.py` (`97%`), `dashboard/data_loader.py` (`97%`), `anomaly/multiple_testing.py` (`96%`), `ingestion/loader.py` (`95%`), `evaluation/runner.py` (`95%`), `dashboard/view_models.py` (`93%`), `models/classifier.py` (`91%`), `security.py` (`87%`), `dashboard/views.py` (`87%`), `ingestion/readiness.py` (`83%`), `dashboard/app.py` (`82%`), `features/muril_encoder.py` (`81%`), `evaluation/model_comparison.py` (`80%`).

### Isolated Clean-Clone Verification (Without `torch` or `transformers`)
- **Commit Tested:** `effc9cd` in isolated temporary clone via `bash scripts/setup_dev.sh --dashboard`
- **Installed Packages Check:** `pip check` clean; verified `torch` and `transformers` absent (`importlib.util.find_spec(...) is None`)
- **`make test`:** **`70 passed, 7 skipped in 49.23s`** — all 7 skipped unit tests explicitly reported `Optional [muril] extra ('torch') not installed`
- **`make test-cov`:** **`70 passed, 7 skipped in 21.48s`**, **`88%`** statement coverage (`4,170` statements)

---

## 2. Level 1 Statistical Null & Large-Family Verification (`fe22206`)

Recorded in [`docs/verification/LEVEL1_SIGNOFF.md`](verification/LEVEL1_SIGNOFF.md) against frozen `anomaly/` modules (unchanged between `fe22206` and `main` `21b4550`):

### 1,000-Trial Sparse Global-Null Verification (`10 stores x 30 issues = 300 hypotheses`)
- **Setup:** Synthetic Gamma-Poisson global-null simulation (`21` history + `3` guard + `14` horizon days; store sizes `1,250–3,500`; latent rates from `Gamma(0.5, scale=1/33.3333)`; `fdr_alpha = 0.05`; runtime `65.1s`).
- **Results:**
  - False-alert trials: `5 / 1,000` (`5 / 300,000` hypotheses)
  - Empirical **FWER**: **`0.0050`** (`95%` Wilson CI `(0.00214, 0.01165)`)
  - Empirical **FDR** (`mean(V / max(R, 1))`): **`0.0050`** (`95%` Wilson CI `(0.00214, 0.01165)`)
  - Per-Hypothesis False-Alert Rate: **`0.000017`** (`95%` SE CI `(0.000002, 0.000031)`)

### `M = 750` Large-Family Adaptive Monte Carlo Benchmarks (Apple M4 CPU, pre-`fe22206`, identical `multiple_testing.py`)
| Scenario | `M` | Repetitions | Median Runtime | `p95` / Max | Peak Heap / RSS |
|---|---|---|---|---|---|
| Ordinary Nulls | `750` | `10` | `0.6624s` | `0.6920s` / `0.7125s` | `11.13 MB` / `116.72 MB` |
| `10` Near-Threshold | `750` | `10` | `0.7096s` | `0.7262s` / `0.7361s` | `11.14 MB` / `119.62 MB` |
| `5` Burst + `5` Gradual | `750` | `10` | `1.2566s` | `1.2592s` / `1.2599s` | `16.48 MB` / `132.47 MB` |
| Stress (`100` Gradual + `50` Near) | `750` | `5` | `6.9103s` | `7.0270s` / `7.0404s` | `16.48 MB` / `135.05 MB` |

---

## 3. End-to-End Pipeline, Dashboard & Synthetic Scale Timings

All timings below were measured on Apple M4 (`10` CPU cores, `16 GiB` RAM) using **`SYNTHETIC_DEMO_ONLY`** / **`SYNTHETIC_DEV_ONLY`** inputs and do **not** measure real-world RT-05 model accuracy:

### 40,000-Record Target Scale Run (`40` stores, `400` store × issue hypotheses, `1` run)
| Pipeline Stage | Observed Runtime | Observed Throughput |
|---|---|---|
| Ingestion (`persist_raw_artifacts` → Parquet → `read_tabular_file` → `validate_raw_records`) | `0.246s` | `162,600.1 rec/s` |
| Channel-aware Normalisation (`normalize_batch`) | `1.2165s` | `~32,881 rec/s` |
| Identity-Aware Exact Deduplication (`deduplicate_exact`) | `0.5198s` | `~76,952 rec/s` |
| Parallel Safety Policy Guardrail (`evaluate_policy_batch`) | `7.6036s` | `~5,261 rec/s` |
| Level 1 TF-IDF + LogisticRegression Inference (`run_level1_inference`) | `1.4344s` | `27,886.9 rec/s` |
| ReportLab Regional PDF Export (`4` regions) | `0.0155s` | — |
| **Full 7-Stage Pipeline (`run_level1_pipeline`)** | **`14.2178s`** | — |

### Dashboard & Demo Workflow Checks (`main` @ `21b4550`)
- **Demo E2E (`SYNTHETIC_DEMO_ONLY`, `363` records, `8` stores):** `READY_FOR_PIPELINE` (`accepted=363/363`), `108` policy alerts, `2` statistical `OPERATIONAL_ESCALATION` alerts (`DEMO-ST-04` burst + `DEMO-ST-06` drift), `South` (`4,547 B`) & `West` (`4,458 B`) `%PDF-1.4` briefs carrying explicit `SYNTHETIC_DEMO_ONLY` banner.
- **Dashboard `AppTest` Timing (`239`-record Demo Mode):** Cold load + pipeline + initial render **`1.358s`**; subsequent cached navigation across 4 pages **`0.031s`** average per page.

### Optional MuRIL Benchmark (`google/muril-base-cased`, recorded in `LEVEL2_HANDOFF.md`)
- `64` multilingual records, `max_length=160`, `5` repeats across batch sizes `1, 4, 8, 16`:
  - **CPU best:** `91.41 rec/s` (`batch_size=4`, median `10.94 ms/rec`, peak RSS `1013.05 MB`).
  - **MPS best:** `186.33 rec/s` (`batch_size=4`, median `5.37 ms/rec`, max abs diff vs. CPU `1.19e-07`).

---

## 4. Real-Data Classification Gap (Unresolved)

Because genuine organiser Round 2 datasets, the ~30-class operational taxonomy, human-adjudicated RT-05 labels (`0` rows today), and `evaluate.py` are not yet available:
- **Real-world classification metrics (`F1`, `HIGH` severity recall, `P(actionable)` Brier/ECE) are unmeasured.**
- When labels arrive, execute the leakage-free gate:
  ```bash
  .venv/bin/python scripts/evaluate_model_candidates.py --mode evaluate \
    --annotations-file path/to/adjudicated_rt05.csv \
    --feedback-file path/to/round2_feedback.parquet \
    --store-master path/to/store_master.csv \
    --json-out outputs/model_comparison_report.json
  ```
