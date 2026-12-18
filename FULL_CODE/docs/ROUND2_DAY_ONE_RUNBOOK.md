# Feedback Engine — Round 2 Day-1 Organiser Integration Runbook

> **Legacy document (pre-R5).** This describes the Feedback Engine as it was before the RT-05
> organiser data was released: synthetic demonstration data and an older schema. Statements about
> data or labels not yet released, "NOT EVALUATED" results, test counts and branch state are out of
> date. For the RT-05 submission, see the [root README](../../README.md) and the
> [project report](r5/PROJECT_REPORT.md).

> **Status at publication**: The official RT-05 40,000-record dataset, authoritative store master, final issue taxonomy, human-reviewed ground-truth labels, and official `evaluate.py` evaluation script remain **unreleased** (`NOT EVALUATED — NO VALID RT-05 LABELS`).  
> Do **not** fabricate substitute data, invent organiser schemas or metric scores, or commit external/real feedback files to Git.

---

## Governance & Repository Boundaries

- Intake manifest template: [`data/round2/ROUND2_INTAKE_TEMPLATE.yaml`](../data/round2/ROUND2_INTAKE_TEMPLATE.yaml)
- Preflight orchestrator: [`scripts/round2_preflight.py`](../scripts/round2_preflight.py)
- Readiness CLI: [`scripts/validate_round2_data.py`](../scripts/validate_round2_data.py)
- Pipeline CLI: [`scripts/run_level1.py`](../scripts/run_level1.py)
- Model comparison CLI: [`scripts/evaluate_model_candidates.py`](../scripts/evaluate_model_candidates.py)
- Official evaluator boundary: [`src/feedback_engine/evaluation/official_harness.py`](../src/feedback_engine/evaluation/official_harness.py)

`.gitignore` blocks `data/raw/*`, `data/interim/*`, `data/processed/*`, `data/round2/*` (except `data/round2/ROUND2_INTAKE_TEMPLATE.yaml`), and `outputs/*` (except `outputs/demo/`), preventing real organiser drops from entering version control.

---

## Step 1 — Quarantine Release Drop & Update Intake Manifest

1. Save unmodified organiser deliverables outside Git or inside the ignored local `data/round2/` directory with read-only permissions (`chmod -R a-w <quarantine_dir>`).
2. Copy [`data/round2/ROUND2_INTAKE_TEMPLATE.yaml`](../data/round2/ROUND2_INTAKE_TEMPLATE.yaml) to `data/round2/intake_manifest.yaml` (ignored by Git).
3. Populate `release_metadata`:
   - `dataset_release_version`
   - `received_date_utc`
   - `source_checksum_sha256`
   - `licensing_and_usage_instructions`
4. Update each of the 8 artefact slots (`feedback_dataset`, `store_master`, `issue_taxonomy`, `department_ownership_mapping`, `exposure_footfall_or_transactions`, `human_reviewed_annotations`, `official_evaluation_script`, `data_dictionary`) through the tracked lifecycle:
   `Missing` -> `Received` -> `Validated` -> `Integrated` -> `Evaluated`.
5. Baseline preflight smoke check before organiser files arrive (returns exit code `2` with `INCOMPLETE_AWAITING_ORGANISER_ARTIFACTS` and never fabricates data):

```bash
.venv/bin/python scripts/round2_preflight.py
```

---

## Step 2 — Reconcile Schema Mapping, Channels & Extra Columns

1. Inspect the organiser data dictionary and raw CSV/Parquet headers (`read_tabular_file` uses Polars with `infer_schema_length=None` so late float/mixed columns do not fail mid-file, and preserves `raw_text` whitespace and Unicode verbatim).
2. In `configs/eval.yaml`, add optional mappings when organiser headers or channel names differ from the canonical contract:
   - `schema_mapping.feedback`: map raw column -> canonical field (`record_id`, `source_record_id`, `source_channel`, `store_id`, `timestamp`, `raw_text`, `rating`, `reporter_id`, `message_id`).
   - `schema_mapping.store_master`: map raw column -> canonical field (`store_id`, `region`, `store_size`, `transaction_count`, `footfall_count`, `exposure_weight`, `store_format`, `city_tier`).
   - `channel_aliases`: map raw channel strings to canonical channels (`online_review`, `app_rating`, `staff_whatsapp`, `call_transcript`).
3. Run data readiness validation (without `--allow-synthetic` on real organiser data so any `SYNTHETIC_DEV_ONLY` / `SYNTHETIC_DEMO_ONLY` contamination fails closed):

```bash
.venv/bin/python scripts/validate_round2_data.py \
  --config-dir configs \
  --feedback-file <PATH_TO_FEEDBACK> \
  --store-master <PATH_TO_STORES> \
  --audit-splits \
  --json-out outputs/round2_data_readiness.json
```

4. Audit `findings_sample` in the JSON report:
   - Any `UNKNOWN_STORE_ID`, missing required columns, unparseable timestamps, or `SYNTHETIC_*` tags block readiness (`NOT_READY`).
   - Review `UNMAPPED_EXTRA_COLUMNS` warnings to confirm no important organiser column was accidentally left unmapped.

