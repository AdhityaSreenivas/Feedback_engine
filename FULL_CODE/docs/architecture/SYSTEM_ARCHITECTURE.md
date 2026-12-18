# System Architecture — Feedback Engine

> **Legacy document (pre-R5).** This describes the Feedback Engine as it was before the RT-05
> organiser data was released: synthetic demonstration data and an older schema. Statements about
> data or labels not yet released, "NOT EVALUATED" results, test counts and branch state are out of
> date. For the RT-05 submission, see the [root README](../../../README.md) and the
> [project report](../r5/PROJECT_REPORT.md).

This document describes the implemented software architecture, module boundaries, Pydantic data contracts, runtime configuration, security boundaries, and failure semantics of **Feedback Engine — Voice-of-Store Intelligence Platform**.

---

## 1. System Context

Feedback Engine runs locally or inside a single-operator VPC as:
1. A **batch/CLI processing and evaluation suite** (`scripts/run_level1.py`, `scripts/validate_round2_data.py`, `scripts/evaluate_model_candidates.py`, `scripts/benchmark_muril.py`, `scripts/generate_demo_data.py`), and
2. A **local Streamlit operations control room** (`src/feedback_engine/dashboard/app.py`) over immutable pipeline snapshots.

External cloud LLM calls and browser telemetry are not used. The only optional network interaction is downloading HuggingFace weights for the opt-in experimental encoder (`google/muril-base-cased`) when explicitly invoked without `--local-files-only`.

---

## 2. High-Level Architecture Diagram

```mermaid
flowchart LR
    subgraph Ingress["1. Ingestion & Validation"]
        IN["CSV / Parquet / NDJSON\n(Feedback + store_master)"] --> SEC["Security & Limit Gate\n(<=50 MiB, <=100k rows, URI block)"]
        SEC --> VAL["loader.py / readiness.py\n(Pydantic + UTC Naive Normalization)"]
        VAL --> STORE["raw_records.parquet + DuckDB"]
    end

    subgraph Core["2. Frozen Level 1 Signal Pipeline"]
        VAL --> NORM["cleaner.py\n(NFKC, Shorthand, Emoji, Fuzzy Repair)"]
        NORM --> DEDUP["exact.py\n(Identity-Aware Exact Dedup)"]
        NORM --> POL["guardrail.py\n(Parallel Vol=1 Safety Gate)"]
        NORM --> FEAT["tfidf_features.py\n(Char 3-5, Word 1-2, Channel, Meta)"]
        FEAT --> CLS["classifier.py / infer.py\n(Issue, Pred Severity, Actionability)"]
        DEDUP --> STAT["baseline.py + detectors.py + multiple_testing.py\n(Gamma-Poisson, NegBin, CUSUM, Besag-Clifford MC, BY FDR)"]
        CLS --> STAT
        POL --> ESC["escalation.py + dispatcher.py\n(4-Way Disposition & 5-Team Routing)"]
        DEDUP --> ESC
        CLS --> ESC
        STAT --> ESC
    end

    subgraph Presentation["3. Control Room & Reporting"]
        ESC --> BRIEF["regional_brief.py\n(Top 5 + Trends + ReportLab PDF)"]
        ESC --> DASH["dashboard/data_loader.py & view_models.py"]
        DASH --> UI["Streamlit Control Room (app.py / views.py)"]
    end

    subgraph OptL2["4. Experimental & Readiness Modules"]
        MURIL["muril_encoder.py\n(Opt-in Frozen MuRIL, disabled by default)"] -. "model_comparison.py\n(Gated Candidate Eval)" .-> CLS
        ANN["annotation/workflow.py + splits.py\n(Dual Review, Adjudication, Group/Store Splits)"] -. "When RT-05 Labels Arrive" .-> CLS
    end
```

---

## 3. Module Responsibilities & Canonical Paths

