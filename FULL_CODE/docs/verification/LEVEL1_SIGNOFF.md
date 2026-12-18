# Feedback Engine — Level 1 Statistical Sign-off Record

> **Legacy document (pre-R5).** This describes the Feedback Engine as it was before the RT-05
> organiser data was released: synthetic demonstration data and an older schema. Statements about
> data or labels not yet released, "NOT EVALUATED" results, test counts and branch state are out of
> date. For the RT-05 submission, see the [root README](../../../README.md) and the
> [project report](../r5/PROJECT_REPORT.md).

- **Status:** Frozen and statistically verified on synthetic dev fixtures and Monte Carlo simulations
- **Frozen Level 1 Commit:** `fe22206362d39c6de4722d97dda22a10a5b53d5c` (`fe22206`, `origin/main`)
- **Verification Branch:** `level2/overnight-build`
- **Verification Date:** `2026-12-06`

> **Provenance & Scope Notice:** All classification metrics, calibration checks, performance benchmarks, and Monte Carlo simulations in this record were produced using **`SYNTHETIC_DEV_ONLY`** fixtures and parametric statistical simulations. Organiser Round 2 RT-05 labelled data has not been released or evaluated yet; therefore, **no real-world RT-05 classification accuracy, real-data threshold calibration, or production readiness is claimed.**

---

## 1. Environment & Dependency Baseline (`fe22206`)

| Component | Version |
|---|---|
| OS / Architecture | `macOS-26.5.2-arm64-arm-64bit` (Apple M4, `10` CPU cores, `16 GiB` RAM) |
| Python | `3.11.18` |
| `numpy` / `scipy` | `2.4.6` / `1.17.1` |
| `scikit-learn` / `lightgbm` | `1.9.1` / `4.7.0` |
| `polars` / `duckdb` / `pyarrow` | `2.2.0` / `2.0.1` / `26.0.1` |
| `pydantic` / `rapidfuzz` / `pyyaml` / `reportlab` | `2.14.4` / `3.14.7` / `6.0.4` / `5.1.3` |
| `pytest` / `pytest-cov` / `coverage` | `9.2.0` / `7.1.0` / `7.18.0` |

---

## 2. Frozen Level 1 Implementation Summary

1. **Stage 1 — Ingestion, Normalisation & Identity-Aware Deduplication:**
   - Schema-validated ingestion across 4 channels (`online_review`, `app_rating`, `staff_whatsapp`, `call_transcript`) preserving exact `raw_text` into Parquet/DuckDB (`src/feedback_engine/ingestion/loader.py`).
   - Exact and cross-channel provenance deduplication (`src/feedback_engine/dedup/exact.py`) using `copy_provenance_id`, `message_id`, `(source_record_id, ingestion_provenance)`, and `reporter_id` while preserving distinct customers with identical text (`INDEPENDENT_IDENTICAL`) and retaining unverified same-channel copies conservatively (`DUPLICATE_CANDIDATE`).
2. **Stage 2 — Parallel Deterministic Safety Policy Guardrail:**
   - Independent safety/allergen/hygiene/staff-misconduct rule layer (`src/feedback_engine/policy/guardrail.py`) with clause-aware negation suppression and quoted-denial retention, triggering mandatory `HIGH_SAFETY_REVIEW` (`final_severity = HIGH`) even at volume `1`.
3. **Stage 3 — Three-Head Baseline Classifier with Chronological Platt Calibration:**
   - Shared `Level1FeaturePipeline` (Char `3-5` TF-IDF + Word `1-2` TF-IDF + channel one-hot + metadata in `src/feedback_engine/features/tfidf_features.py`) feeding three separate heads (`issue_type`, `pred_severity`, `actionability`) in `src/feedback_engine/models/classifier.py`.
   - `configs/model.yaml` sets Platt scaling (`preferred_method: "sigmoid"`, `allow_isotonic: false`, `min_samples_for_isotonic: 1000`) fitted strictly on a disjoint `20%` chronological calibration tail after fitting TF-IDF and base estimators strictly on the early `80%` prefix. Both `actionability_brier` and `actionability_ece` are reported in `src/feedback_engine/evaluation/metrics.py`.