---

## Step 3 — Replace Issue Taxonomy & Department Ownership

1. Update `configs/taxonomy.yaml`:
   - Replace placeholder `issue_types` with the official RT-05 categories (`id`, `description`, `default_severity_prior`).
   - Update `schema_status` and `taxonomy_version` to reflect the official release version.
   - Verify `severity_levels` (`LOW`, `MEDIUM`, `HIGH`) and `actionable_labels` match organiser definitions.
2. Update `configs/department_routing.yaml`:
   - Confirm every department listed in `owning_functions`.
   - Map **every** active `id` in `configs/taxonomy.yaml` under `issue_to_owner`.
   - Verify `policy_domain_routing` (`physical_safety`, `allergens`, `hygiene`, `staff_misconduct`) assigns the required policy owners.
3. Verify zero taxonomy/routing drift and check preflight:

```bash
.venv/bin/python scripts/round2_preflight.py \
  --manifest data/round2/intake_manifest.yaml \
  --config-dir configs \
  --feedback-file <PATH_TO_FEEDBACK> \
  --store-master <PATH_TO_STORES> \
  --json-out outputs/round2_preflight.json
```

- Preflight exits `0` (`READY_FOR_INGESTION_AND_BASELINE_SCORING`) only when routing covers 100% of taxonomy classes, dataset validation reports `READY_FOR_PIPELINE`, split audits confirm zero leakage, and protected input SHA-256 digests remain unchanged.
- If a legacy model bundle (`--model-artifact`) predicts classes missing from the new taxonomy (or misses new taxonomy classes), preflight fails closed with exit `2` and `FAILED_VALIDATION`.

---

## Step 4 — Configure Exposure Measure (Never Mix Incomparable Units)

1. Determine which store denominator the organiser provided in `store_master` (`transaction_count`, `footfall_count`, `exposure_weight`, or size proxy `store_size`).
2. Update `configs/exposure.yaml`:
   - Set `exposure_field` to the single authoritative measure (`"transaction_count"`, `"footfall_count"`, `"exposure_weight"`, or fallback `"store_size"`).
   - Set `exposure_units` and `is_proxy` (`false` when actual customer footfall/transactions are supplied; `true` when using `store_size`).
3. Do **not** mix `transaction_count` for some stores with `store_size` or partial `exposure_weight` for others: `resolve_exposure_weights_with_provenance` rejects incomplete configured columns with an explicit `ValueError`, and `exposure_provenance` records the exact variable, units, and proxy flag into pipeline/dashboard artifacts.

---

## Step 5 — Execute Dual Human Annotation & Adjudication (If Unlabelled Batch Requires Internal Eval)

1. Export deduplicated, PII-stripped records using:

```bash
.venv/bin/python scripts/validate_round2_data.py \
  --config-dir configs \
  --feedback-file <PATH_TO_FEEDBACK> \
  --store-master <PATH_TO_STORES> \
  --export-annotations-out data/annotations/round2_batch.csv
```

2. Collect independent dual annotations (`annotator_1_*`, `annotator_2_*`) strictly within the active `configs/taxonomy.yaml` `issue_types` (never sentiment labels) following [`data/annotations/README_ANNOTATION_HANDBOOK.md`](../data/annotations/README_ANNOTATION_HANDBOOK.md).
3. Resolve all disagreements via adjudicator fields (`adjudicator_id`, `adjudication_timestamp`, `adjudicator_issue`, `adjudicator_severity`, `adjudicator_actionable`).
4. Gate and produce the evaluation-ready file (blocks automatically if any unresolved disagreements remain or if `SYNTHETIC_*` tags appear):

```bash
.venv/bin/python scripts/validate_round2_data.py \
  --config-dir configs \
  --feedback-file <PATH_TO_FEEDBACK> \
  --store-master <PATH_TO_STORES> \
  --annotations-file <COMPLETED_ANN_CSV> \
  --prepare-eval-ready-out data/annotations/round2_eval_ready.csv \
  --audit-splits
```

---

## Step 6 — Leakage-Free Evaluation, Retraining & Level 1 Cutover

1. Inspect `audit_split_integrity` output from Step 2 / preflight:
   - `zero_group_leakage == true` (dedup groups isolated)
   - `zero_store_leakage == true` (leave-store-out isolation intact; cross-store bridges excluded)
   - `disjoint_from_base_train == true` and `disjoint_from_val_and_test == true` for chronological calibration
2. Retrain Level 1 TF-IDF + logistic regression / sigmoid calibration bundle against the updated taxonomy, and run model comparison against Level 2 MuRIL on real validated RT-05 splits:

```bash
.venv/bin/python scripts/evaluate_model_candidates.py \
  --mode evaluate \
  --config-dir configs \
  --feedback-file <PATH_TO_FEEDBACK> \
  --store-master <PATH_TO_STORES> \
  --annotations-file data/annotations/round2_eval_ready.csv \
  --json-out outputs/round2_model_eval.json
```