| Layer | Module | Responsibility | Key Contract / Output |
|---|---|---|---|
| **Config** | [`src/feedback_engine/config.py`](../../src/feedback_engine/config.py) | Load 7 YAML configs safely (`yaml.safe_load`) into `EngineConfig`. | `EngineConfig` |
| **Contracts** | [`src/feedback_engine/contracts/schemas.py`](../../src/feedback_engine/contracts/schemas.py) | Typed immutable Pydantic v2 schemas and enums across stages. | `RawRecord`, `NormalizedRecord`, `PolicyAlert`, `PredictionOutput`, `DeduplicationResult`, `AnomalySignal`, `EscalationItem`, `StoreMasterRecord` |
| **Ingestion** | [`src/feedback_engine/ingestion/loader.py`](../../src/feedback_engine/ingestion/loader.py) | Read CSV/Parquet/NDJSON under size/row bounds, coerce channel aliases, normalize tz-aware timestamps to naive UTC, persist Parquet/DuckDB with explicit schema. | `list[RawRecord]`, `list[StoreMasterRecord]` |
| **Readiness** | [`src/feedback_engine/ingestion/readiness.py`](../../src/feedback_engine/ingestion/readiness.py) | Non-destructive Round 2 schema audit, recoverable coercions, quality distributions, synthetic-vs-real provenance check. | `Round2ValidationResult` |
| **Normalisation** | [`src/feedback_engine/normalisation/cleaner.py`](../../src/feedback_engine/normalisation/cleaner.py) | Preserve `raw_text` untouched; derive clean `norm_text` and structural cues (`is_truncated`, `has_numeric_unit`, `asset_entities`, language hints). | `NormalizedRecord` |
| **Deduplication** | [`src/feedback_engine/dedup/exact.py`](../../src/feedback_engine/dedup/exact.py) | 72-hour identity-aware exact deduplication across `copy_provenance_id`, `message_id`, `(source_record_id, ingestion_provenance)`, and `reporter_id`. | `DeduplicationResult` |
| **Level 3 Stub** | [`src/feedback_engine/dedup/association.py`](../../src/feedback_engine/dedup/association.py) | Disabled `multilingual-e5-small` semantic association stub (`RuntimeError` when disabled). | — |
| **Policy Gate** | [`src/feedback_engine/policy/guardrail.py`](../../src/feedback_engine/policy/guardrail.py) | Independent `volume = 1` rule engine for `physical_safety`, `allergens`, `hygiene`, `staff_misconduct` with clause-aware negation and quote preservation. | `PolicyAlert` |
| **Features** | [`src/feedback_engine/features/tfidf_features.py`](../../src/feedback_engine/features/tfidf_features.py) | Char `3–5` + Word `1–2` TF-IDF + channel one-hot + 7 numeric metadata signals. | Sparse CSR matrix |
| **Opt-in Encoder** | [`src/feedback_engine/features/muril_encoder.py`](../../src/feedback_engine/features/muril_encoder.py) | Lazy, frozen `google/muril-base-cased` mean-pooling extractor (`trust_remote_code=False`, disabled by default). | `MuRILEncodingOutput` |
| **Models** | [`src/feedback_engine/models/classifier.py`](../../src/feedback_engine/models/classifier.py), [`train.py`](../../src/feedback_engine/models/train.py), [`infer.py`](../../src/feedback_engine/models/infer.py) | Three independent heads (`issue_head`, `severity_head`, `action_head`) with chronological `sigmoid` Platt calibration; `.joblib` bundle type check. | `Level1ClassifierBundle`, `PredictionOutput` |
| **Anomaly Stats** | [`src/feedback_engine/anomaly/baseline.py`](../../src/feedback_engine/anomaly/baseline.py), [`detectors.py`](../../src/feedback_engine/anomaly/detectors.py), [`multiple_testing.py`](../../src/feedback_engine/anomaly/multiple_testing.py) | Exposure proxy `w_s`, weekday `gamma_d`, empirical Bayes priors, Conjugate Gamma posterior, exact NegBin burst, Poisson LLR CUSUM, Besag–Clifford MC, Bonferroni comb, BY FDR over fixed `M = |S| x |I|`. | `GammaPosterior`, `AnomalySignal` |
| **Routing** | [`src/feedback_engine/routing/escalation.py`](../../src/feedback_engine/routing/escalation.py), [`dispatcher.py`](../../src/feedback_engine/routing/dispatcher.py) | Four-way disposition (`HIGH_SAFETY_REVIEW`, `OPERATIONAL_ESCALATION`, `WATCHLIST`, `SUPPRESSED`) + five owning functions + SLA assignment. | `EscalationItem` |
| **Reporting** | [`src/feedback_engine/reporting/regional_brief.py`](../../src/feedback_engine/reporting/regional_brief.py) | Per-region exposure-adjusted Top 5 ranking, trend arrows, XML-escaped PII-masked 1-page ReportLab PDF. | Regional dict & PDF bytes |
| **Dashboard** | [`src/feedback_engine/dashboard/app.py`](../../src/feedback_engine/dashboard/app.py), [`data_loader.py`](../../src/feedback_engine/dashboard/data_loader.py), [`view_models.py`](../../src/feedback_engine/dashboard/view_models.py), [`views.py`](../../src/feedback_engine/dashboard/views.py) | 7-page Streamlit UI (`SYNTHETIC_DEV_ONLY` Demo Mode cached; Local/Uploaded workspaces scoped strictly to `st.session_state`), immutable filtering, sanitized CSV exports. | `DashboardWorkspace`, `FilteredView` |
| **Orchestration & Eval** | [`src/feedback_engine/evaluation/runner.py`](../../src/feedback_engine/evaluation/runner.py), [`splits.py`](../../src/feedback_engine/evaluation/splits.py), [`metrics.py`](../../src/feedback_engine/evaluation/metrics.py), [`model_comparison.py`](../../src/feedback_engine/evaluation/model_comparison.py) | Complete `run_level1_pipeline()`, chronological + 20% leave-store-out + bridge-group exclusion, calibration metrics, TF-IDF vs. MuRIL comparison & gating. | Summary JSON & PDF paths |
| **Annotation** | [`src/feedback_engine/annotation/workflow.py`](../../src/feedback_engine/annotation/workflow.py) | PII-minimized annotation export, dual-review disagreement preservation, kappa/Jaccard audit, evaluation-ready export block on unresolved rows. | Audit JSON, Parquet/CSV |
| **Security & Logging** | [`src/feedback_engine/security.py`](../../src/feedback_engine/security.py), [`logging_utils.py`](../../src/feedback_engine/logging_utils.py) | Byte/row/extension limits, trusted model/config root resolution, traversal guards, CSV formula neutralization, PII display/log redaction. | Sanitized strings, validated paths |

