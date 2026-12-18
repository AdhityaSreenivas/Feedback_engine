# Feedback Engine (`RT-05`) — Pre-Round-2 Release Freeze Reference

> **Legacy document (pre-R5).** This describes the Feedback Engine as it was before the RT-05
> organiser data was released: synthetic demonstration data and an older schema. Statements about
> data or labels not yet released, "NOT EVALUATED" results, test counts and branch state are out of
> date. For the RT-05 submission, see the [root README](../../README.md) and the
> [project report](r5/PROJECT_REPORT.md).

> **Post-Freeze Quality Gate & Validation Sprint Update:** Following the `pre-round2-quality` (`9b8b1a3`) release freeze snapshot, Quality Gates `1–3` were merged to `main` (`7ee11c1`) and a Post-Build Validation Sprint was completed cleanly on `validation-sprint-post-build` (`dfb5da2`, `4b56850`, `fac0c63`) — keeping Level 1 statistical thresholds and policy lexicons frozen untouched while raising verified test coverage to **`136 passed`** (`90%` branch coverage; clean PyTorch-free `[dev,dashboard]` install `129 passed, 7 skipped`) and `pip-audit` returning `0` known external dependency vulnerabilities:
> - **Gate 1 ([`POLICY_GUARDRAIL_INDEPENDENT_REVIEW.md`](verification/POLICY_GUARDRAIL_INDEPENDENT_REVIEW.md)):** Anonymized/shuffled two-reviewer 128-case blinded kit ([`qg1_reviewer_packet/`](../data/annotations/qg1_reviewer_packet/)) + CLI (`BLOCKED_PENDING_HUMAN_REVIEW`; `0` human annotations yet; 7 root causes queued unmerged).
> - **Gate 2 ([`STATISTICAL_CALIBRATION_AUDIT.md`](verification/STATISTICAL_CALIBRATION_AUDIT.md)):** **`CONDITIONAL PASS`** across `22.46B` MC draws (`0.0020–0.0190` GP null FWER, `0.0025–0.0203` GP mixed FDR at `q_BY <= 0.05`); explicitly separates `q_BY <= 0.05` (`5%` BY FDR) from `0.05 < q_BY <= 0.15` permissive screening and surfaces runtime `validate_historical_baseline()` overdispersion warnings (`>= 1.25`).
> - **Gate 3 ([`FINAL_40K_PERFORMANCE.md`](verification/FINAL_40K_PERFORMANCE.md)):** **`PASS`** — resolved `5.13x` `tracemalloc` distortion (`223.21s` below was traced); latest uninstrumented `40,000 × 25 × 30` verification on `fac0c63` scored in **`22.4727s` median (`1,779.94 rec/s`, `1,222.59 MiB` RSS)** (historical full-matrix Gate 3 baseline `21.8347s` median). See [`docs/EVALUATION.md`](EVALUATION.md) and [`POST_BUILD_VALIDATION_SPRINT.md`](verification/POST_BUILD_VALIDATION_SPRINT.md).

- **Historical Freeze Snapshot Branch:** `pre-round2-quality` (`main` pre-promotion `21c49c0`; subsequently promoted to `main` `7ee11c1`, with Post-Build Validation Sprint on `validation-sprint-post-build`)
- **Historical Audited Commit Recorded Below:** `9b8b1a3` *(historical freeze benchmark metrics preserved verbatim in Section 5 below for audit traceability; superseded by Gate 3 `21.83s` baseline & sprint re-verification `22.47s` on `fac0c63`)*
- **Release Classification:** **`PASS (Engineering Gates & Mock 28-Class Cutover Rehearsal)` / `CONDITIONAL PASS (Statistical Engine under Conditional-Poisson)` / `BLOCKED_PENDING_HUMAN_REVIEW (Policy Guardrail QG1)` / `NOT EVALUATED — NO VALID RT-05 LABELS`**
- **Freeze Date:** `2026-12-06`

> **Evidence & Provenance Policy:** Every metric below distinguishes between implemented software behavior, deterministic `SYNTHETIC_DEMO_ONLY` / `SYNTHETIC_DEV_ONLY` checks, controlled parametric Gamma–Poisson statistical simulations, and blocked external organiser evaluations. Synthetic benchmarks and challenge suites never establish hidden Round 2 `RT-05` classifier accuracy.

---

## 1. Product Overview

