# AGENTS.md — Repository Context for AI Agents & Automated Reviewers

This file gives coding agents and automated repository reviewers an accurate, grounded map of **Feedback Engine — Voice-of-Store Intelligence Platform**.

---

## 1. Project Purpose & Canonical Architecture

Feedback Engine turns multi-channel, multilingual retail feedback (`online_review`, `app_rating`, `staff_whatsapp`, `call_transcript` in English, Hinglish, Hindi, Marathi, Tamil) into safety triage alerts, exposure-normalised statistical anomaly signals, functional work queues (`Store Ops`, `Supply Chain`, `Merchandising`, `Digital`, `HR`), a Streamlit operations dashboard, and 1-page ReportLab PDF regional briefs.

### Authoritative Implementation Paths
- **Configs (YAML, loaded via `yaml.safe_load`):** `configs/` (`taxonomy.yaml`, `department_routing.yaml`, `safety_lexicons.yaml`, `exposure.yaml`, `model.yaml`, `stats.yaml`, `eval.yaml`)
- **Typed Contracts:** `src/feedback_engine/contracts/schemas.py` (`RawRecord`, `NormalizedRecord`, `PolicyAlert`, `PredictionOutput`, `DeduplicationResult`, `AnomalySignal`, `EscalationItem`, `StoreMasterRecord`)
- **Ingestion & Readiness:** `src/feedback_engine/ingestion/loader.py`, `src/feedback_engine/ingestion/readiness.py`, `scripts/validate_round2_data.py`
- **Normalisation & Dedup:** `src/feedback_engine/normalisation/cleaner.py`, `src/feedback_engine/dedup/exact.py`, `src/feedback_engine/dedup/association.py` *(disabled Level 3 stub)*
- **Safety Policy Guardrail:** `src/feedback_engine/policy/guardrail.py`
- **Features & Classifiers:** `src/feedback_engine/features/tfidf_features.py`, `src/feedback_engine/features/muril_encoder.py` *(opt-in disabled by default)*, `src/feedback_engine/models/classifier.py`, `train.py`, `infer.py`
- **Statistical Surveillance:** `src/feedback_engine/anomaly/baseline.py`, `detectors.py`, `multiple_testing.py`
- **Disposition, Routing & Reporting:** `src/feedback_engine/routing/escalation.py`, `dispatcher.py`, `src/feedback_engine/reporting/regional_brief.py`
- **Pipeline Runner & Evaluation:** `src/feedback_engine/evaluation/runner.py`, `splits.py`, `metrics.py`, `model_comparison.py`, `scripts/run_level1.py`, `scripts/evaluate_model_candidates.py`
- **Streamlit Control Room:** `src/feedback_engine/dashboard/app.py`, `data_loader.py`, `view_models.py`, `views.py`
- **Annotation & Audit Kits:** `src/feedback_engine/annotation/workflow.py`, `data/annotations/README_ANNOTATION_HANDBOOK.md`, `data/annotations/policy_guardrail_independent_review_blinded.csv`
- **Verification Reports (`docs/verification/`):** `POLICY_GUARDRAIL_V2.md`, `POLICY_GUARDRAIL_INDEPENDENT_REVIEW.md` *(Gate 1)*, `STATISTICAL_VALIDATION_V2.md`, `STATISTICAL_CALIBRATION_AUDIT.md` *(Gate 2)*, `FINAL_40K_PERFORMANCE.md` *(Gate 3)*, `MODEL_READINESS.md`
- **Security Controls:** `src/feedback_engine/security.py`, `src/feedback_engine/logging_utils.py`, `.streamlit/config.toml`

---

## 2. Environment & Verification Commands

- Python **`>= 3.11`** required. Core + tests + dashboard do **not** require `torch` or `transformers` (isolated under optional `[muril]`).
- Setup: `make setup` (or `bash scripts/setup_dev.sh --dashboard`; add `--with-muril` only if running MuRIL benchmarks)
- Test suite: `.venv/bin/pytest -v -ra` (`131 passed`; without `[muril]`, torch-dependent unit tests skip cleanly via `pytest.importorskip("torch")`)
- Coverage: `.venv/bin/pytest --cov=src/feedback_engine --cov-branch --cov-report=term-missing -ra` (`90%` combined branch coverage across `4,774` stmts / `1,544` branches)
- Quality Gate CLIs: `run_policy_challenge.py --all-suites`, `run_statistical_calibration_audit.py --quick`, `run_final_40k_benchmark.py --mode uninstrumented --skip-scaling` (`21.83s` median `40k × 25 × 30`)
- Synthetic demo & validation: `make demo && make validate-data && make clean-demo`
- Launch UI: `.venv/bin/streamlit run src/feedback_engine/dashboard/app.py`

---

## 3. Non-Negotiable Repository Invariants

1. **Level 1 Core Is Frozen:** Do not modify statistical formulas, fixed `store_master x taxonomy` family construction, Besag–Clifford / BY logic, `vol = 1` policy override behavior, or classifier defaults unless fixing a proven defect with explicit regression tests.
2. **Real RT-05 Ground Truth Is Not Released Yet:** Zero human-adjudicated RT-05 rows exist in `data/annotations/`. `configs/taxonomy.yaml` has `schema_status: "PLACEHOLDER_DEV_SCHEMA_REPLACE_ON_ROUND2"`. Never present `SYNTHETIC_DEV_ONLY` or `SYNTHETIC_DEMO_ONLY` benchmark numbers as real RT-05 model accuracy.
3. **Never Convert Sentiment Labels to Operational Targets:** Sentiment polarity and support intent labels must be rejected by evaluation/annotation paths.
4. **MuRIL Boundary:** Keep `google/muril-base-cased` opt-in (`level2_muril.enabled: false`), lazily imported, and hardcoded to `trust_remote_code=False`. Never silently replace the TF-IDF + LogisticRegression baseline.
5. **Security & Data Hygiene:** Preserve byte-for-byte `RawRecord.raw_text`; normalize tz-aware timestamps to naive UTC via `loader.py` / `readiness.py`; enforce 50 MiB / 100k row upload limits, trusted model artifact paths, CSV formula neutralization, and PII log/display redaction; never commit datasets, secrets, `.joblib`/model weights, or machine-specific home-directory paths.