4. **Stage 4–5 — Hierarchical Baseline & Multiple-Testing Anomaly Detection:**
   - Exposure weighting (`w_s`), pre-horizon weekday normalization (`gamma_d`), hierarchical empirical Bayes Gamma priors (`src/feedback_engine/anomaly/baseline.py`), exact Negative Binomial posterior predictive rolling bursts (`[2, 3]` days), and Poisson LLR CUSUM (`kappa = 3.5`, `min_mu0 = 0.005`) (`src/feedback_engine/anomaly/detectors.py`).
5. **Stage 6–7 — Deterministic Routing & Regional PDF Briefs:**
   - Four-way escalation disposition (`HIGH_SAFETY_REVIEW`, `OPERATIONAL_ESCALATION`, `WATCHLIST`, `SUPPRESSED`) across 5 owning teams (`src/feedback_engine/routing/escalation.py`) and ReportLab 1-page PDF briefs (`src/feedback_engine/reporting/regional_brief.py`).
6. **Disabled Level 2/3 Optional Components:**
   - `encode_with_frozen_muril()` (`src/feedback_engine/features/muril_encoder.py`, `level2_muril.enabled: false`) and `associate_incidents_level3()` (`src/feedback_engine/dedup/association.py`) remain disabled stubs guarded by explicit runtime errors.
   - `src/feedback_engine/dashboard/app.py` remains a minimal Stage 1 JSON placeholder (`0%` coverage) scheduled for full Level 2 development.

---

## 3. Verification of Complete Multiple-Testing Family (`fe22206`)

Inspected directly in `src/feedback_engine/evaluation/runner.py`, `src/feedback_engine/anomaly/baseline.py`, `src/feedback_engine/anomaly/multiple_testing.py`, and `tests/test_hardening_regression.py`.

1. **A Priori Family Definition (`src/feedback_engine/evaluation/runner.py:68-115`):**
   - `stores_by_id` is constructed from `store_master`; any record referencing an unknown `store_id` raises `ValueError`.
   - `configured_issues` is extracted directly from `cfg.taxonomy["issue_types"]` (empty taxonomy raises `ValueError`).
   - Both `model_bundle.issue_head.classes_` and all predicted `pred_issue` labels are validated against `configured_issues` (`ValueError` on any unmapped category).
   - `active_pairs = [(sid, iss) for sid in sorted(stores_by_id.keys()) for iss in configured_issues]` is fixed **before** consulting reporting-period observations or eligible counts (`n_hypotheses = len(active_pairs)`).
2. **Complete Prior Grid (`src/feedback_engine/evaluation/runner.py:135-210`):**
   - Both `hist_stats` (fed into `estimate_empirical_bayes_priors()`) and `val_priors_in` (30% out-of-sample pre-horizon validation) iterate over the full `active_pairs` Cartesian grid, ensuring zero-activity `(store, issue)` combinations enter empirical Bayes rate/variance estimation.
3. **Controlled `10 x 30 = 300` Fixture Verification (`fe22206`):**
   - **Baseline Run A (`0` extra current-horizon pairs):** `300` hypotheses tested (`291` with `observed_horizon_count == 0`, `9/9` historical-only pairs included, zero-activity pair `("ST-09", "Issue_Cat_25")` included, OOS baseline validation `n_obs = 3,300`).
   - **Run B (`+10` current-horizon pairs with zero history):** unchanged at `300` hypotheses.
   - **Run C (`+40` current-horizon pairs with zero history):** unchanged at `300` hypotheses.
   - **Unknown store & runtime taxonomy mismatch:** both rejected cleanly via `ValueError`.

---

## 4. Besag–Clifford Sequential Monte Carlo & BY Correction Scope