**Feedback Engine** is an end-to-end operational Voice-of-Store platform designed for retail networks receiving noisy, multilingual feedback across four channels (`online_review`, `app_rating`, `staff_whatsapp`, `call_transcript`). Instead of collapsing complaints into sentiment polarity or raw complaint totals, it:

1. Preserves immutable raw text alongside canonicalised text (`NFKC`, WhatsApp shorthand expansion, emoji tokens, bounded typo repair, script hints).
2. Separates confirmed re-ingestions/forwards from verified multi-customer corroboration and unverified anonymous repeat candidates.
3. Evaluates physical safety, allergens, hygiene, and staff misconduct **in parallel at `volume = 1`** with explicit `UNVERIFIED` human-triage gating and configurable policy-domain routing overrides.
4. Scores issue category, severity, and actionability independently using calibrated three-head models (`TF-IDF + LogisticRegression` default baseline; frozen `google/muril-base-cased` strictly opt-in).
5. Monitors the complete pre-defined `store_master × taxonomy` family across a fixed 14-day reporting horizon using exposure-normalized Gamma–Poisson empirical Bayes baselines, rolling Negative Binomial burst detectors, Poisson LLR CUSUM, adaptive Besag–Clifford Monte Carlo calibration, Bonferroni combination, and Benjamini–Yekutieli (BY) FDR control at `q_BY <= 0.05`.
6. Routes prioritized operational work across five functional teams (`Store Ops`, `Supply Chain`, `Merchandising`, `Digital`, `HR`) in a 7-page Streamlit Operations Control Room and 1-page landscape ReportLab regional PDF briefs.

---

## 2. Installation (No PyTorch Required by Default)

```bash
git clone https://github.com/AdhityaSreenivas/Feedback_engine.git
cd Feedback_engine
git checkout pre-round2-quality

# Reproducible isolated .venv with core pipeline, pytest, and Streamlit dashboard (no torch/transformers)
bash scripts/setup_dev.sh --dashboard
# Or via Makefile:
make setup
```

Verified on a fresh Python `3.11.18` virtual environment (`pip install -e ".[dev,dashboard]"`): `pip check` clean, `torch` and `transformers` absent, and `pytest -q` passed **`109 passed, 7 skipped in 60.28s`** (the 7 skipped tests are explicitly guarded optional `[muril]` `'torch'` tests). Optional MuRIL benchmarking (`[muril]`) can be layered later via `bash scripts/setup_dev.sh --dashboard --with-muril`.

---

## 3. Generating the Demo & Launching the Dashboard

```bash
# 1. Generate deterministic 363-record multilingual demo dataset, demo Level 1 bundle, and regional PDFs (~2s)
.venv/bin/python scripts/generate_demo_data.py --output-dir outputs/demo --seed 42 --run-pipeline

# 2. Launch the 7-page Voice-of-Store Operations Control Room
.venv/bin/streamlit run src/feedback_engine/dashboard/app.py --server.headless true --server.address 127.0.0.1 --server.port 8505
```

### Exact Judge Demonstration Load Steps & Sequence (`seed = 42`, `outputs/demo/`)

> **Important Mode & Model Selector Note:** Startup `Demo Mode (SYNTHETIC_DEV_ONLY)` renders a compact `239`-record / `6`-store in-memory fixture so zero-config launches always work. For the full `363`-record / `8`-store judging walkthrough (matching `outputs/demo/` and regional PDFs), switch to **`Uploaded / Local Data Mode`** -> **`Local Filesystem Paths`**:
> 1. Under **`Trusted Level 1 Model (.joblib)`**, **explicitly select `demo_level1_model.joblib`** *(if `data/processed/level1_baseline.joblib` also exists locally, index `0` defaults to `level1_baseline.joblib`, which yields different non-demo counts — e.g., `155` vs `160` total escalations)*.
> 2. Enter **`Feedback File Path`**: `outputs/demo/demo_feedback.parquet`.
> 3. Enter **`Store Master File Path`**: `outputs/demo/demo_store_master.csv`.
> 4. Click **`Process & Load Workspace`**.

