# Organiser Round 2 Data Integration Checklist (`RT-05`)

> **Legacy document (pre-R5).** This describes the Feedback Engine as it was before the RT-05
> organiser data was released: synthetic demonstration data and an older schema. Statements about
> data or labels not yet released, "NOT EVALUATED" results, test counts and branch state are out of
> date. For the RT-05 submission, see the [root README](../../README.md) and the
> [project report](r5/PROJECT_REPORT.md).

This checklist maps every external artifact expected when the Round 2 dataset, store master, taxonomy, annotations, and evaluation script are released, verifying how to plug them into **Feedback Engine** via configuration and validated ingestion without rewriting frozen Level 1 pipeline math.

---

## 1. Compatibility Matrix (What Can Be Supplied Externally vs YAML Config)

| Organiser Round 2 Input | Target Destination / Config | Code Edits Required? | Verification Command |
|---|---|---|---|
| **40,000-record Feedback Dataset** (`.parquet`, `.csv`, `.jsonl`/`.ndjson`, up to 100k rows default) | Path passed to `scripts/validate_round2_data.py --feedback-file ...` or Streamlit Local Mode | **None** | `python scripts/validate_round2_data.py --feedback-file <path> --store-master <path>` |
| **Authoritative Store Master** (any `S` stores, regions, `store_size` / footfall proxy, optional `exposure_weight`) | Path passed to `--store-master ...` | **None** | `validate_round2_dataset()` checks unique `store_id`, `store_size > 0`, optional `exposure_weight`, blank optional columns |
| **Column Name Differences** (e.g. `review_text` -> `raw_text`, `created_at` -> `timestamp`, `store_code` -> `store_id`) | Optional `schema_mapping:` block in `configs/eval.yaml` (`feedback` and `store_master` maps) | **None** | Confirmed via `feedback_applied_column_aliases` / `store_applied_column_aliases` in validation JSON |
| **Channel String Aliases** (e.g. `WhatsApp`, `Call Center`, `mobile_app`, `web_review`, `phone_transcript`, or novel custom names) | Built-in `CHANNEL_ALIASES` + optional `channel_aliases:` mapping in `configs/eval.yaml` | **None** | Emits `COERCED_CHANNEL_ALIAS` recoverable finding in readiness audit |
| **Official ~30-Category Taxonomy & Severity Codes** | `configs/taxonomy.yaml` (`issue_types`, `severity_encoding`, `taxonomy_version`, `schema_status`) | **None** | Stage 5 hypothesis family scales automatically to `S × K` (`30` classes tested up to `1,200` hypotheses) |
| **Official 5-Team Ownership & Policy-Domain Routing** | `configs/department_routing.yaml` (`issue_to_owner`, `policy_domain_routing`, `sla_by_disposition`) | **None** | `validate_routing_configuration()` surfaces unmapped categories/domains explicitly (`RoutingConfigurationError` / `UNASSIGNED` alert) |
| **Official Safety Lexicons & Native Script Terms** | `configs/safety_lexicons.yaml` (`categories`, `quoted_or_denial_cues`, `negation_cues`) | **None** | Test via `scripts/run_policy_challenge.py` before deployment |
| **True Exposure Denominator (`exposure_weight` vs `store_size`)** | Supply positive `exposure_weight` column directly in `store_master` (or alias raw metric into `store_size`) and update `configs/exposure.yaml` (`is_proxy: false`, `exposure_units`) | **None** | `compute_store_exposure_weights()` uses `s.exposure_weight` verbatim when provided, else `store_size / mean(store_size)` |
| **Dual-Reviewed Human Annotations** | `data/annotations/*.csv` or `.parquet` (`provenance_tag` real, not `SYNTHETIC_*`) | **None** | `scripts/validate_round2_data.py --annotations-file ... --prepare-eval-ready-out ... --audit-splits` |
| **Official Organiser Evaluation Labels / Script (`evaluate.py`)** | `configs/eval.yaml` (`official_evaluator.evaluate_py_path`) & `scripts/evaluate_model_candidates.py --mode evaluate` | Integrate adapter wrapper if CLI differs | Strictly rejects `SYNTHETIC_*` / `SENTIMENT_*` provenance via `validate_provenance_separation()` |

---

## 2. Step-by-Step Ingestion & Cutover Procedure When Round 2 Opens

