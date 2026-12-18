# Feedback Engine (`RT-05`) — Pre-Round-2 Readiness Report

> **Legacy document (pre-R5).** This describes the Feedback Engine as it was before the RT-05
> organiser data was released: synthetic demonstration data and an older schema. Statements about
> data or labels not yet released, "NOT EVALUATED" results, test counts and branch state are out of
> date. For the RT-05 submission, see the [root README](../../README.md) and the
> [project report](r5/PROJECT_REPORT.md).

> **Provenance & Evidence Discipline:** Every finding in this readiness report is explicitly categorized by evidence source:
> - **[IMPLEMENTED]** Actual verified code/UI/configuration behavior
> - **[SYNTHETIC_FUNCTIONAL]** Deterministic `SYNTHETIC_DEV_ONLY` / `SYNTHETIC_DEMO_ONLY` integration & workflow validation
> - **[SYNTHETIC_STATISTICAL]** Controlled Gamma–Poisson Monte Carlo statistical detector validation (independent of ML text classification accuracy)
> - **[BENCHMARK]** Empirical Apple M4 runtime, throughput, and RSS measurements on deterministic `40,000`-record scale workloads
> - **[BLOCKED_PENDING_ROUND2]** Capabilities blocked on unreleased organiser dataset, store master, taxonomy, human labels, and official `evaluate.py`
>
> **Important:** Synthetic datasets and scale benchmarks **must never** be presented as unseen Round 2 organiser model accuracy (`NOT EVALUATED — NO VALID RT-05 LABELS`).

---

## 1. Executive Summary

The **Feedback Engine** codebase is engineered, stress-tested at `40,000` records and `1,200` store–issue hypotheses, verified across all seven Streamlit operational views and ReportLab PDF exports, hardened for schema/channel/timestamp variations, and ready for low-friction cutover when the official `RT-05` Round 2 pack opens.

- **Overall Engineering Readiness:** **READY FOR ROUND 2 DATA CUTOVER & LIVE DEMONSTRATION** (`[IMPLEMENTED]`, `[BENCHMARK]`).
- **Statistical Surveillance Readiness:** Frozen Level 1 Gamma–Poisson / Negative Binomial / CUSUM / Besag–Clifford + BY FDR architecture left untouched and validated up to `40,000` records and `1,200` hypotheses without OOM or silent MC budget cuts (`[SYNTHETIC_STATISTICAL]`).
- **Official ML Model Accuracy Status:** **`NOT EVALUATED — NO VALID RT-05 LABELS`** (`[BLOCKED_PENDING_ROUND2]`).

---

## 2. Repository Test Suite & Verification Status

*(Measured on branch `pre-round2-readiness` after all readiness edits via `.venv/bin/pytest --cov=feedback_engine --cov-branch`):*

- **Full Test Suite:** **`93 / 93` tests passed in `34.81s` (`90%` combined statement+branch coverage across `4,372` statements and `1,358` branches)** (`[IMPLEMENTED]` + `[SYNTHETIC_FUNCTIONAL]` + `[SYNTHETIC_STATISTICAL]`). Notable core module coverage: `escalation.py` `100%`, `schemas.py`/`exact.py`/`cleaner.py`/`regional_brief.py` `99%`, `detectors.py` `98%`, `guardrail.py`/`data_loader.py` `97%`, `multiple_testing.py` `96%`, `baseline.py`/`runner.py`/`loader.py` `95%`.
- **Packaging, CI & Path Hygiene (`test_setup_ci_and_packaging_hygiene`):** Passed — zero `torch`/`transformers` inside core/dashboard/dev dependencies, zero hardcoded developer filesystem paths (`[IMPLEMENTED]`).

---

## 3. 40,000-Record Capacity & Scaling Benchmark (`[BENCHMARK]`)