Once loaded, all CLI outputs, CSV exports (`152` monitored rows = `108` safety + `2` op escalations + `42` watchlist), all 7 dashboard pages, and both regional PDFs reconcile identically:
- **Regional Overview (`363` records, `8` stores, `80` `S × K` hypotheses):** `108` Policy Reviews (`vol=1`, `UNVERIFIED`), `2` Operational Escalation Groups, `42` Watchlist Groups, `35` Suppressed Records (`8` Suppressed Groups), `2` Duplicates Excluded (`CONFIRMED_DUPLICATE` + `CROSS_CHANNEL_COPY`), `1` Unverified Repeat Candidate (`DUPLICATE_CANDIDATE`), `OOS baseline deviance = 0.4020 (n=320)`.
- **Scene 3 (`Cold_Chain_Failure` sudden multilingual burst):** `DEMO-ST-04` (`450 sq ft`, `w_s = 0.1121`) -> **`Supply Chain`**, `6` horizon reports (`8` total) across English/Hinglish/Tamil/call logs, NegBin `burst_horizon_p = 2.07e-08`, `CUSUM M = 5.95`, `q_BY = 1.64e-05` (`0.00002` in UI).
- **Scene 4 (`Billing_POS_Failure` gradual CUSUM drift):** `DEMO-ST-06` (`3,000 sq ft`, `w_s = 0.7477`) -> **`Digital`**, `CUSUM M = 16.85`, `cusum_p = 3.15e-05` (`0.00003`), `q_BY = 1.79e-04` (`0.00018`).
- **Scene 5 (`vol=1` policy guardrail override):** `DEMO-REC-0352` (exposed wire spark near chiller) preserves `pred_issue = Cold_Chain_Failure` while policy override routes `Physical_Safety_Hazard` -> **`Store Ops`** (`UNVERIFIED`, `"Immediate human safety triage required"`). `DEMO-REC-0353` catches quoted allergen denial -> `Merchandising`; `DEMO-REC-0354` routes misconduct -> `HR`; `DEMO-REC-0355` clean negation stays suppressed.
- **Scene 6 (Duplicate proof separation):** `DEMO-REC-0357/0358/0359` (`CONFIRMED_DUPLICATE` / `CROSS_CHANNEL_COPY`, `volume_eligible = False`), `DEMO-REC-0360/0361` (`INDEPENDENT_IDENTICAL`, `confirmed_independent_corroboration = True`), `DEMO-REC-0362/0363` (`DUPLICATE_CANDIDATE`, `volume_eligible = True`, `confirmed_independent_corroboration = False`).
- **Scene 7 (`Regional PDF Export` & `Store & Issue Trends`):** `West` brief (`4,548 B`: `53` Policy / `1` Op Esc / `20` Watchlist / `4` Suppressed, showing `Physical_Safety_Hazard` as **`NEW_THIS_WEEK`** and `Cold_Chain_Failure` as **`↑ >999%`**); `South` brief (`4,658 B`: `55` Policy / `1` Op Esc / `22` Watchlist / `4` Suppressed).

Full presentation script & judge Q&A: [`docs/DEMO_WALKTHROUGH.md`](DEMO_WALKTHROUGH.md) and [`docs/JUDGE_QA.md`](JUDGE_QA.md).

---

## 4. Core Technical Architecture