1. **Implemented Algorithm (`src/feedback_engine/anomaly/multiple_testing.py`):**
   - `compute_adaptive_mc_budget()` sets maximum CUSUM budget to `max(n_simulations, 2 * ceil(2 * M * H_M / fdr_alpha))` (`2x` resolution headroom above the rank-1 BY threshold `alpha / (2 * M * H_M)`).
   - `calibrate_horizon_pvalues_with_details()` runs Stage 1 (`n_simulations = 400`) jointly for NegBin burst and CUSUM, then applies **Besag–Clifford (1991) sequential stopping (`h = 25`)** with chunked (`<= 50,000`) vectorized Gamma-Poisson CUSUM batches (`max_s >= observed_cusum_max`): returns `(1 + c_exc) / (N_1 + 1)` when Stage 1 reaches `c_exc >= 25` (`>= 26/401 = 0.06484`), `25 / L_25` when continuation attains the 25th exceedance at step `L_25` (`<= 25/401 = 0.06234`), or `(1 + c_exc) / (max_mc_budget + 1)` on budget exhaustion.
   - **Previously Established Calibration Evidence (Audit 2, `multiple_testing.py` identical between audit and `fe22206`):**
     - `0 / 2,000` floating-point exact-tie mismatches between scalar `compute_poisson_cusum_series()` and vectorized `_cusum_exceed_mask()` (`max_abs_diff = 0.00e+00`).
     - Empirical null rejection rates (`p_cusum <= 0.05`): `0.0470` (`95%` CI `(0.0386, 0.0572)`) for ordinary moderate rates (`n = 2,000`), `0.0165` (`95%` CI `(0.0118, 0.0231)`) on sparse discrete ties (`n = 2,000`), `0.0475` (`95%` CI `(0.0390, 0.0577)`) with small `n_init = 50` (`n = 2,000`), and `0.0450` (`95%` CI `(0.0338, 0.0597)`) at `M = 300` and `M = 750` (`n = 1,000` each).
     - Known seed note: linear seed stride `seed + 100003 + batch_idx * 7919` is collision-free through `M <= 7,919`, only colliding if `M >= 7,920`.
2. **BY Correction Scope:**
   - `combine_dependent_pvalues()` (`min(1, 2 * min(p_cusum, p_burst_horizon))`) and `apply_by_fdr()` (`scipy.stats.false_discovery_control(..., method="by")`) control FDR and FWER **per single fixed reporting horizon (`fixed_horizon_days: 14`)** across the pre-defined `M = |S| x |I|` family. Cross-week / lifetime online FDR control (e.g., LORD++ / SAFFRON) is explicitly out of Level 1 scope (`configs/stats.yaml`).

---

## 5. Fresh `1,000`-Trial Sparse-Null Full-Family Verification (`fe22206`)

Executed directly on `fe22206` across **`1,000` independent sparse global-null datasets**, each testing the complete **`10 stores x 30 categories = 300`** pre-defined hypothesis grid (`300,000` total hypotheses evaluated through complete-grid `estimate_empirical_bayes_priors()`, `build_gamma_posterior()`, `compute_poisson_cusum_series()`, `rolling_window_burst_series()`, `calibrate_horizon_pvalues_monte_carlo(..., n_hypotheses=300)`, `combine_dependent_pvalues()`, and `apply_by_fdr()`):

- **Design Parameters:** `21` historical days + `3` guard days + `14` horizon days; store sizes `1,250..3,500`; latent store-issue baseline rates sampled from `Gamma(0.5, scale=1/33.3333)` (`~0.015/day` per unit exposure, averaging `64.0 / 300` non-zero historical cells and `236.0 / 300` zero-history cells per dataset); `seed_base = 20261206`; `fdr_alpha = 0.05`; runtime `65.1s`.

| Metric | Value | 95% Confidence Interval | Notes |
|---|---|---|---|
| Datasets with `>= 1` False Alert | `5 / 1,000` | — | — |
| Total False Alerts (`sum V`) | `5` | — | Out of `300,000` tested hypotheses |
| **FWER** (datasets with `R >= 1`) | **`0.0050`** | `(0.00214, 0.01165)` (Wilson) | Strictly `< 0.05` target |
| **Empirical FDR** (`mean(V / max(R, 1))`) | **`0.0050`** | `(0.00214, 0.01165)` (Wilson) | Equals FWER under global null (`V = R`) |
| **Per-Hypothesis False-Alert Rate** | **`0.000017`** | `(0.000002, 0.000031)` (SE) | Distinct from FDR; `5 / 300,000` |

*Comparison Note:* Before `fe22206`, outcome-dependent `active_pairs` (`mean M = 89.3`) under the same sparse-null regime yielded `FWER = 0.0300` (`6 / 200`); enforcing the complete `300`-hypothesis grid eliminated selection inflation cleanly.

---

## 6. Large-Family Performance Evidence Already Established (`M = 750` & Scaling)

Measured earlier on this Apple M4 host in isolated fresh subprocesses on the identical adaptive `multiple_testing.py` engine (`SYNTHETIC_DEV_ONLY`, pre-`fe22206`, zero algorithmic changes to `multiple_testing.py` in `fe22206`):