1. **Preflight & Schema Check (Non-Destructive):**
   - Place external read-only organiser files outside `outputs/` or under a local `data/raw/` workspace directory (already gitignored).
   - If column headers differ from canonical names (`record_id`, `source_channel`, `store_id`, `timestamp`, `raw_text`, `region`, `store_size`), add a `schema_mapping:` dictionary to `configs/eval.yaml` rather than renaming the source file:
     ```yaml
     schema_mapping:
       feedback:
         channel: source_channel
         store_code: store_id
         created_at: timestamp
         review_text: raw_text
       store_master:
         store_code: store_id
         daily_transactions: store_size
     ```
2. **Replace Placeholder Taxonomy & Ownership Mappings:**
   - Replace `configs/taxonomy.yaml` placeholder `issue_types` with the official category IDs, descriptions, `default_severity_prior`, and `severity_encoding`, updating `schema_status` and `taxonomy_version`.
   - Map every new category ID to one of `Store Ops`, `Supply Chain`, `Merchandising`, `Digital`, `HR` in `configs/department_routing.yaml`, plus confirm `policy_domain_routing` (`physical_safety`, `allergens`, `hygiene`, `staff_misconduct`) and approved SLA strings in `sla_by_disposition`.
3. **Run Dataset Readiness & Quality Audit:**
   ```bash
   .venv/bin/python scripts/validate_round2_data.py \
     --feedback-file <FEEDBACK_FILE> \
     --store-master <STORE_MASTER_FILE> \
     --audit-splits \
     --json-out outputs/round2_readiness_audit.json
   ```
   Confirm `readiness_status == "READY_FOR_PIPELINE"`, `provenance.contains_synthetic == false`, `rejected_feedback_rows == 0`, check `feedback_extra_columns` / `store_extra_columns`, inspect `zero_feedback_stores`, `missing_field_percentages`, `concentration_alerts`, and verify `split_audit.group_overlap.zero_group_leakage == true` & `split_audit.store_overlap.zero_store_leakage == true`.
4. **Export PII-Free Annotation Pilot Batch & Run Dual Adjudication:**
   ```bash
   .venv/bin/python scripts/validate_round2_data.py \
     --feedback-file <FEEDBACK_FILE> \
     --store-master <STORE_MASTER_FILE> \
     --export-annotations-out outputs/annotations_batch1.csv
   ```
   Complete independent `annotator_1_*` / `annotator_2_*` labelling and adjudicate disagreements in `adjudicator_*`, then verify:
   ```bash
   .venv/bin/python scripts/validate_round2_data.py \
     --feedback-file <FEEDBACK_FILE> \
     --store-master <STORE_MASTER_FILE> \
     --annotations-file <ADJUDICATED_CSV> \
     --prepare-eval-ready-out outputs/eval_ready_rt05.parquet \
     --audit-splits
   ```
5. **Run Real Model Comparison & Retrain Level 1 (or Opt-In Level 2 If Warranted):**
   ```bash
   .venv/bin/python scripts/evaluate_model_candidates.py \
     --mode evaluate \
     --annotations-file <ADJUDICATED_CSV> \
     --feedback-file <FEEDBACK_FILE> \
     --store-master <STORE_MASTER_FILE>
   ```
6. **Review Operational Limits Checked During Readiness Audit:**
   - **Row/Size Guardrails:** Default limits in `src/feedback_engine/security.py` allow up to `100,000` rows (`DEFAULT_MAX_ROWS`) and `50 MiB` (`DEFAULT_MAX_UPLOAD_BYTES`) per input file — sufficient for `40,000` records, and explicitly raised with clear error if exceeded rather than silently truncating rows.
   - **CSV Schema Inference:** `infer_schema_length=None` in `readiness.py` prevents Polars type errors when optional columns (e.g., `rating`, `copy_provenance_id`) remain null beyond row 1,000.
   - **Timestamps:** Supports naive ISO, `Z`, positive/negative UTC offsets (`+05:30`, `-05:00`), space-separated ISO, and unambiguous `YYYY/MM/DD[ HH:MM[:SS]]` converted cleanly to naive UTC. Ambiguous `DD/MM` vs `MM/DD` strings are rejected explicitly (`INVALID_TIMESTAMP`).
   - **Optional Fields:** Missing `record_id` is deterministically hash-synthesized; missing `reporter_id`/`message_id` logs `MISSING_REPORTER_AND_MESSAGE_ID` warning and falls back conservatively to `DUPLICATE_CANDIDATE` rather than dropping complaints; blank/null `store_format` or `city_tier` defaults safely to `"standard"` / `"tier_2"`.