| Stage | Module(s) | Key Contract / Behavior |
|---|---|---|
| **1A. Ingestion & Readiness** | [`ingestion/loader.py`](../src/feedback_engine/ingestion/loader.py), [`ingestion/readiness.py`](../src/feedback_engine/ingestion/readiness.py), [`security.py`](../src/feedback_engine/security.py) | `50 MiB` / `100k` row caps, `infer_schema_length=None` CSV typing, mixed TZ -> naive UTC, alias/schema mappings, `UNMAPPED_EXTRA_COLUMNS` warnings, `SYNTHETIC_*` rejection unless explicitly opted in. |
| **1B. Normalisation** | [`normalisation/cleaner.py`](../src/feedback_engine/normalisation/cleaner.py) | Preserves `raw_text` bytes; computes `norm_text` via NFKC, WhatsApp shorthand expansion, emoji tags, bounded RapidFuzz spelling repair, script detection. |
| **1C. Deduplication** | [`dedup/exact.py`](../src/feedback_engine/dedup/exact.py) | 72h identity-aware exact/copy dedup (`UNIQUE`, `CONFIRMED_DUPLICATE`, `CROSS_CHANNEL_COPY`, `INDEPENDENT_IDENTICAL`, `DUPLICATE_CANDIDATE`). |
| **2. Policy Guardrail v2** | [`policy/guardrail.py`](../src/feedback_engine/policy/guardrail.py), [`configs/safety_lexicons.yaml`](../configs/safety_lexicons.yaml) | Independent `vol=1` rules over 4 domains (`physical_safety`, `allergens`, `hygiene`, `staff_misconduct`); Indic matra-safe boundaries, directional pre/post negation, remediation-verb immunity, span-overlap idiom exclusions, quoted denials vs clearances. |
| **3. Classification** | [`models/classifier.py`](../src/feedback_engine/models/classifier.py), [`features/muril_encoder.py`](../src/feedback_engine/features/muril_encoder.py) | Char `3–5` + Word `1–2` TF-IDF + metadata into 3 calibrated heads (`issue_type`, `pred_severity`, `actionable`) via chronological `20%` sigmoid Platt scaling. Frozen `google/muril-base-cased` stays opt-in (`enabled: false`). |
| **4–5. Statistical Surveillance** | [`anomaly/`](../src/feedback_engine/anomaly/), [`configs/stats.yaml`](../configs/stats.yaml), [`configs/exposure.yaml`](../configs/exposure.yaml) | Complete a priori `S × K` grid; Poisson-adjusted hierarchical EB priors (`region_format -> store_format -> global`, `min_stratum_stores=5`, mean-preserving precision cap); 3-day guard band; NegBin rolling bursts (`[2, 3]`d) + Poisson LR-CUSUM ($\kappa=3.5$, `min_mu0=0.005`); adaptive Besag–Clifford MC (`h=25`, `400` sims base); Bonferroni min-2 + BY FDR (`fdr_alpha=0.05`). |
| **6–7. Routing, UI & PDF** | [`routing/`](../src/feedback_engine/routing/), [`dashboard/`](../src/feedback_engine/dashboard/), [`reporting/regional_brief.py`](../src/feedback_engine/reporting/regional_brief.py) | `policy_domain_routing` overrides + `issue_to_owner` 5-team mapping; 7-page Streamlit workspace + shared `build_regional_summary` / `classify_wow_trend` ReportLab PDF export. |

---

## 5. Verified Regression, Policy, Statistical & Scale Results

All metrics below were re-executed and verified on branch `pre-round2-quality` at audited commit `9b8b1a3` (with the `11,760`-dataset Validation v2 campaign and MuRIL hardware benchmark transparently linked to their underlying source commits where unchanged):

### A. Automated Suite, Coverage & Clean Install
- **Full Pytest + Branch Coverage (`9b8b1a3`):** **`116 passed in 43.03s`** (`0` failed, `0` skipped), **`90%`** combined statement+branch coverage across **`4,676` statements** (`316` missed) and **`1,500` branches** (`238` missed).
- **Clean Venv Without `[muril]` (`9b8b1a3`):** **`109 passed, 7 skipped in 60.28s`** (`0` failed; `pip check` clean; `torch` and `transformers` absent).
- **Data Readiness & Cutover Rehearsal:** `25 passed in 7.20s` (`17` integration rehearsal + `8` Round 2 readiness); `scripts/round2_preflight.py` cleanly returns exit code `2` with `INCOMPLETE_AWAITING_ORGANISER_ARTIFACTS` when organiser files are absent.

### B. Policy Guardrail v2 (`scripts/run_policy_challenge.py --all-suites`)
| Suite (`SYNTHETIC`) | `TP / FP / FN / TN` | Precision `[95% Wilson CI]` | Recall `[95% Wilson CI]` | `F1` | Accuracy | Routing Errors |
|---|---:|---:|---:|---:|---:|---:|
| **Frozen 56-Case Regression (`SYNTHETIC_DEV_ONLY`, v1 baseline was `F1 = 0.6897`)** | `32 / 0 / 0 / 24` | `1.0000` `[0.8928, 1.0000]` | `1.0000` `[0.8928, 1.0000]` | `1.0000` | `1.0000` | `0` |
| **v2 Context & Ambiguity Dev (`N = 22`, `SYNTHETIC_DEV_ONLY`)** | `10 / 0 / 0 / 12` | `1.0000` `[0.7225, 1.0000]` | `1.0000` `[0.7225, 1.0000]` | `1.0000` | `1.0000` | `0` |
| **Unseen Candidate Eval (`N = 48`, `SYNTHETIC_CANDIDATE_UNREVIEWED_NO_HUMAN_GROUND_TRUTH`, untuned)** | `28 / 4 / 0 / 16` | `0.8750` `[0.7193, 0.9503]` | `1.0000` `[0.8794, 1.0000]` | `0.9333` | `0.9167` | `0` |