| Scenario | `M` | Reps | Early Stop (`400`) / Ext / Max | Total Sims | Median Runtime | `p95` / Max | Peak Heap / RSS |
|---|---|---|---|---|---|---|---|
| A: Ordinary Nulls | `750` | `10` | `706 / 44 / 0` | `385,199` | **`0.6624s`** | `0.6920s` / `0.7125s` | `11.13 MB` / `116.72 MB` |
| B: 10 Near-Threshold | `750` | `10` | `697 / 53 / 0` | `594,045` | **`0.7096s`** | `0.7262s` / `0.7361s` | `11.14 MB` / `119.62 MB` |
| C: 5 Burst + 5 Gradual | `750` | `10` | `697 / 43 / 10` | `4,699,928` | **`1.2566s`** | `1.2592s` / `1.2599s` | `16.48 MB` / `132.47 MB` |
| D: 100 Grad + 50 Near Stress | `750` | `5` | `563 / 87 / 100` | `44,641,903` | **`6.9103s`** | `7.0270s` / `7.0404s` | `16.48 MB` / `135.05 MB` |
| D_ALLMAX: All-750 Max Ceiling | `750` | `1` *(single-run bound)* | `0 / 0 / 750` | `323,908,500` | **`45.4410s`** | `45.4410s` | `16.49 MB` / `133.89 MB` |
| E: Scaling (`20 / 100 / 300 / 750`) | `20..750` | `10` each | — | `24.6k..6.79M` | `0.0192s`..`1.6100s` | `p95 <= 1.6235s` | `<= 16.48 MB` / `<= 133.02 MB` |

---

## 7. Current Regression Test & Coverage Results (`fe22206`)

- **Full Suite (`.venv/bin/pytest -ra`):** **`36 passed in 3.24s`** (`0` failed, `0` skipped).
- **Branch Coverage (`.venv/bin/pytest --cov=src/feedback_engine --cov-branch`):**
  - **Overall:** **`95.83%` statements** (`1,702 / 1,776`), **`86.69%` branches** (`430 / 496`, `58` partial branch lines), **`93.84%` combined**.
  - **Critical Path** (excluding Level 2 `dashboard/app.py` at `0%` and disabled stubs `dedup/association.py` & `features/muril_encoder.py`): **`96.91%` statements** (`1,694 / 1,748`), **`87.91%` branches** (`429 / 488`), **`94.95%` combined**.

**Selected Core Module Coverage (`fe22206`):**
- `src/feedback_engine/evaluation/runner.py`: `96.5%` statements (`139 / 144`), branches `37 / 42`
- `src/feedback_engine/anomaly/baseline.py`: `95.8%` statements (`136 / 142`), branches `35 / 40`
- `src/feedback_engine/anomaly/multiple_testing.py`: `96.7%` statements (`147 / 152`), branches `39 / 44`
- `src/feedback_engine/anomaly/detectors.py`: `96.8%` statements (`61 / 63`), branches `18 / 20`
- `src/feedback_engine/dedup/exact.py`: `99.0%` statements (`101 / 102`), branches `43 / 44`
- `src/feedback_engine/models/classifier.py`: `93.7%` statements (`133 / 142`), branches `25 / 34`
- `src/feedback_engine/policy/guardrail.py`: `96.1%` statements (`98 / 102`), branches `38 / 42`
- `src/feedback_engine/routing/escalation.py`: `96.7%` statements (`88 / 91`), branches `23 / 26`
- `src/feedback_engine/reporting/regional_brief.py`: `97.3%` statements (`108 / 111`), branches `38 / 40`

---

## 8. Final Level 1 Sign-off Statement & Remaining Limitations

- **Freeze Decision:** Level 1 commit `fe22206` is statistically verified on synthetic dev fixtures and Monte Carlo simulations, frozen on `main`, and ready for Level 2 work (`Streamlit operational dashboard` + `MuRIL benchmarking`) on branch `level2/overnight-build`.
- **Remaining Limitations (Pending Round 2 Organiser Data):**
  1. No organiser-labelled Round 2 RT-05 dataset has been released; classifier F1, probability calibration (`Platt` vs gated `Isotonic`), and escalation precision remain unmeasured on real RT-05 text.
  2. Cross-week online FDR control (LORD++ / SAFFRON) and Level 3 semantic incident association (`multilingual-e5-small`) remain out of Level 1 scope.
  3. RNG seed stride (`seed + 100003 + batch_idx * 7919`) assumes `< 7,920` active hypotheses (should be upgraded to `SeedSequence` if store-by-issue families ever reach `>= 7,920`).