3. Run the end-to-end scoring, policy guardrail, statistical detector, and regional brief pipeline:

```bash
.venv/bin/python scripts/run_level1.py \
  --mode dataset \
  --config-dir configs \
  --feedback-file <PATH_TO_FEEDBACK> \
  --store-master <PATH_TO_STORES> \
  --model-artifact <RETRAINED_BUNDLE_JOBLIB> \
  --output-dir outputs/round2
```

---

## Step 7 — Integrate & Execute Official `evaluate.py` Unmodified

1. Inspect the organiser's official `evaluate.py` script for expected prediction file columns/format (`.csv` or `.parquet`), ID column names (`record_id`, `source_record_id`, optional metadata ID), and metric outputs.
2. Configure `configs/eval.yaml` -> `official_evaluator.evaluate_py_path: "<PATH_TO_OFFICIAL_EVALUATE_PY>"`.
3. Re-run preflight including `--evaluate-py` and `--annotations-file` to confirm `READY_FOR_FULL_EVALUATION` (exit `0`).
4. Generate predictions using `export_predictions_for_official_evaluator` (enforces 1:1 count and ID match with `raw_records`, validates every `pred_issue` against active `configs/taxonomy.yaml`, and verifies pre/post SHA-256 invariance of protected inputs).
5. Execute `evaluate.py` strictly through `run_official_evaluator`:
   - Does not patch, wrap, or alter `evaluate.py`.
   - Raises `RuntimeError` if any protected input/label file SHA-256 digest changes during execution.
   - Archives verbatim `command`, `returncode`, `protected_inputs_sha256`, `stdout`, and `stderr` to JSON log.

---

## Step 8 — Real-Data Safety & Statistical Sanity Checks

Once scored on the 40k organiser release, re-verify both engines before operational sign-off:

1. **Policy Guardrail v2**:
   - Run challenge regression check: `.venv/bin/python scripts/run_policy_challenge.py --all-suites`
   - Manually audit a stratified sample of real-data `policy_alerts` (especially Hindi/Devanagari, Hinglish, Tamil, clause-wide negation boundaries, and customer-wait/staff-misconduct disambiguation) before any rule or lexicon update in `configs/safety_lexicons.yaml`.
2. **Statistical Engine (Frozen Level 1 Architecture)**:
   - Re-inspect empirical store × category zero-inflation and Negative Binomial overdispersion residuals (`baseline_validation` in pipeline output) across the full store fleet and active class count (~30 classes -> larger `S × K` BY multiplicity penalty).
   - Confirm reporting horizon (`stats.yaml -> multiple_testing.fixed_horizon_days`), cold-start `min_history_days` (`exposure.yaml`), and `min_independent_actionable_reports` behave sensibly under observed real volume without tuning `fdr_alpha: 0.05` post-hoc to chase detection counts.

---

## Day-1 Release Acceptance Criteria

All of the following must hold before presenting Round 2 evaluation results:

- [ ] `scripts/round2_preflight.py` exits `0` with `READY_FOR_FULL_EVALUATION` and `inputs_preserved_read_only == true`.
  (Prior to real organiser handoff, `.venv/bin/python scripts/rehearse_round2_cutover.py` verifies config-only mock 28-class schema replacement and fail-closed probes in an isolated temporary workspace without touching organiser artifacts.)
- [ ] `UNMAPPED_EXTRA_COLUMNS` and store/channel audits reviewed with zero unexplained drops.
- [ ] `configs/taxonomy.yaml` and `configs/department_routing.yaml` 100% aligned; saved model classes match active taxonomy 1:1.
- [ ] Single authoritative exposure measure configured in `configs/exposure.yaml`; `exposure_provenance` verified with zero cross-store unit mixing.
- [ ] Zero unresolved annotation disagreements (`unresolved_disagreement_count == 0`) and zero `SYNTHETIC_*` contamination.
- [ ] Zero split group/store/calibration leakage in `audit_split_integrity`.
- [ ] Official `evaluate.py` executed unmodified with verified SHA-256 immutability and verbatim log archived; manifest updated to `Evaluated`.
- [ ] Real-data safety guardrail sample audit and frozen statistical overdispersion/escalation sanity checks signed off.

---

## Explicit Organiser Assumptions Awaiting Confirmation

1. Exact feedback and store master filenames, encodings, and column headers (including ID primary key name required by `evaluate.py`).
2. Official issue category count, hierarchy (if any), and whether an official `department_routing` table is supplied or remains operator-defined.
3. Granularity and availability of `transaction_count` / `footfall_count` (static store-level vs time-varying daily series).
4. Reporting horizon (`fixed_horizon_days`) expected for organiser operational review (`7`, `14`, or `28` days).
5. Official evaluation split structure (held-out time window, held-out stores, or hidden CLI-graded test partition) and exact signature of `evaluate.py`.
6. Licensing, PII redaction rules, and local retention limits for raw RT-05 text.
