# Round 2 RT-05 Data Readiness, Annotation & Evaluation Preparation Guide

> **Legacy document (pre-R5).** This describes the Feedback Engine as it was before the RT-05
> organiser data was released: synthetic demonstration data and an older schema. Statements about
> data or labels not yet released, "NOT EVALUATED" results, test counts and branch state are out of
> date. For the RT-05 submission, see the [root README](../../../README.md) and the
> [project report](../r5/PROJECT_REPORT.md).

This document defines the non-destructive ingestion audit, dual-annotator workflow, leakage-free splitting protocol, and provenance/licensing rules built for **ZENITH'26 RT-05** (`Feedback_engine`).

> **Current Status:** Organiser Round 2 datasets, final ~30-class taxonomy, and human-reviewed RT-05 ground truth have **not yet been supplied**. No real RT-05 data has been validated or claimed here.

---

## 1. Expected Organiser Data Format & Accepted Files

### Accepted File Types
All feedback, `store_master`, and annotation commands read:
- **`.csv`** (parsed with `try_parse_dates=False` so timestamps are strictly verified before coercion)
- **`.parquet`**
- **`.jsonl` / `.ndjson`**

### Feedback Dataset Contract (`RawRecord`)
Based strictly on `src/feedback_engine/contracts/schemas.py` and `src/feedback_engine/ingestion/readiness.py`:
- **Required fields:**
  - `source_channel`: canonical values `online_review`, `app_rating`, `staff_whatsapp`, `call_transcript` (aliases such as `WhatsApp`, `review`, `in_app`, `call_centre`, `staff_note`, `ticket_transcript` are recovered and logged cleanly).
  - `store_id`: non-empty string matching an entry in `store_master`.
  - `timestamp`: ISO-8601 datetime (`YYYY-MM-DDTHH:MM:SS`, `Z`, or `YYYY-MM-DD HH:MM:SS`; timezone-aware inputs are normalized consistently to naive UTC without deleting source data).
  - `raw_text`: non-null string (preserved **byte-for-byte**; empty/whitespace strings raise warnings rather than silent removal).
- **Optional / Recommended fields:**
  - `record_id` (blank/absent generates deterministic `REC-...` hash cleanly; whitespace-only or duplicate explicit IDs fail validation), `source_record_id`, `rating` (`0.0–5.0`), `reporter_id`, `message_id`, `ingestion_provenance`, `copy_provenance_id`, `provenance_tag`, `language` / `detected_language`, `issue_type`.

### Store Master Contract (`StoreMasterRecord`)
- **Required fields:** `store_id` (unique), `region` (non-empty), `store_size` (`> 0.0`).
- **Optional fields:** `store_format`, `city_tier`, `exposure_weight` (`> 0.0`).

> **Assumptions Awaiting Organiser Confirmation:** Exact Round 2 filenames, column aliases if different from above, the final `~30`-class taxonomy IDs (`PLACEHOLDER_DEV_SCHEMA_REPLACE_ON_ROUND2` in `configs/taxonomy.yaml`), severity codes (`LOW`/`MEDIUM`/`HIGH` or numeric mapping in `severity_encoding`), and regional boundaries await organiser release.

---

## 2. Dataset Readiness Validation Command

Use [`scripts/validate_round2_data.py`](../../scripts/validate_round2_data.py) to inspect organiser files non-destructively (sensitive `raw_text` and PII identifiers are never echoed into validator logs):

```bash
.venv/bin/python scripts/validate_round2_data.py \
  --feedback-file path/to/round2_feedback.parquet \
  --store-master path/to/store_master.csv \
  --audit-splits \
  --json-out outputs/round2_readiness_report.json
```

