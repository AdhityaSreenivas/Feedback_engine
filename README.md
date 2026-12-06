# Feedback_engine

**ZENITH'26 RT-05 — Turning Store Chatter Into Action: The Voice-of-Store Engine**

> **Current Development Stage:** **Level 1 Core Pipeline Frozen & Signed Off; Level 2 Dashboard, Data Readiness, Security Hardening, Optional MuRIL Tooling & Release Workflow Implemented.**
>
> Organiser Round 2 datasets (`40k` multi-channel records, `store_master`, ~30-class taxonomy, and `evaluate.py`) are not yet released; real RT-05 classification accuracy and TF-IDF vs. MuRIL selection therefore remain **blocked until Round 2 data arrives**.

---

## Architecture Overview (7-Stage Pipeline + Operational UI)

1. **Four-Channel Ingestion & Normalisation (`Polars`, `DuckDB`, `RapidFuzz`)**: Ingests `online_review`, `app_rating`, `staff_whatsapp`, and `call_transcript` from `CSV`, `Parquet`, or `NDJSON` while preserving `raw_text` byte-for-byte. Derives `norm_text` with Unicode NFKC, emoji tokens, shorthand expansion, boilerplate stripping, controlled fuzzy typo repair, truncation markers, and EN/Hinglish/Hindi/Tamil/Marathi cues.
2. **Independent Deterministic Safety Policy Gate (`Level 1 — Frozen`)**: Runs in parallel at `volume = 1` for physical safety, allergens, hygiene, and staff misconduct with clause-aware negation, quote/denial preservation, `final_severity = HIGH`, `disposition = HIGH_SAFETY_REVIEW`, and `verification_status = UNVERIFIED` (leaving `pred_severity` untouched).
3. **Three Independent Baseline Classifiers (`scikit-learn`, `lightgbm`, `scipy`)**: Character `3–5` gram + word `1–2` gram TF-IDF + channel/format metadata with chronological Platt calibration (`LogisticRegression`, plus `LightGBM` option) predicting `issue_type`, `pred_severity`, and calibrated `P(actionable)`. Experimental frozen `google/muril-base-cased` mean-pooling (`[muril]`) is optional, gated, and benchmarkable without changing default predictions.
4. **Identity-Aware Exact Deduplication (`Level 1 — Frozen`)**: Collapses confirmed ingestion/reporter duplicates (`CONFIRMED_DUPLICATE`) and explicit copies (`CROSS_CHANNEL_COPY`) while preserving independent identical complaints (`INDEPENDENT_IDENTICAL`) and flagging anonymous repeats (`DUPLICATE_CANDIDATE`).
5. **Statistical Anomaly Detection (`Level 1 — Frozen`)**: Hierarchical Gamma-Poisson exposure baseline (weekday `gamma_d` + cold-start regional/format fallback), Negative Binomial burst test, Poisson LLR CUSUM, Besag-Clifford adaptive Monte Carlo max-CUSUM calibration, dependence-valid combination, and Benjamini-Yekutieli (BY) FDR control over complete store × taxonomy families.
6. **Four-Way Disposition & Five-Team Routing**: Deterministic escalation routing across `Store Ops`, `Supply Chain`, `Merchandising`, `Digital`, and `HR` (`HIGH_SAFETY_REVIEW`, `OPERATIONAL_ESCALATION`, `WATCHLIST`, `SUPPRESSED`).
7. **Weekly 1-Page Regional PDF Brief (`ReportLab`) & Operational Dashboard (`Streamlit`)**: Interactive Voice-of-Store operations control room (`src/feedback_engine/dashboard/app.py`) with `SYNTHETIC_DEV_ONLY` Demo Mode, validated local/uploaded file inspection, team queues, safety review centre, source provenance drill-down, and regional PDF export.

---

## Reproducible Quick Start

### Prerequisites
- Python `>= 3.11`
- Core & dashboard setup requires **no PyTorch or HuggingFace weights** (`torch` and `transformers` live under optional extras `[muril]` / `[level2]`).

```bash
# Non-destructive setup: creates .venv (if absent) and installs core + pytest + Streamlit dashboard
make setup

# Core Level 1 pipeline + pytest only (without Streamlit or PyTorch)
make setup-core

# Optional: also install PyTorch + Transformers for experimental MuRIL benchmarking
make setup-muril
```

Manual equivalent:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,dashboard]"
```

---

## Common Workflows (`Makefile` & Scripts)

### 1. Run One-Command End-to-End Demo (`SYNTHETIC_DEMO_ONLY`)

Generates `outputs/demo/` (`363` records across `8` stores, all `4` channels, multilingual noise, safety triggers, clean negation, all `5` dedup states, express-store `DEMO-ST-04` cold-chain burst, standard-store `DEMO-ST-06` POS gradual drift), trains a local demo bundle, runs `scripts/run_level1.py --mode dataset`, and writes regional PDF briefs:

```bash
make demo
make validate-data
make clean-demo   # removes outputs/demo/ only
```

### 2. Launch the Operational Dashboard (`Streamlit`)

```bash
make dashboard
# Equivalent: .venv/bin/streamlit run src/feedback_engine/dashboard/app.py
```

Starts in **Demo Mode (`SYNTHETIC_DEV_ONLY`)** by default and accepts validated local/uploaded files (`CSV`, `Parquet`, `NDJSON`). Uploaded `.joblib` model artifacts and remote URI paths (`s3://`, `http://`, etc.) are rejected for security; see [`docs/dashboard/USER_GUIDE.md`](docs/dashboard/USER_GUIDE.md) and [`docs/SECURITY_PRIVACY.md`](docs/SECURITY_PRIVACY.md).

