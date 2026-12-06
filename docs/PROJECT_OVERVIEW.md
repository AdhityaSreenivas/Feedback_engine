# Project Overview — Feedback Engine

**Feedback Engine — Voice-of-Store Intelligence Platform** transforms noisy, multilingual retail customer and staff feedback into evidence-backed operational priorities, emerging-incident alerts, and weekly regional action briefs.

---

## Executive Summary

Retail operations teams receive thousands of comments each week across disconnected systems: public online reviews, mobile app ratings, internal store-staff chat messages, and call-centre transcripts. Manually triaging ~40,000 multilingual, shorthand-heavy, duplicate-prone messages is slow and brittle. Worse, naive approaches—such as counting raw complaints or sorting stores by negative sentiment—fail operationally: high-traffic flagship stores look perpetually noisy while emerging failures at small express stores hide in low counts, and serious single safety incidents risk being drowned out.

Feedback Engine separates **what happened** (issue classification), **how urgent it might be** (parallel safety guardrails vs. actionability prediction), **whether a pattern is statistically abnormal** (exposure-normalised Gamma–Poisson / CUSUM / Negative Binomial detection), and **who owns remediation** (five deterministic functional queues), while keeping every decision traceable back to raw evidence and human verification.

---

## Why This Problem Matters

1. **Disjointed Channels Hide Corroboration:** A warm freezer reported by one customer in a Tamil app review, one shopper on an English web review, and one employee on Hinglish WhatsApp may look like three minor isolated entries in separate spreadsheets—yet together they signal an acute cold-chain outage.
2. **Unequal Store Exposure Distorts Raw Counts:** A `10,000 sq ft` flagship store naturally generates far more daily feedback than a `450 sq ft` express store. Judging risk purely on raw count misses sudden failures in smaller outlets and floods flagship managers with routine background noise.
3. **Sentiment Is Not Operational Actionability:** *"Worst store ever!!"* is strongly negative sentiment (`LOW` actionability if no fault is specified), whereas *"pos machine hang hotoy card swipe fail zhala counter 1 var"* identifies an actionable `Billing_POS_Failure` for `Digital` ops.
4. **High-Severity Risks Cannot Wait for statistical Volume:** Exposed electrical wiring, allergen contamination claims, foul hygiene odors, or staff misconduct must surface immediately at `volume = 1`, marked explicitly as `UNVERIFIED` pending human triage rather than auto-confirmed.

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