Measured uncontended on **Apple M4** (`10` physical / `10` logical cores, `16.0 GiB` RAM, macOS `26.5.2` arm64, Python `3.11.18`, `numpy 2.4.6`, `scipy 1.17.1`, `polars 2.2.0`, `scikit-learn 1.9.1`, `lightgbm 4.7.0`, `rapidfuzz 3.14.7`) via [`scripts/generate_scale_test_data.py`](../scripts/generate_scale_test_data.py) and [`scripts/benchmark_scale.py`](../scripts/benchmark_scale.py) with **`monte_carlo_null_simulations = 400` unreduced**. The `30`-category matrices use `Scale_Placeholder_Cat_01..30` explicitly marked `SYNTHETIC_SCALE_PLACEHOLDER_TAXONOMY`.

| Matrix (`Records × Stores × Cats`) | Repeats | Hypotheses (`S×K`) | Total MC Sims | Scoring Wall Time (Median `[Min, Max]`) | Total w/ Train (Median) | Throughput (rec/s) | Peak RSS (MiB) | Python Traced Peak (MiB) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `1,000 × 10 × 10` | 3 | `100` | `150,855` | `3.34s` `[3.26s, 3.62s]` | `3.73s` | `299.1` | `336.3` | `29.5` |
| `10,000 × 10 × 10` | 3 | `100` | `2,232,058` | `28.44s` `[28.22s, 28.88s]` | `30.80s` | `351.6` | `656.5` | `217.5` |
| `40,000 × 10 × 10` | 3 | `100` | `2,264,418` | `113.01s` `[109.36s, 114.01s]` | `122.51s` | `353.9` | `1,219.0` | `871.8` |
| `40,000 × 25 × 30` | 3 | `750` | `30,434,960` | **`122.63s`** `[120.87s, 123.64s]` | `139.85s` | **`326.2`** | **`1,501.4`** | `956.8` |
| `40,000 × 40 × 30` (stress) | 1 | `1,200` | `47,343,334` | `129.52s` | `145.43s` | `308.8` | `1,561.5` | `935.5` |

### `40,000 × 25 × 30` Stage Breakdown (Median Over 3 Repeats)
`policy_checks` `54.16s` (`44.2%` — per-clause regex evaluation bottleneck) -> `classification` `34.01s` (`27.7%`) -> `statistical_detection` `15.86s` (`12.9%` for 30.4M MC sims via vectorized NumPy + Besag–Clifford stopping) -> `schema_validation` `7.89s` -> `normalisation` `4.49s` -> `dashboard_preparation` `3.72s` -> `deduplication` `1.56s` -> `pdf_generation` `0.40s` -> `routing` `0.21s` -> `ingestion` `0.17s` (plus separate `classification_train` `17.23s`).

---

## 4. Incident Challenge Suite Validation (`[SYNTHETIC_FUNCTIONAL]`, `[SYNTHETIC_STATISTICAL]`)

Executed via `tests/scenarios/challenge_suite.py` and `scripts/run_incident_challenge.py`:

- **Deterministic Scenarios A–H (`8 / 8` Passed):**
  - **Scenario A (Sudden Burst):** `CH-STD2 × Cold_Chain_Failure` (6 reports / 36h) -> `OPERATIONAL_ESCALATION -> Supply Chain` (`q_BY = 0.00049`, `CUSUM M = 5.90`).
  - **Scenario B (Gradual Drift):** `CH-EXP1 × Stock_Availability_Mismatch` (`[1,1,1,2,2,2,3]` ramp) -> `OPERATIONAL_ESCALATION -> Supply Chain` (`CUSUM M = 11.88`, `q_BY = 9.63e-07`).
  - **Scenario C (Cross-Channel + Copy Exclusion):** 4-channel `App_Digital_Ordering` escalation retains `4` unique IDs while excluding `SCENC-COPY` (`CROSS_CHANNEL_COPY`, `canonical_record_id = SCENC-0`).
  - **Scenario D (Isolated Single Review):** Stays at `WATCHLIST` (no store-wide false escalation).
  - **Scenario E (`vol=1` Policy Override Preserving ML Pred):** Exposed wire report mispredicted as `Stock_Availability_Mismatch` still escalates as `HIGH_SAFETY_REVIEW` (`UNVERIFIED`, `Store Ops`) while preserving `pred_issue = Stock_Availability_Mismatch`.
  - **Scenario F (Exposure-Normalized Flagship Control):** Large `12,000 sq ft` store with steady proportional background remains at `WATCHLIST` (zero false alarm).
  - **Scenario G (Duplicate Inflation Separation):** `SCENG-CAND-1` (`DUPLICATE_CANDIDATE`, missing sender/message IDs) has `volume_eligible = True` and `confirmed_independent_corroboration = False`; `SCENG-SAME-1` (`CONFIRMED_DUPLICATE`) has `volume_eligible = False`.
  - **Scenario H (Policy Context):** Clean negation (`negation_suppressed = True`) and benign `"wire transfer"` stay unflagged; `"Shop claimed no allergen risk, but biscuit pack had peanuts"` triggers (`is_quoted_or_denial = True`).
- **Multi-Seed Stochastic Gamma–Poisson Benchmark (`20 seeds × 40 hypotheses = 800`, `40` injected burst + CUSUM incidents):**
  - `detection_rate = 1.0` (`40/40`, `0` missed), `precision = 0.8889`, `null_false_positives = 5 / 760` (`per_hypothesis_false_alert_rate = 0.00658`), `empirical_fwer = 0.20`, `empirical_fdr = 0.075` (at `q_BY <= 0.15`), `mean/median detection_delay = 4.0 days`.

---

## 5. Policy Guardrail Challenge Pack (`[SYNTHETIC_FUNCTIONAL]`)

From [`docs/verification/POLICY_CHALLENGE_RESULTS.md`](verification/POLICY_CHALLENGE_RESULTS.md) (`56` manually authored cases, zero threshold gaming):

- **Aggregate (`N = 56`):** `TP = 20`, `FP = 6`, `FN = 12`, `TN = 18` -> `Precision = 0.7692`, `Recall = 0.6250`, `F1 = 0.6897`, `Accuracy = 0.6786`.
- **Per-Domain Routing Integrity:** `0` routing errors; `20 / 20` (`100%`) true positives routed strictly to their configured `policy_domain_routing` owner as `VerificationStatus.UNVERIFIED`.
- **Documented Failure Modes:** Clause-wide `"no"`/`"is not"`/`"illa"` over-suppression inside unpunctuated conjunctions (`POL-POS-EN-02`, `POL-HYPR-01`, `POL-MIX-TAEN-11`), paraphrased denials (`"claimed there was no"`), absence of native Devanagari/Tamil script lexicon entries (`POL-MIX-HI-*`, `POL-MIX-TA-*`, `POL-MIX-MR-09`), and benign unigram/idiom false positives (`"sticker shock"`, `"rodent trap"`, `"expired coupon"`, `"sparklers"`).

---

## 6. Model & Annotation Pipeline Readiness (`[BLOCKED_PENDING_ROUND2]`, `[SYNTHETIC_FUNCTIONAL]`, `[BENCHMARK]`)

Detailed in [`docs/verification/MODEL_READINESS.md`](verification/MODEL_READINESS.md):