### 3. Run Automated Tests & Coverage

```bash
make test       # runs .venv/bin/pytest -ra (torch-only unit tests skip cleanly when [muril] is absent)
make test-cov   # runs pytest with coverage report on feedback_engine
```

### 4. Validate Organiser Round 2 Data & Export Annotation Batches

```bash
python scripts/validate_round2_data.py \
  --feedback-file path/to/feedback.parquet \
  --store-master path/to/store_master.csv \
  --audit-splits
```

For dual human annotation workflows, evaluation-ready adjudication checks, and candidate evaluation (`TF-IDF` vs. gated `MuRIL`), see [`docs/data/ROUND2_DATA_READINESS.md`](docs/data/ROUND2_DATA_READINESS.md) and [`docs/LEVEL2_HANDOFF.md`](docs/LEVEL2_HANDOFF.md).

### 5. Run Level 1 CLI Directly

```bash
# Built-in synthetic dev fixture
python scripts/run_level1.py --mode dev-fixture

# External / dataset files with an existing trained bundle
python scripts/run_level1.py --mode dataset \
  --feedback-file path/to/feedback.parquet \
  --store-master path/to/store_master.csv \
  --model-artifact path/to/trained_level1.joblib \
  --output-dir outputs/run_dataset
```

---

## Automated CI (`.github/workflows/ci.yml`)

GitHub Actions (`Feedback Engine CI`) validates every push/PR to `main` or `level2/overnight-build` using minimal `contents: read` permissions:
- Clean Python `3.11` install of `.[dev,dashboard]` **without `torch` or `transformers`** (`pip check` + import assertion)
- Repository hygiene (`git diff --check` + zero tracked files `> 1 MB`)
- Full `pytest -v -ra` suite (explicitly reporting any optional `[muril]` skips)
- Deterministic `make demo`-equivalent pipeline generation, regional PDF verification (`%PDF`), and headless Streamlit `AppTest` smoke check

---

## Technology Stack (`pyproject.toml`)

- **Core Pipeline:** `polars`, `duckdb`, `pyarrow`, `rapidfuzz`, `scikit-learn`, `lightgbm`, `scipy`, `pydantic`, `pyyaml`, `reportlab`
- **Dashboard (`[dashboard]`):** `streamlit`
- **Dev/QA (`[dev]`):** `pytest`, `pytest-cov`
- **Optional Experimental Encoder (`[muril]`):** `transformers`, `torch` *(excluded from core runtime and CI)*

---

## Dataset Provenance, Security & Known Limitations

- **Organiser Data Still Pending:** Real Round 2 (`40k` records, ~30-class taxonomy, `evaluate.py`) is unavailable. All included demo/dev outputs are synthetic (`SYNTHETIC_DEMO_ONLY` / `SYNTHETIC_DEV_ONLY`) and must not be reported as RT-05 accuracy.
- **Model Selection Deferred:** `TF-IDF + LogisticRegression` remains the production baseline; switching to optional frozen `google/muril-base-cased` fusion awaits real RT-05 labelled evaluation via `scripts/evaluate_model_candidates.py`.
- **Dataset Governance:** Verified public datasets (including non-commercial `CC BY-NC-SA 4.0` restrictions and `STAR-IL` quarantine status) are tracked in [`data/raw/DATASET_MANIFEST.yaml`](data/raw/DATASET_MANIFEST.yaml). Sentiment labels (`positive`/`negative`/`neutral`) are strictly rejected as RT-05 labels; see [`data/annotations/README_ANNOTATION_HANDBOOK.md`](data/annotations/README_ANNOTATION_HANDBOOK.md).

---

## Documentation Map

- [`docs/DEMONSTRATION_GUIDE.md`](docs/DEMONSTRATION_GUIDE.md) — clean setup, `make demo`, walkthrough scenarios & determinism notes
- [`docs/dashboard/USER_GUIDE.md`](docs/dashboard/USER_GUIDE.md) — Voice-of-Store Streamlit control room guide
- [`docs/data/ROUND2_DATA_READINESS.md`](docs/data/ROUND2_DATA_READINESS.md) — organiser Round 2 validation & annotation workflow
- [`docs/LEVEL2_HANDOFF.md`](docs/LEVEL2_HANDOFF.md) — MuRIL candidate evaluation & integration gate
- [`docs/SECURITY_PRIVACY.md`](docs/SECURITY_PRIVACY.md) — security audit findings, upload limits & path safeguards
- [`docs/verification/LEVEL1_SIGNOFF.md`](docs/verification/LEVEL1_SIGNOFF.md) — frozen Level 1 statistical verification record