The validator distinguishes:
1. **`rejected` findings:** missing required columns, unparseable timestamps, invalid channels, unknown `store_id`s, `rating` out of `[0, 5]`, duplicate `record_id`/`store_id`, null `raw_text`, unexpected taxonomy/sentiment categories, or mixed synthetic + real provenance.
2. **`recoverable` coercions:** channel alias coercion, ISO/`Z`/space timestamp parsing, deterministic `record_id` assignment when absent.
3. **`warning` signals:** whitespace-only `raw_text`, truncated inputs (`is_truncated`), missing `reporter_id`/`message_id` (triggers conservative `DUPLICATE_CANDIDATE` deduplication), zero-feedback stores, and concentration alerts (`>35%` single store or `>75%` single channel).

Pass `--allow-synthetic` **only** for isolated `SYNTHETIC_DEV_ONLY` / `SYNTHETIC_DEMO_ONLY` test runs.

---

## 3. Human Annotation & Adjudication Workflow

Implemented in `src/feedback_engine/annotation/workflow.py` and governed by [`data/annotations/README_ANNOTATION_HANDBOOK.md`](../../data/annotations/README_ANNOTATION_HANDBOOK.md):

- **Template Schema ([`annotation_template.csv`](../../data/annotations/annotation_template.csv)):**
  `record_id`, `source_channel`, `store_id`, `timestamp`, `raw_text`, `annotator_1_id`, `annotator_1_timestamp`, `annotator_1_issue`, `annotator_1_severity`, `annotator_1_actionable`, `annotator_1_policy_sensitive`, `annotator_2_id`, `annotator_2_timestamp`, `annotator_2_issue`, `annotator_2_severity`, `annotator_2_actionable`, `annotator_2_policy_sensitive`, `annotation_version`, `adjudicator_id`, `adjudication_timestamp`, `adjudication_status`, `adjudicator_issue`, `adjudicator_severity`, `adjudicator_actionable`, `adjudicator_policy_sensitive`, `adjudication_notes`, `needs_adjudication`, `provenance_tag`.
- **Step 1 — Export Eligible Records (PII-Minimized, No Overwrite):**
  ```bash
  .venv/bin/python scripts/validate_round2_data.py \
    --feedback-file path/to/round2_feedback.parquet \
    --store-master path/to/store_master.csv \
    --export-annotations-out data/annotations/batch_01_to_label.csv
  ```
  Exports only deduplication-eligible records (preserving stable `record_id`s, excluding `reporter_id`/`message_id`), and refuses to overwrite existing files (`FileExistsError`).
- **Step 2 — Import & Audit Dual Annotations:**
  ```bash
  .venv/bin/python scripts/validate_round2_data.py \
    --annotations-file data/annotations/batch_01_completed.csv \
    --json-out outputs/annotation_audit.json
  ```
  - Validates every taxonomy label against `configs/taxonomy.yaml` and rejects sentiment polarity labels (`positive`, `negative`, `neutral`, `pos`, `neg`, `neu`, `mixed`).
  - Rejects duplicate `record_id` submissions (`reject_duplicates=True`) and preserves every annotator disagreement explicitly (`adjudication_status = "PENDING_ADJUDICATION"`, `resolved_issue = None`).
  - Reports Cohen's kappa (`issue_type`, `severity`, `actionable`), per-label Jaccard agreement, confusion matrices, adjudication rate, and missing taxonomy classes.
  - High Cohen's kappa confirms consistency between annotators **only**—never proof of ground-truth correctness.
- **Step 3 — Produce Evaluation-Ready Dataset:**
  ```bash
  .venv/bin/python scripts/validate_round2_data.py \
    --feedback-file path/to/round2_feedback.parquet \
    --store-master path/to/store_master.csv \
    --annotations-file data/annotations/batch_01_adjudicated.csv \
    --prepare-eval-ready-out data/processed/rt05_eval_ready.parquet
  ```
  Blocked automatically if any unresolved disagreements (`unresolved_disagreement_count > 0`), incomplete annotations, duplicate IDs, missing timestamps, or synthetic/real provenance mixes remain.

---

## 4. Leakage-Safe Evaluation Split Preparation