- **Repo Ground Truth:** `inspect_annotation_readiness()` confirms `0` valid `RT-05` rows (`NOT EVALUATED — NO VALID RT-05 LABELS`).
- **Active Default:** `Level 1 TF-IDF + Calibrated LogisticRegression`; `torch`/`transformers` isolated outside core/dashboard/dev dependencies; `level2_muril.enabled = false`.
- **Pilot Annotation Workflow Test (`tests/test_annotation_and_model_readiness.py`):** Verified PII stripping, rejection of sentiment/invalid/duplicate labels, disagreement preservation & kappa computation, adjudication gating, `SYNTHETIC_DEV_ONLY` rejection by `--mode evaluate`, and `zero_group_leakage = true` / `zero_store_leakage = true` across chronological + leave-store-out splits.
- **Offline Frozen MuRIL CPU Benchmark (`--local-files-only`, `128` records, Apple M4 CPU):** Best CPU throughput at `batch_size=8` = `70.27 rec/s` (~`9.5 min` projected for `40k` records CPU-only before downstream heads; peak RSS `1,167.27 MiB` vs `326.2 rec/s` end-to-end for Level 1). Remains opt-in until genuine Round 2 labels justify neural latency.

---

## 7. Organiser Round 2 Data Compatibility Audit (`[IMPLEMENTED]`)

Hardened [`src/feedback_engine/ingestion/readiness.py`](../src/feedback_engine/ingestion/readiness.py), [`loader.py`](../src/feedback_engine/ingestion/loader.py), and [`schemas.py`](../src/feedback_engine/contracts/schemas.py) without touching frozen statistics:

- Fixed Polars CSV `infer_schema_length=None` so sparse optional columns past row 1,000 do not fail CSV ingestion.
- Coalesced null/blank `store_format` / `city_tier` on `StoreMasterRecord` and blank `rating` / `exposure_weight` strings safely.
- Expanded `CHANNEL_ALIASES` (`mobile_app`, `phone_transcript`, `voice_transcript`, `web_review`, etc.) and added configurable `eval.yaml: schema_mapping` & `channel_aliases` hooks plus explicit unmapped extra column reporting.
- Expanded strict timestamp normalization to handle naive/space ISO, `Z`, `+`/`-` UTC offsets, and unambiguous `YYYY/MM/DD[ HH:MM[:SS]]`.
- Verified end-to-end compatibility across custom `32`-category taxonomies, arbitrary store counts, explicit `exposure_weight` inputs, and external column aliases ([`docs/ROUND2_INTEGRATION_CHECKLIST.md`](ROUND2_INTEGRATION_CHECKLIST.md)).

---

## 8. Statistical Design Integrity (`[IMPLEMENTED]`)

No statistical algorithm changes were required or applied: fixed closed `S × K` hypothesis family, hierarchical empirical Bayes Gamma–Poisson priors, 3-day pre-horizon guard band, weekday normalization, exact Negative Binomial rolling bursts, Poisson LR-CUSUM, unreduced MC calibration (`400` sims) with Besag–Clifford stopping, `bonferroni_min_2`, and Benjamini–Yekutieli FDR remain intact as frozen.

---

## 9. Dashboard Operational Fidelity (`[IMPLEMENTED]`)

Verified across all 7 Streamlit views (`Regional Overview`, `Weekly Action Brief`, `Team Work Queues`, `Safety & Policy Review Centre`, `Issue Investigation & Evidence Drill-Down`, `Store & Issue Trends`, `Regional PDF Export`): prominent synthetic & unverified safety notices, configurable non-invented SLA strings, policy-domain routing overrides preserving `pred_issue`, explicit unverified duplicate-candidate separation (`Confirmed Indep.` vs `Volume Eligible`), and canonical `NEW_THIS_WEEK` trend classification shared with ReportLab PDFs.

---

## 10. End-to-End KPI & Unit Reconciliation (`[SYNTHETIC_FUNCTIONAL]`)

