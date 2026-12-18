# Voice-of-Store Engine — Dashboard User Guide

> **Legacy document (pre-R5).** This describes the Feedback Engine as it was before the RT-05
> organiser data was released: synthetic demonstration data and an older schema. Statements about
> data or labels not yet released, "NOT EVALUATED" results, test counts and branch state are out of
> date. For the RT-05 submission, see the [root README](../../../README.md) and the
> [project report](../r5/PROJECT_REPORT.md).

The Feedback Engine dashboard provides an operational control room over the frozen Level 1 pipeline (`src/feedback_engine/`). It surfaces safety policy reviews, statistically calibrated store-category spikes, functional work queues, source-level provenance drill-down, exposure-normalized store comparisons, and ReportLab 1-page PDF regional briefs.

> **Synthetic vs. Real Data Distinction:** When running in **Demo Mode** (or evaluating dev fixtures), every view displays an explicit **`SYNTHETIC DEMONSTRATION DATA (SYNTHETIC_DEV_ONLY)`** notice. Demo records do not represent real stores, real customers, or organiser Round 2 RT-05 evaluation performance. Unreleased Round 2 operational accuracy is **not** claimed.

---

## 1. Prerequisites & Installation

- **Python:** `>= 3.11`
- **Dependencies:** Core Level 1 packages (`polars`, `duckdb`, `pyarrow`, `scikit-learn`, `lightgbm`, `scipy`, `pydantic`, `rapidfuzz`, `reportlab`) plus Level 2 UI dependency (`streamlit >= 1.35.0`).

```bash
cd Feedback_engine
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pip install "streamlit>=1.35.0"
```

*(Note: `pip install -e ".[level2]"` installs Streamlit along with optional HuggingFace/PyTorch packages needed only when running Level 2 MuRIL benchmarks.)*

---

## 2. Launching the Dashboard

From the repository root:

```bash
.venv/bin/streamlit run src/feedback_engine/dashboard/app.py
```

For headless server environments or automated verification:

```bash
.venv/bin/streamlit run src/feedback_engine/dashboard/app.py --server.headless true --server.port 8501
```

---

## 3. Data Modes

### Demo Mode (`SYNTHETIC_DEV_ONLY`)
1. Open the app — **Demo Mode (`SYNTHETIC_DEV_ONLY`)** is selected by default in the sidebar **Operational Data Mode** selector.
2. The app deterministically executes the frozen Level 1 pipeline over synthetic multi-channel fixtures (`seed=42`, covering `physical_safety`, `allergens`, `hygiene`, `staff_misconduct`, all 5 team queues, cross-channel copies, and unverified duplicate candidates).
3. Demo output is cached across UI interactions (`@st.cache_data`) so changing sidebar filters or pages updates instantaneously without re-running model training.

### Uploaded / Local Data Mode
Use this mode for real organiser or local evaluation datasets without modifying code or bypassing Level 1 guardrails:
1. Select **Uploaded / Local Data Mode** in the sidebar.
2. Choose **Upload Files (CSV/Parquet/NDJSON)** to drag-and-drop files in the browser, or **Local Filesystem Paths** to load files directly from local disk.
3. Verify the **Config Directory** (`configs`) and **Trained Level 1 Model (`.joblib`)** (`data/processed/level1_baseline.joblib` by default) point to valid local artifacts.
4. Click **Process & Load Workspace**.

**Security & Privacy Guarantees:**
- Remote URLs (`http://`, `https://`, `s3://`, etc.) are explicitly rejected.
- Uploaded bytes are written only to an auto-cleaned temporary directory for Polars parsing, immediately deleted, and never persisted to shared disk caches or sent to external services.
- Processed uploaded workspaces reside strictly inside the active browser session (`st.session_state`).

---

## 4. Required Input Schemas & Artifacts

### Feedback Dataset (`.csv`, `.parquet`, `.jsonl`, `.ndjson`)
- **Required columns:**
  - `source_channel`: one of `online_review`, `app_rating`, `staff_whatsapp`, `call_transcript` (plus configured ingestion aliases).
  - `store_id`: string matching an entry in `store_master`. Unknown stores fail cleanly with `ValueError`.
  - `timestamp`: ISO-8601 datetime or timestamp column.
  - `raw_text`: raw customer/staff message text (preserved byte-for-byte).
- **Optional columns (recommended for exact deduplication provenance):**
  - `record_id`, `source_record_id`, `rating` (`0.0–5.0`), `reporter_id`, `message_id`, `ingestion_provenance`, `copy_provenance_id`, `provenance_tag`.
  - If optional columns are omitted, the dashboard surfaces a non-blocking warning and applies conservative defaults (e.g., identical same-channel texts without IDs become `DUPLICATE_CANDIDATE`, never silently dropped).