`src/feedback_engine/evaluation/splits.py` provides:
- `build_leakage_free_splits(...)`: chronological train/val/test partitions combined with stratified 20% leave-store-out holdouts and canonical group anchoring (records linked by `copy_provenance_id`, `message_id`, `(source_record_id, ingestion_provenance)`, or `metadata["group_id"]`). Cross-store bridge copies connecting training stores and held-out stores are excluded cleanly (`excluded_cross_store_bridge_ids`) so neither group text nor store IDs leak across partitions.
- `split_chronological_calibration(...)`: splits earliest base training records from a disjoint chronological calibration tail (`10%–40%`, default `20%`).
- `audit_split_integrity(...)`: reports per-split min/max dates, store overlap, group overlap, calibration isolation, and per-split class support.

Once validated and split-checked, run candidate evaluation cleanly:
```bash
.venv/bin/python scripts/evaluate_model_candidates.py --mode evaluate \
  --annotations-file data/annotations/batch_01_adjudicated.csv \
  --feedback-file path/to/round2_feedback.parquet \
  --store-master path/to/store_master.csv \
  --json-out outputs/model_comparison_report.json
```

---

## 5. Licensing, Provenance & Synthetic Separation

Tracked in [`data/raw/DATASET_MANIFEST.yaml`](../../data/raw/DATASET_MANIFEST.yaml):
- Every dataset records `source_url`, `license`, `permitted_usage`, `data_collection_date`, `data_origin` (`real`, `public`, `public_synthetic`, `synthetic`), `human_annotated_rt05`, and explicit `eligibility` flags (`training`, `evaluation`, `robustness_only`).
- Public datasets (`HingCorpus`, `HingLID`, `MahaSent-MD`, `DravidianCodeMix`, `Bitext`, `Twitter Support`) are approved **strictly for text/normalisation robustness** and never substituted for RT-05 operational labels. `STAR-IL-Corpus` remains **QUARANTINED**.
- Raw third-party/organiser datasets are **never committed to Git** (enforced via `.gitignore`).
- Synthetic fixtures must carry `SYNTHETIC_DEV_ONLY` or `SYNTHETIC_DEMO_ONLY`. `validate_provenance_separation()` rejects mixing synthetic and real data and blocks synthetic data from entering non-synthetic evaluation reports.

---

## 6. Common Data Errors & Resolutions

| Error Code / Symptom | Cause | Resolution |
|---|---|---|
| `UNKNOWN_STORE_ID` | Feedback references store absent from `store_master` | Reconcile `store_master` store IDs before ingestion; do not silently drop store complaints |
| `INVALID_TIMESTAMP` | Non-ISO date format or null timestamp | Convert source timestamps to ISO-8601 before validation |
| `UNEXPECTED_TAXONOMY_CATEGORY` | Label not in `configs/taxonomy.yaml` | Update `configs/taxonomy.yaml` + `configs/department_routing.yaml` to Round 2 schema |
| `SENTIMENT_LABEL_AS_ISSUE` | Sentiment polarity (`positive`/`negative`/`neutral`) supplied in `issue_type` | Replace with true RT-05 operational annotation per `README_ANNOTATION_HANDBOOK.md` |
| `Mixed provenance violation` | `SYNTHETIC_*` records mixed with `ORGANISER_ROUND2` / `HUMAN_*` | Keep synthetic fixtures strictly separate from real datasets |
| `PENDING_ADJUDICATION` blocks eval export | Disagreement or missing annotator target left unresolved | Complete `adjudicator_*` columns before `prepare_evaluation_ready_annotations()` |

---

## 7. Remaining Organiser Dependencies
1. Actual Round 2 feedback corpus (`~40k` records across 4 channels).
2. Authoritative `store_master` metadata table.
3. Official Round 2 `~30`-class operational taxonomy and severity encoding rules.
4. Human-reviewed / adjudicated RT-05 labels (`issue_type`, `severity`, `actionable`).
5. Official `evaluate.py` script path configured in `configs/eval.yaml`.
