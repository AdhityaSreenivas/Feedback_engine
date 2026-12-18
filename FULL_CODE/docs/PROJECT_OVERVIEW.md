# Project Overview — Feedback Engine

> **Legacy document (pre-R5).** This describes the Feedback Engine as it was before the RT-05
> organiser data was released: synthetic demonstration data and an older schema. Statements about
> data or labels not yet released, "NOT EVALUATED" results, test counts and branch state are out of
> date. For the RT-05 submission, see the [root README](../../README.md) and the
> [project report](r5/PROJECT_REPORT.md).

**Feedback Engine — Voice-of-Store Intelligence Platform** transforms noisy, multilingual retail customer and staff feedback into evidence-backed operational priorities, emerging-incident alerts, and weekly regional action briefs.

---

## Executive Summary & Project Description

Retail operations teams receive thousands of comments each week across disconnected systems: public online reviews, mobile app ratings, internal store-staff chat messages, and call-centre transcripts mixed across **English, Hinglish, Hindi, Marathi, and Tamil**, complete with typos, emojis, WhatsApp shorthand, and truncated snippets. Manually triaging ~40,000 noisy messages per reporting cycle is slow and brittle. Worse, naive approaches—such as counting raw complaints or sorting stores by negative sentiment—fail operationally: high-traffic flagship stores look perpetually noisy while emerging failures at small express stores hide in low counts, and acute single-incident safety hazards risk being drowned out.

**Feedback Engine** is a PyTorch-free-core, deterministic, and statistically calibrated Voice-of-Store intelligence platform (`ZENITH'26 RT-05`) engineered specifically to solve this operational blind spot end-to-end. It decouples **what happened** (three-head `issue_type`, `pred_severity`, and `P(actionable)` prediction trained with strict chronological calibration), **urgent risk triage** (an independent `volume = 1` clause-aware policy guardrail across physical safety, allergens, hygiene, and staff misconduct marked `UNVERIFIED` pending human review), **whether an operational shift is statistically abnormal** (complete `store × category` exposure-normalised Gamma–Poisson Empirical Bayes, Negative Binomial burst, Poisson LLR-CUSUM, Besag–Clifford Monte Carlo, and Benjamini–Yekutieli FDR control at `q_BY <= 0.05`), and **who owns remediation** (deterministic five-team routing across a 7-page Streamlit Control Room and 1:1 reconciled ReportLab regional PDF briefs).

Across repository quality gates and the post-build validation sprint, all `136` automated tests (`90%` combined statement+branch coverage; clean PyTorch-free `[dev,dashboard]` install `129 passed, 7 skipped`) pass on CPU, uninstrumented `40,000 × 25 × 30` synthetic scoring completes in **`22.47s` median (`1,779.94 rec/s`)** at `fac0c63`, `pip-audit` reports zero known external dependency vulnerabilities, and `22.46B` Monte Carlo simulations establish a `CONDITIONAL PASS` Gamma–Poisson envelope (`STATISTICAL_CALIBRATION_AUDIT.md`) with explicit `q_BY <= 0.05` vs `0.05 < q_BY <= 0.15` tier separation and runtime overdispersion warnings (`POST_BUILD_VALIDATION_SPRINT.md`)—while independent human safety review stays `BLOCKED_PENDING_HUMAN_REVIEW` and genuine Round 2 classification remains `NOT EVALUATED — NO VALID RT-05 LABELS`.

---

## Why This Problem Matters

1. **Disjointed Channels Hide Corroboration:** A warm freezer reported by one customer in a Tamil app review, one shopper on an English web review, and one employee on Hinglish WhatsApp may look like three minor isolated entries in separate spreadsheets—yet together they signal an acute cold-chain outage.
2. **Unequal Store Exposure Distorts Raw Counts:** A `10,000 sq ft` flagship store naturally generates far more daily feedback than a `450 sq ft` express store. Judging risk purely on raw count misses sudden failures in smaller outlets and floods flagship managers with routine background noise.
3. **Sentiment Is Not Operational Actionability:** *"Worst store ever!!"* is strongly negative sentiment (`LOW` actionability if no fault is specified), whereas *"pos machine hang hotoy card swipe fail zhala counter 1 var"* identifies an actionable `Billing_POS_Failure` for `Digital` ops.
4. **High-Severity Risks Cannot Wait for Statistical Volume:** Exposed electrical wiring, allergen contamination claims, foul hygiene odors, or staff misconduct must surface immediately at `volume = 1`, marked explicitly as `UNVERIFIED` pending human triage rather than auto-confirmed.

---

## How the Solution Works (User Journey)

1. **Regional & Store Operators (`Streamlit` Control Room):**
   - Launch the Voice-of-Store Operations Control Room in **Demo Mode (`SYNTHETIC_DEV_ONLY`)** to explore realistic scenarios immediately, or switch to **Uploaded / Local Data Mode** (`CSV`, `Parquet`, `NDJSON`) for local validation.
   - Review the **Safety & Policy Review Centre** first for mandatory `volume = 1` human triage items (`HIGH_SAFETY_REVIEW`).
   - Work through **Regional Overview**, **Weekly Action Brief**, and **Team Work Queues** (`Store Ops`, `Supply Chain`, `Merchandising`, `Digital`, `HR`).
   - Drill down in **Issue Investigation & Evidence Drill-Down** to inspect verbatim `raw_text`, `norm_text`, classifier probabilities, deduplication provenance (`CONFIRMED_DUPLICATE`, `CROSS_CHANNEL_COPY`, `INDEPENDENT_IDENTICAL`, `DUPLICATE_CANDIDATE`), and statistical test statistics (`q_BY`, `CUSUM M`, Negative Binomial burst p-value).
   - Export filtered work queues to sanitized CSVs and download 1-page landscape regional PDF intelligence briefs via **Regional PDF Export**.
