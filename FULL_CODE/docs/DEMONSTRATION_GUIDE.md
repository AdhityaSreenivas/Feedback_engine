# Feedback Engine — Reproducible Setup & End-to-End Demonstration Guide

> **Legacy document (pre-R5).** This describes the Feedback Engine as it was before the RT-05
> organiser data was released: synthetic demonstration data and an older schema. Statements about
> data or labels not yet released, "NOT EVALUATED" results, test counts and branch state are out of
> date. For the RT-05 submission, see the [root README](../../README.md) and the
> [project report](r5/PROJECT_REPORT.md).

> **Provenance Notice (`SYNTHETIC_DEMO_ONLY`):** All built-in demo fixtures and generated `outputs/demo/` artifacts are synthetic and tagged `SYNTHETIC_DEMO_ONLY`. They verify end-to-end engineering behaviour, safety gates, exposure adjustment, deduplication, statistical detection, routing, and ReportLab PDF export, and **must not** be interpreted as organiser Round 2 (`RT-05`) ground truth or real-world classifier accuracy.

---

## 1. Environment Requirements & Clean Setup

- **Python:** `>= 3.11`
- **Core Runtime Dependencies (`pyproject.toml`):** `polars`, `duckdb`, `pyarrow`, `rapidfuzz`, `scikit-learn`, `lightgbm`, `scipy`, `pydantic`, `pyyaml`, `reportlab`
- **Optional Extras:**
  - `dashboard`: `streamlit>=1.35.0`
  - `dev`: `pytest>=8.0.0`, `pytest-cov>=5.0.0`
  - `muril`: `transformers>=4.40.0`, `torch>=2.2.0` *(not required for core Level 1, CI, or the dashboard)*

### Recommended One-Command Setup

From the repository root (`Feedback_engine/`):

```bash
# Default: creates .venv (if absent) and installs core + dev tests + Streamlit dashboard (without torch/transformers)
make setup
```

Alternative targeted installs (non-destructive; never deletes an existing `.venv` or user data):

```bash
# Core pipeline + pytest only (smallest footprint, no Streamlit, no PyTorch)
make setup-core

# Dashboard + dev + optional MuRIL encoder runtime (PyTorch + Transformers)
make setup-muril
```

Direct script invocation (override `VENV_DIR` or `PYTHON_BIN` if needed):

```bash
bash scripts/setup_dev.sh --dashboard
```

---

## 2. One-Command Deterministic Demonstration (`make demo`)

Generate the deterministic `SYNTHETIC_DEMO_ONLY` dataset (`seed=42`), write `DEMO_MANIFEST.json`, train a local synthetic demo Level 1 bundle, run the dataset-mode Level 1 CLI pipeline (`scripts/run_level1.py`), and generate 1-page regional PDF briefs:

```bash
make demo
```

### Generated Artifacts under `outputs/demo/`

- `outputs/demo/demo_store_master.csv` — 8 synthetic stores across `West` and `South` spanning express (`450–550 sq ft`), standard (`2,600–3,200 sq ft`), and flagship (`9,500–10,000 sq ft`) formats
- `outputs/demo/demo_feedback.parquet` & `outputs/demo/demo_feedback.csv` — 363 synthetic records across all 4 channels (`online_review`, `app_rating`, `staff_whatsapp`, `call_transcript`), EN / Hinglish / Hindi / Marathi / Marathi-Roman / Tamil text, typos, emojis, and 1 truncated review (`...`)
- `outputs/demo/demo_integration_labels.csv` — synthetic labels strictly for isolated local software-testing/demo training (`SYNTHETIC_DEMO_ONLY`)
- `outputs/demo/demo_level1_model.joblib` — trained local demo TF-IDF + calibrated Logistic Regression bundle
- `outputs/demo/DEMO_MANIFEST.json` — exact record/channel/language counts, planted scenario inventory, and determinism disclosure
- `outputs/demo/pipeline_outputs/level1_summary.json` — pipeline counts and telemetry
- `outputs/demo/pipeline_outputs/regional_brief_South.pdf` & `regional_brief_West.pdf` — ReportLab 1-page regional operational briefs

To validate the generated demo inputs against the Round 2 readiness audit tool:

```bash
make validate-data
```

Wait — note `clean-demo` is scoped strictly to generated demo artifacts (`rm -rf outputs/demo`) so user data and trained project checkpoints outside `outputs/demo` are untouched:

```bash
make clean-demo
```

---

## 3. What to Verify in the Demo & Dashboard

Launch the Streamlit operations dashboard:

```bash
make dashboard
# Equivalent: .venv/bin/streamlit run src/feedback_engine/dashboard/app.py
```

### Deterministic Walkthrough Checklist

1. **Banner & Provenance Guardrail:**
   - Default startup opens Demo Mode with the `SYNTHETIC DEMONSTRATION DATA` warning banner (`SYNTHETIC_DEV_ONLY` / `SYNTHETIC_DEMO_ONLY`).
   - Switching to **Uploaded / Local Data Mode** and loading `outputs/demo/demo_feedback.parquet`, `outputs/demo/demo_store_master.csv`, and `outputs/demo/demo_level1_model.joblib` preserves the synthetic provenance warning while running the full validated Level 1 pipeline (`363` records, `8` stores, `160` escalation groups).