Retained unseen Set 3 false positives (`allergens P = 0.70`, `hygiene P = 0.875`): `"clean allergen chart clearly; no peanut contamination"` (`allergen`), `"sesame oil bottle"`, `"Moongphali namkeen"`, and `"membership card expired ho gaya"` (Hinglish SOV word order).

### C. Statistical Validation (`q_BY <= 0.05` & Incident Challenge `8/8`)
- **Incident Challenge Re-Run (`scripts/run_incident_challenge.py` on `9b8b1a3`):** Scenarios **A–H `8/8` passed** (`A_sudden q_BY=4.88e-4`, `B_gradual CUSUM=11.88, q_BY=9.63e-7`, `E_safety_vol1 UNVERIFIED -> Store Ops`, `F_store_size WATCHLIST`, `G_duplicates` semantics intact); 20-seed stochastic suite (`40` hypotheses, `q_BY <= 0.15`): `detection_rate = 1.0000`, `precision = 0.9091`, `PH_FAR = 0.00526`, `FWER = 0.1500`, `FDR = 0.0583`, mean/median delay `4.0d`.
- **Statistical Validation v2 Quick Verification at Production `q_BY <= 0.05` (`run_statistical_validation_v2.py --quick` on `9b8b1a3`):**
  - `GN-M300-MOD` (`M=300, B=120`, `22.33M` sims): **`FDR = FWER = 0.0167`**, `PH_FAR = 0.000056`
  - `GN-M300-COLDSTART` (`M=300, B=80`, `15.92M` sims): **`FDR = FWER = 0.0000`**, `PH_FAR = 0.000000`
  - `MX-M300-MOD` (`M=300, B=40`, `150.54M` sims): **`FDR = 0.0079`**, `FWER = 0.2000`, `PH_FAR = 0.000741`, `Recall = 0.8225`, `Delay = 2.89d`
  - `MX-M300-STRATIFIED` (`M=300, B=40`, `52.36M` sims): **`FDR = 0.0025`**, `FWER = 0.0250`, `PH_FAR = 0.000087`, `Recall = 0.6000`, `Delay = 3.19d`
- **Full Validation v2 Archive ([`STATISTICAL_VALIDATION_V2.md`](verification/STATISTICAL_VALIDATION_V2.md), identical core detector/EB code `ad6fa26..9b8b1a3`):** Across `11,760` datasets (`~30.00B` MC draws), all `9` well-specified GP global-null regimes satisfied **`FDR = FWER = 0.0020–0.0260 <= 0.05`** (`PH_FAR <= 0.000100`); across all `22` GP mixed-alternative regimes up to `M = 1,200`, **`FDR` stayed `0.0035–0.0092`** even where **`FWER` (`P(V >= 1)`) reached `0.2200–0.4800`** on dense alternatives, demonstrating clean separation of FDR vs FWER vs PH-FAR. Under intentional out-of-model daily NegBin overdispersion ($\phi = 2.0$), global-null `FWER` rose to `0.0560` and mixed `FWER` to `0.2150` (`FDR = 0.0314 @ 0.05`).

### D. Re-Executed 40,000-Record Capacity Benchmark (`SYNTHETIC_DEV_ONLY`, `9b8b1a3`)
Measured uncontended on **Apple M4** (`10` cores, `16.0 GiB` RAM, macOS `26.5.2` arm64, Python `3.11.18`) via `scripts/benchmark_scale.py --matrix 40000x25x30 --repeats 1 --seed 42` with unreduced **`monte_carlo_null_simulations = 400`** (`750` store × placeholder-category hypotheses):
- **End-to-End Scoring Wall Time:** **`223.2057s`** (`179.2 rec/s`; **`239.7333s`** including `classification_train`)
- **Peak Memory:** **`1,285.05 MiB` RSS** (`957.13 MiB` Python `tracemalloc` peak)
- **Stage Breakdown:** `policy_checks` **`158.7369s`** (`71.1%` bottleneck — multi-script Guardrail v2 clause/regex/fuzzy scans amplified under `tracemalloc`), `classification` **`33.9004s`** (`classification_train` `16.5276s`), `statistical_detection` **`11.4410s`** (`15,314,851` MC draws), `schema_validation` `8.6801s`, `normalisation` `4.3761s`, `dashboard_preparation` `3.6895s`, `deduplication` `1.5969s`, `pdf_generation` `0.3988s`, `routing` `0.2107s`, `ingestion` `0.1753s` (`40,000/40,000` accepted). *(By comparison, pre-v2 `benchmark_scale.py` ran `policy_checks` in `54.16s` -> `122.63s` total scoring; standalone un-traced Guardrail v2 profiled `~0.90s / 1,000` scale records = ~`36s` @ 40k without `tracemalloc` overhead.)*