### Store Master Dataset (`.csv`, `.parquet`, `.jsonl`, `.ndjson`)
- **Required columns:** `store_id`, `region`, `store_size` (`> 0.0`).
- **Optional columns:** `store_format`, `city_tier`, `exposure_weight`.

### Configuration & Model Artifacts
- **Configuration Directory (`configs/`):** must contain `taxonomy.yaml`, `department_routing.yaml`, `safety_lexicons.yaml`, `exposure.yaml`, `model.yaml`, `stats.yaml`, `eval.yaml`.
- **Trained Model Bundle (`.joblib`):** a `Level1ClassifierBundle` trained on operational labels (not sentiment labels). Generate one via `scripts/run_level1.py` or `train_level1_baseline()`. If the `.joblib` file is missing, the UI stops cleanly and displays the exact missing path without fabricating predictions.

---

## 5. Dashboard Sections & Controls

1. **Regional Overview:** High-level KPIs, 5-team escalation chart, exposure-normalized top emerging issues, pre-horizon baseline deviance & Pearson dispersion status (`PASS_CONDITIONAL_POISSON` / `WARNING_ELEVATED_DISPERSION` / `FAILED_OVERDISPERSION_ASSUMPTION` / `INSUFFICIENT_HISTORY`), and Week-over-Week comparisons (shown **only** when two comparable non-empty 7-day periods exist).
2. **Weekly Action Brief:** Operational priority feed distinguishing **Policy Guardrail (`vol=1`, `UNVERIFIED`)**, **`HIGH` Statistical Escalations (`q_BY <= 0.05`, validated `5%` BY FDR tier)**, **`MEDIUM` Statistical Screening (`0.05 < q_BY <= 0.15`, permissive `15%` screening — NOT `5%` FDR controlled)**, and passive **Watchlist** items, showing grounded SLA targets, confidence/corroboration scores, and CSV export.
3. **Team Work Queues:** Dedicated queues for `Store Ops`, `Supply Chain`, `Merchandising`, `Digital`, and `HR`. Any category missing a valid team in `department_routing.yaml` surfaces in an explicit red-flagged **`UNASSIGNED (Routing Config Problem)`** alert and tab rather than silently routing into an arbitrary team.
4. **Safety & Policy Review Centre:** Prominent triage panel highlighting `physical_safety`, `allergens`, `hygiene`, and `staff_misconduct` flags at `volume >= 1`. Automated flags are always labeled **`UNVERIFIED`** until human review confirms them.
5. **Issue Investigation & Evidence Drill-Down:** Full source-level inspection showing `raw_text`, `norm_text`, channel, classifier probabilities, `dedup_status` (explicitly warning when `DUPLICATE_CANDIDATE` cannot be counted as confirmed independent corroboration), statistical p/q values, and routing SLA.
6. **Store & Issue Trends:** Store comparisons normalized by exposure weight (`w_s` derived from `store_size`), daily emerging issue timelines, and complete store x category anomaly test statistics (`q_BY`, `CUSUM M`, burst p-value).
7. **Regional PDF Export:** Select a **Region** and **Reporting Period End Date**, preview the Top 5 table, and download the 1-page landscape brief produced directly by `build_regional_summary()` and `export_regional_brief_pdf()`.

**Global Sidebar Filters:** `Date Window`, `Region`, `Store`, `Owning Team`, `Issue Category`, `Disposition`, `Channel`, and `Search Text / Store / Record ID` slice all downstream KPIs, charts, queues, and evidence consistently without mutating underlying pipeline state.

---

## 6. Troubleshooting

| Issue | Resolution |
|---|---|
| `ModuleNotFoundError: No module named 'streamlit'` | Install Streamlit in `.venv`: `.venv/bin/pip install "streamlit>=1.35.0"`. |
| `Model artifact not found at data/processed/level1_baseline.joblib` | Train and save a bundle first (`python scripts/run_level1.py --mode dev-fixture` for dev testing, or train on labelled Round 2 data) and verify the sidebar path. |
| `Feedback records reference store_id(s) missing from store_master` | Add missing store rows to `store_master` or remove orphan rows before loading. |
| `Model issue_head predicts category(ies) missing from configured taxonomy` | Ensure the loaded `.joblib` model matches the active `configs/taxonomy.yaml` issue category IDs. |
| `UNASSIGNED (Routing Config Problem)` banner/tab appears | Map every `taxonomy.yaml` issue category to one of the 5 teams inside `configs/department_routing.yaml`. |
| `Week-over-week comparison unavailable` message | Widen the sidebar **Date Window** to span at least 10+ days with records in both 7-day periods. |
