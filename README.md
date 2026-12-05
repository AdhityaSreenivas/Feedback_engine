# Feedback_engine

**ZENITH'26 RT-05 — Turning Store Chatter Into Action: The Voice-of-Store Engine**

> **Current Development Stage:** **Level 1 Core Pipeline Implemented & Locally Tested on `SYNTHETIC_DEV_ONLY` Fixtures.**  
> Organiser Round 2 datasets (`40k` multi-channel records, `store_master`, ~30-class taxonomy, and `evaluate.py`) are not yet released; real RT-05 model accuracy is therefore **not yet measurable**.

---

## Architecture Overview (Frozen 7-Stage Pipeline)

1. **Four-Channel Ingestion & Normalisation (`Polars`, `DuckDB`, `RapidFuzz`)**: Ingests `online_review`, `app_rating`, `staff_whatsapp`, and `call_transcript` while preserving `raw_text` byte-for-byte. Derives `norm_text` with Unicode NFKC, emoji tokens, shorthand expansion, boilerplate stripping, controlled fuzzy typo repair, and EN/Hinglish/Tamil/Marathi cues.
2. **Independent Deterministic Safety Policy Gate (`Level 1 — Implemented & Tested`)**: Runs in parallel at `volume = 1` for physical safety, allergens, hygiene, and staff misconduct with clause-aware negation, quote/denial preservation, and `final_severity = HIGH`, `disposition = HIGH_SAFETY_REVIEW`, `verification_status = UNVERIFIED` (while keeping classifier `pred_severity` intact).
3. **Three Independent Baseline Classifiers (`Level 1 — Implemented & Tested on Dev Fixtures`)**: Character `3–5` gram + word `1–2` gram TF-IDF + metadata with calibrated `LogisticRegression` (and `LightGBM` option) predicting `issue_type`, `pred_severity`, and calibrated `P(actionable)` independently. *(Level 2 frozen `google/muril-base-cased` mean-pooling fusion is stubbed and gated behind CPU throughput & accuracy benchmarks.)*
4. **Identity-Aware Exact Deduplication (`Level 1 — Implemented & Tested`)**: Removes confirmed ingestion/reporter duplicates and explicit cross-channel copies while preserving independent identical reports (`INDEPENDENT_IDENTICAL`) and flagging ambiguous cases (`DUPLICATE_CANDIDATE`). *(Level 3 semantic association via `multilingual-e5-small` is disabled in Level 1.)*
5. **Statistical Anomaly Detection (`Level 1/2 Core — Implemented & Tested`)**: Hierarchical Gamma-Poisson exposure baseline (with weekday $\gamma_d$ adjustment and cold-start regional/format fallback), Negative Binomial posterior predictive burst test, Poisson LLR CUSUM ($S_t$), fixed-horizon Monte Carlo max-CUSUM calibration, dependence-valid combination, and Benjamini-Yekutieli (BY) FDR control.
6. **Four-Way Disposition & Five-Team Routing**: Routes alerts deterministically to `Store Ops`, `Supply Chain`, `Merchandising`, `Digital`, and `HR`.
7. **Weekly 1-Page Regional PDF Brief (`ReportLab`)**: Exports per-region Top 5 exposure-adjusted issues, safety reviews, local spikes, trend arrows (`↑`/`↓`/`→`), and verbatim quotes.

---

## Quick Start (Level 1 CLI & Level 2 Dashboard)

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pip install "streamlit>=1.35.0"
```

### Run Tests
```bash
.venv/bin/pytest -ra
```

### Launch Operational Dashboard (Level 2)
```bash
.venv/bin/streamlit run src/feedback_engine/dashboard/app.py
```
Starts in **Demo Mode (`SYNTHETIC_DEV_ONLY`)** by default and supports validated local/uploaded files (`CSV`, `Parquet`, `NDJSON`) alongside regional ReportLab PDF export. See [`docs/dashboard/USER_GUIDE.md`](docs/dashboard/USER_GUIDE.md) for schemas and troubleshooting.

### Run End-to-End Level 1 Integration Demo (`SYNTHETIC_DEV_ONLY`)
```bash
python scripts/run_level1.py --mode dev-fixture
```

### Run on External / Round 2 Dataset Files
```bash
python scripts/run_level1.py --mode dataset \
  --feedback-file path/to/feedback.parquet \
  --store-master path/to/store_master.csv \
  --model-artifact path/to/trained_level1.joblib
```

---

## Dataset Provenance & Annotation Rules

- Verified public datasets (including non-commercial `CC BY-NC-SA 4.0` restrictions and `STAR-IL` quarantine status) are tracked in [`data/raw/DATASET_MANIFEST.yaml`](data/raw/DATASET_MANIFEST.yaml).
- Raw third-party datasets are **never** committed to the repository.
- Sentiment polarity labels (`positive`/`negative`/`neutral`) are strictly rejected as RT-05 operational labels; human annotation guidelines live in [`data/annotations/README_ANNOTATION_HANDBOOK.md`](data/annotations/README_ANNOTATION_HANDBOOK.md).

---

## Milestone Status

- **Frozen & Statistically Signed Off (Level 1 — `main` commit `fe22206`, verified in [`docs/verification/LEVEL1_SIGNOFF.md`](docs/verification/LEVEL1_SIGNOFF.md)):** Configs, Pydantic schemas, 4-channel ingestion/normalisation, identity-aware exact dedup, clause-aware policy gate, 3-head TF-IDF baseline with chronological Platt calibration, Gamma-Poisson + NegBin + max-CUSUM + Besag-Clifford adaptive MC + BY FDR over complete store-by-taxonomy families, leave-store-out + chronological split isolation, 4-way escalation/5-team routing, 1-page PDF regional briefs, CLI runner.
- **Implemented & Tested (Level 2 Dashboard — `level2/overnight-build`):** Complete 7-view Streamlit Voice-of-Store Operations Control Room (`src/feedback_engine/dashboard/`) with Demo Mode (`SYNTHETIC_DEV_ONLY`), validated Local/Uploaded Data Mode, team queues, safety review centre, source provenance drill-down, exposure-normalized trends, and ReportLab PDF export.
- **Pending Next (Level 2 NLP):** Frozen `google/muril-base-cased` CPU benchmark & gated fusion.
- **Stretch (Level 3):** `intfloat/multilingual-e5-small` (`"query: "` prefix) semantic incident association.
- **Blocked Until Round 2 Release:** Real RT-05 classifier accuracy, `evaluate.py` official scoring, and final ~30-category taxonomy mapping.