### E. Security & Repository Hygiene
- `137` tracked files (`0` files `> 1 MiB`), `0` committed raw datasets/model weights/caches/secrets, `25` Markdown files checked (`0` broken relative links), `pip check` clean, `.github/workflows/ci.yml` valid YAML, `git diff --check` clean.
- **Dependency vulnerability check:** Online CVE lookup (`pip-audit`) was **not executed** because `pip-audit` is not installed in the local `.venv`.

---

## 6. Current Limitations & Organiser Dependencies

1. **Blocked Pending Round 2 Release (`NOT EVALUATED — NO VALID RT-05 LABELS`):** Real 40k RT-05 feedback, authoritative store master/exposure columns, ~30-class taxonomy, human-adjudicated labels (`0` real labels in repo), and `evaluate.py` are not yet released; ML accuracy and TF-IDF vs MuRIL model choice stay undecided until real labels arrive.
2. **Policy Lexicon SME Review & Allergen/SOV Polysemy:** Guardrail v2 Devanagari/Tamil additions (`[PROPOSED_MULTILINGUAL_NEEDS_NATIVE_REVIEW]`) require native-speaker/food-safety audit, and standalone allergen food nouns (`sesame`, `moongphali`) plus Hinglish SOV promo expiry phrases cause remaining false positives.
3. **Historical vs. Resolved Gate 3 Batch Latency:** The `158.74s` / `223.21s` latency recorded at freeze `9b8b1a3` reflected `tracemalloc` allocation tracing distortion; **Quality Gate 3** ([`FINAL_40K_PERFORMANCE.md`](verification/FINAL_40K_PERFORMANCE.md)) resolved this cleanly (`21.8347s` uninstrumented `40k × 25 × 30` scoring / `1,831.95 rec/s` on M4 CPU).
4. **Statistical Operating Boundaries:** Gamma–Poisson surveillance assumes conditionally Poisson daily counts (strong intra-day overdispersion inflates FWER), `store_size` remains a size proxy until real traffic/transaction counts replace it, and BY FDR controls false discovery per fixed 14-day horizon rather than continuously across weeks.
5. **Local Demo Model Dropdown Selection:** When `data/processed/level1_baseline.joblib` also exists locally, Streamlit defaults to it in `Uploaded / Local Data Mode`; presenters must explicitly choose `demo_level1_model.joblib`.

---

## 7. Day-1 Round 2 Organiser Integration Summary

Follow [`docs/ROUND2_DAY_ONE_RUNBOOK.md`](ROUND2_DAY_ONE_RUNBOOK.md) step-by-step on release day:
1. Quarantine raw files read-only; copy [`data/round2/ROUND2_INTAKE_TEMPLATE.yaml`](../data/round2/ROUND2_INTAKE_TEMPLATE.yaml) to ignored `data/round2/intake_manifest.yaml` and populate `release_metadata`.
2. Update `configs/eval.yaml` (`schema_mapping`, `channel_aliases`), `configs/taxonomy.yaml`, `configs/department_routing.yaml` (100% owner mapping coverage), and `configs/exposure.yaml` (single non-mixed exposure measure).
3. Run `.venv/bin/python scripts/round2_preflight.py --manifest data/round2/intake_manifest.yaml --config-dir configs --feedback-file <FB> --store-master <STORES>` (`exit 0` confirms schema, routing, exposure, zero leakage, and unchanged SHA-256 checksums).
4. Execute dual annotation + adjudication (`scripts/validate_round2_data.py`), retrain & compare Level 1 vs MuRIL (`scripts/evaluate_model_candidates.py --mode evaluate`), run scoring (`scripts/run_level1.py --mode dataset`), and run unmodified `evaluate.py` via `official_harness.py`.