2. **ML & Data Engineering Teams (`scripts/` & `configs/`):**
   - Audit incoming datasets non-destructively via [scripts/validate_round2_data.py](../scripts/validate_round2_data.py) and run leakage-free model comparisons once human-adjudicated RT-05 annotations arrive via [scripts/evaluate_model_candidates.py](../scripts/evaluate_model_candidates.py).

---

## Core Capabilities & Implementation Status

| Capability | Status | Scope & Notes |
|---|---|---|
| 4-channel ingestion & immutable `raw_text` storage | Implemented | Supports `CSV`, `Parquet`, `NDJSON` via Polars + DuckDB ([loader.py](../src/feedback_engine/ingestion/loader.py)). |
| Multilingual normalisation (`EN`, `Hinglish`, `HI`, `MR`, `TA`) | Implemented | Expands shorthand, maps emojis, repairs noisy terms, strips call boilerplate while keeping `raw_text` byte-exact ([cleaner.py](../src/feedback_engine/normalisation/cleaner.py)). |
| Identity-aware exact deduplication | Implemented | Collapses confirmed re-ingestions/copies; preserves independent identical users & flags anonymous candidates ([exact.py](../src/feedback_engine/dedup/exact.py)). |
| Parallel `vol = 1` safety policy guardrail | Implemented | Clause-aware negation suppression & quoted-denial retention across 4 risk groups ([guardrail.py](../src/feedback_engine/policy/guardrail.py)). |
| 3-head TF-IDF + LogisticRegression / LightGBM classifier | Implemented (Frozen L1 Baseline) | Separate `issue_type`, `pred_severity`, `actionability` heads with chronological Platt calibration ([classifier.py](../src/feedback_engine/models/classifier.py)). |
| Exposure-aware Gamma–Poisson, NegBin, CUSUM, BY FDR | Implemented (Frozen L1 Core) | Fixed `store x taxonomy` hypothesis family with Besag–Clifford adaptive Monte Carlo ([multiple_testing.py](../src/feedback_engine/anomaly/multiple_testing.py)). |
| 4-way disposition & 5-team routing | Implemented | Deterministic routing across `Store Ops`, `Supply Chain`, `Merchandising`, `Digital`, `HR` ([escalation.py](../src/feedback_engine/routing/escalation.py)). |
| Streamlit Operations Dashboard & 1-page PDF briefs | Implemented | 7 control-room views (`app.py`) + ReportLab 1-page PDF briefs ([regional_brief.py](../src/feedback_engine/reporting/regional_brief.py)). |
| Round 2 validator & dual human annotation workflow | Implemented | Non-destructive validation, dual-review adjudication & provenance checks ([workflow.py](../src/feedback_engine/annotation/workflow.py)). |
| Frozen `google/muril-base-cased` encoder (`[muril]`) | Experimental Opt-In | Disabled by default; hardware benchmarked, awaiting real RT-05 accuracy comparison ([muril_encoder.py](../src/feedback_engine/features/muril_encoder.py)). |
| Semantic incident association (`multilingual-e5-small`) | Planned / Disabled Stub | Explicitly raises `RuntimeError` until Levels 1–2 validate on real data ([association.py](../src/feedback_engine/dedup/association.py)). |
| Real-world RT-05 accuracy & official scoring | Blocked Pending Round 2 Release | Organiser `~40k` dataset, `~30`-class taxonomy, real human labels (`0` rows today), and `evaluate.py` are not yet released. |

---

## Governance & Human Oversight

- **Automated Triage ≠ Confirmation:** Safety policy triggers always enter `HIGH_SAFETY_REVIEW` with `verification_status = UNVERIFIED` until human reviewers inspect the supporting records.
- **Data Separation:** Synthetic demonstration and integration datasets (`SYNTHETIC_DEV_ONLY`, `SYNTHETIC_DEMO_ONLY`) are programmatically isolated from real evaluation reports.
- **No Unfounded Accuracy Claims:** Current verified results cover software correctness, null-hypothesis FDR calibration, synthetic load throughput, and security boundaries—not real RT-05 F1 accuracy.

See [README.md](../README.md) for quick start commands, [Evaluation & Verification Record](EVALUATION.md) (including Quality Gates 1–3 audits: [`POLICY_GUARDRAIL_INDEPENDENT_REVIEW.md`](verification/POLICY_GUARDRAIL_INDEPENDENT_REVIEW.md), [`STATISTICAL_CALIBRATION_AUDIT.md`](verification/STATISTICAL_CALIBRATION_AUDIT.md), and [`FINAL_40K_PERFORMANCE.md`](verification/FINAL_40K_PERFORMANCE.md)), [System Architecture](architecture/SYSTEM_ARCHITECTURE.md) for engineering design, and [Final System Audit](FINAL_SYSTEM_AUDIT.md) for earlier release records.