2. **Planted Store Anomalies (`OPERATIONAL_ESCALATION`):**
   - **`DEMO-ST-04` (`West`, 450 sq ft express store):** Sudden `Cold_Chain_Failure` burst across all 4 channels routes to `Supply Chain` with `by_adjusted_q = 7.62e-06` (`observed_horizon_count = 6`, `supporting_record_ids = 8`).
   - **`DEMO-ST-06` (`South`, 3,000 sq ft standard store):** Gradual multi-day `Billing_POS_Failure` CUSUM drift ramps across the 7-day horizon (`cusum_max_stat = 16.90`, `by_adjusted_q = 2.24e-04`) and routes to `Digital` as `OPERATIONAL_ESCALATION`.

3. **Independent `volume = 1` Safety Policy Gate & Clean Negation:**
   - Live wire spark/electric shock (`DEMO-ST-02`), quoted/denial allergen claim (`DEMO-ST-03`), and cashier abuse/bribery report (`DEMO-ST-07`) route immediately at `volume = 1` to `HIGH_SAFETY_REVIEW` (`verification_status = UNVERIFIED`).
   - Clean praise containing negated safety terms (`"no expired items and no allergen contamination anywhere"`) is suppression-guarded (`policy_flag = False`, `negation_suppressed = True`).

4. **Identity-Aware Deduplication & Normalisation:**
   - All 5 dedup dispositions are exercised in `outputs/demo/`: `UNIQUE` (`359`), `CONFIRMED_DUPLICATE` (`1`), `CROSS_CHANNEL_COPY` (`1`), `INDEPENDENT_IDENTICAL` (`1`), and anonymous `DUPLICATE_CANDIDATE` (`1`).
   - Long trailing-ellipsis review sets `is_truncated = True` (`truncated_count = 1`).

5. **Five-Team Functional Queues & Regional PDF Briefs:**
   - Escalations route across all 5 teams (`Digital`, `HR`, `Merchandising`, `Store Ops`, `Supply Chain`).
   - Regional brief downloads produce valid `%PDF-1.4` 1-page briefs for both `South` (`4,547 B`) and `West` (`4,458 B`), carrying the explicit `SYNTHETIC_DEMO_ONLY` fixture banner (`21b4550`).

---

## 4. Determinism vs. Seeded Statistical Simulation

| Pipeline Component | Behaviour |
|---|---|
| `scripts/generate_demo_data.py` | Strictly deterministic given `--seed` (`random.Random(seed)`) and `--n-background`. |
| Normalisation, deduplication, safety policy gate, routing | Strictly deterministic string/regex/identity/threshold logic. |
| TF-IDF + Logistic Regression baseline + chronological Platt calibration | Deterministic on ordered input (`LogisticRegression` + chronological sigmoid). |
| Horizon max-CUSUM Monte Carlo & Negative Binomial burst p-values | Seeded statistical simulation (`random_seed: 42` in `configs/eval.yaml`, Besag-Clifford adaptive sampling in `calibrate_horizon_pvalues_monte_carlo`). |

---

## 5. Automated Tests, Coverage & Round 2 Data Readiness

```bash
# Run test suite without torch/transformers (MuRIL torch-dependent unit tests skip cleanly with explicit reasons)
make test

# Run test suite with coverage report on feedback_engine
make test-cov

# Validate real organiser data when available (rejects synthetic provenance unless --allow-synthetic is passed)
make validate-data FEEDBACK_FILE=path/to/feedback.parquet STORE_MASTER=path/to/store_master.csv
```

See also:
- [docs/PROJECT_OVERVIEW.md](PROJECT_OVERVIEW.md) — non-technical product narrative & user journey
- [docs/architecture/SYSTEM_ARCHITECTURE.md](architecture/SYSTEM_ARCHITECTURE.md) & [DATA_FLOW.md](architecture/DATA_FLOW.md) — engineering blueprint & schema flow
- [docs/METHODOLOGY.md](METHODOLOGY.md) & [EVALUATION.md](EVALUATION.md) — ML/statistical formulation & verification records
- [docs/dashboard/USER_GUIDE.md](dashboard/USER_GUIDE.md) — operational dashboard guide & schema contracts
- [docs/data/ROUND2_DATA_READINESS.md](data/ROUND2_DATA_READINESS.md) — Round 2 ingestion, annotation export, and readiness audit workflow
- [docs/LEVEL2_HANDOFF.md](LEVEL2_HANDOFF.md) — MuRIL candidate status and Level 2 gating decision criteria
- [docs/SECURITY_PRIVACY.md](SECURITY_PRIVACY.md) — ingestion limits, path/upload hardening, and privacy safeguards
- [docs/FINAL_SYSTEM_AUDIT.md](FINAL_SYSTEM_AUDIT.md) — post-promotion system audit & release verification