Verified programmatically in [`tests/test_kpi_reconciliation.py`](../tests/test_kpi_reconciliation.py) across CLI demo artifacts (`outputs/demo/`), all UI view builders, and Regional PDF summaries:
- `363` records = `359 UNIQUE + 1 INDEPENDENT_IDENTICAL + 1 DUPLICATE_CANDIDATE + 1 CONFIRMED_DUPLICATE + 1 CROSS_CHANNEL_COPY` (`361` volume-eligible, `2` excluded).
- `172` raw safety lexicon span hits -> `108` safety-flagged records (`55 South + 53 West` = `108`), cleanly distinct from confirmed incidents (`UNVERIFIED`).
- `80` statistical `(store × issue)` hypotheses (`8 × 10 = 40 South + 40 West`) independent of current-horizon counts.
- `160` escalation entries = `108 HIGH_SAFETY_REVIEW + 2 OPERATIONAL_ESCALATION + 42 WATCHLIST + 8 SUPPRESSED` = `152` Brief items + `8` suppressed groups = `82 South + 78 West`.
- `8` `SUPPRESSED` groups (non-actionable praise groups) cleanly distinguished from `35` individual suppressed records (`SUPPRESSED` record disposition).

---

## 11. Demo & Presentation Readiness (`[SYNTHETIC_DEMO_ONLY]`)

- Deterministic 5–7 minute walkthrough script: [`docs/DEMO_WALKTHROUGH.md`](DEMO_WALKTHROUGH.md) (uses `outputs/demo/` via Uploaded/Local Mode so judges see both `DEMO-ST-04` burst & `DEMO-ST-06` gradual CUSUM escalations alongside `vol=1` policy override, dedup provenance, and regional PDFs; documents fallback assets explicitly).
- 16-question technical defense reference: [`docs/JUDGE_QA.md`](JUDGE_QA.md).

---

## 12. Known Weaknesses & Honest Limitations

1. **No Measured Organiser RT-05 Classifier Accuracy (`0` official labels):** Classifier F1/ECE on unseen competition taxonomy remains unmeasured until Round 2 release.
2. **Safety Policy Lexical/Clause Gaps (`F1 = 0.6897` on Challenge Pack):** Clause-wide negation over-suppression in unpunctuated conjunctions, missing native Devanagari/Tamil script terms, and idiomatic unigram false positives (`"shock"`, `"expired"`, `"rodent"`).
3. **`store_size` Proxy Until Real Traffic Arrives:** Square footage approximates exposure; replace via `exposure_weight` or `schema_mapping` when footfall/order counts become available.
4. **CPU Bottleneck in `policy_checks` (`54.2s` at 40k):** Driven by repeated regex matching per clause; comfortably fast for batch 40k (`122.6s` total scoring), though straightforward regex pre-compilation could accelerate future versions.
5. **Startup `Demo Mode` vs `make demo` Scope Difference:** Streamlit's zero-file startup Demo Mode uses a compact 239-record/6-store in-memory fixture (`0` op_escalations), whereas `make demo` (`outputs/demo/`, `363` records/`8` stores) exercises both planted statistical escalations (`DEMO-ST-04`, `DEMO-ST-06`); documented clearly in [`docs/DEMO_WALKTHROUGH.md`](DEMO_WALKTHROUGH.md).

---

## 13. Go / No-Go Checklist for Day 1 of Round 2

- [x] `40,000 × 25 × 30` and `40,000 × 40 × 30` capacity verified (`< 130s`, `~1.5 GiB` RSS, zero OOM, `S × K` closed family intact).
- [x] Full automated pytest suite + branch coverage green on `pre-round2-readiness`.
- [x] Schema/channel/timestamp/alias flexibility & sparse CSV handling hardened (`readiness.py`, `schemas.py`, `loader.py`).
- [ ] Replace `configs/taxonomy.yaml` & `configs/department_routing.yaml` with official Round 2 taxonomy + owner mappings.
- [ ] Add `schema_mapping:` / `channel_aliases:` in `configs/eval.yaml` if organiser CSV/Parquet headers differ, and provide real `exposure_weight` if footfall data is released.
- [ ] Run `scripts/validate_round2_data.py --audit-splits` on official files, collect human-adjudicated RT-05 annotations, and run `scripts/evaluate_model_candidates.py --mode evaluate` + official `evaluate.py`.