---

## 4. Configuration Surface (`configs/`)

All domain assumptions are isolated in YAML under `configs/` (loaded via `yaml.safe_load`):
- [`taxonomy.yaml`](../../configs/taxonomy.yaml) — currently marked `PLACEHOLDER_DEV_SCHEMA_REPLACE_ON_ROUND2` (`10` dev operational issue IDs, `severity_levels`, `severity_encoding`, `actionable_labels`).
- [`department_routing.yaml`](../../configs/department_routing.yaml) — maps issues deterministically to `Store Ops`, `Supply Chain`, `Merchandising`, `Digital`, `HR`, plus `sla_by_disposition`.
- [`safety_lexicons.yaml`](../../configs/safety_lexicons.yaml) — exact phrases, stem tokens, clause splitters, negation cues, quoted/denial cues, hypothetical cues, fuzzy threshold (`88`, min len `5`).
- [`exposure.yaml`](../../configs/exposure.yaml) — proxy `store_size`, `cold_start.min_history_days: 7`, prior hierarchy (`region_format -> store_format -> global_prior`).
- [`model.yaml`](../../configs/model.yaml) — Char `3-5` (`max_features: 25000`), Word `1-2` (`max_features: 10000`), LogisticRegression (`C=2.0`, `class_weight="balanced"`), chronological `sigmoid` Platt (`0.20` tail, `allow_isotonic: false`), disabled `level2_muril` settings (`cpu`, `trust_remote_code: false`).
- [`stats.yaml`](../../configs/stats.yaml) — `guard_band_days: 3`, `fixed_horizon_days: 14`, `rolling_window_days: [2, 3]`, `shift_multiplier_kappa: 3.5`, `min_mu0: 0.005`, `monte_carlo_null_simulations: 400`, `combination_method: "bonferroni_min_2"`, `fdr_method: "BY"`, `fdr_alpha: 0.05`, `watchlist_alpha: 0.15`, `min_independent_actionable_reports: 2`, `actionability_threshold_tau: 0.65`.
- [`eval.yaml`](../../configs/eval.yaml) — chronological fractions (`0.70 / 0.15 / 0.15`), `leave_store_out_fraction: 0.20`, unlabelled warm-up allowed (`true`), held-out labels in training forbidden (`false`), `evaluate_py_path: null`.

---

## 5. Failure Handling & Fail-Closed Guarantees

1. **Missing Model Artifact:** Raises `ModelNotTrainedError` cleanly without fabricating predictions.
2. **Unknown `store_id` or Unmapped Taxonomy Category:** `run_level1_pipeline()` raises `ValueError` immediately before hypothesis family construction or scoring.
3. **Oversized Upload or Corrupt Input:** `read_tabular_file()` rejects `>50 MiB` files or `>100,000` rows with explicit `ValueError`—rows are never silently truncated.
4. **Routing Config Gaps in UI:** Missing `department_routing.yaml` entries surface in a red alert banner and an explicit `UNASSIGNED (Routing Config Problem)` queue tab (`dashboard/view_models.py`).
5. **Untrusted Models / Remote Paths:** Browser `.joblib`/archive uploads and remote URIs (`http://`, `s3://`, etc.) are rejected in `security.py` and `dashboard/data_loader.py`.

For the exact stage-by-stage schema transformation trace, see [Data Flow](DATA_FLOW.md). For equations and statistical derivations, see [Methodology](../METHODOLOGY.md).
