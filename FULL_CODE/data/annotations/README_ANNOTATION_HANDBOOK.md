# RT-05 Operational Annotation Handbook

## 1. Purpose
Public datasets (`HingCorpus`, `MahaSent`, `DravidianCodeMix`, `Bitext`, `Twitter Support`) do **not** contain the RT-05 operational taxonomy, severity scale, or actionability criteria. Sentiment polarity (`positive`, `negative`, `neutral`) and generic support intents must **never** be mapped directly into operational issue types or actionability.

Synthetic datasets (`SYNTHETIC_DEV_ONLY`, `SYNTHETIC_DEMO_ONLY`) must **never** be mixed with human-reviewed RT-05 labels or treated as ground truth.

This handbook governs human-reviewed labelling of RT-05 operational datasets once released by the organisers (or human-reviewed internal pilot samples).

## 2. Independent Annotation Targets & Metadata
For every exported record in `annotation_template.csv`, annotators record:

1. **`issue_type`**: Select the primary operational category from `configs/taxonomy.yaml` (updated to the organiser's ~30-class taxonomy in Round 2).
2. **`severity`** (`LOW`, `MEDIUM`, `HIGH`):
   - `HIGH`: Physical safety risk, allergen mislabelling, food/store hygiene contamination, staff misconduct, or severe equipment/cold-chain outage risking spoilage/health.
   - `MEDIUM`: Actionable store-ops, stockout, billing/POS, pricing, or app issue causing friction without immediate health/safety hazard.
   - `LOW`: Minor inconvenience, vague complaint, or praise with minimal impact.
3. **`actionable`** (`0` or `1`):
   - `1` (Actionable): Identifies a concrete, verifiable operational fault or asset/process failure a functional owner (`Store Ops`, `Supply Chain`, `Merchandising`, `Digital`, `HR`) can inspect or fix.
   - `0` (Non-actionable): Generic praise (*"good store"*), vague rants (*"worst experience"* with no specifics), or unactionable chatter.
4. **`policy_sensitive`** (`true` / `false` / blank): Flags records touching physical safety, allergens, hygiene/pest, or staff misconduct requiring mandatory policy triage awareness.
5. **Provenance & Audit Fields**:
   - `annotator_1_id`, `annotator_1_timestamp`, `annotator_2_id`, `annotator_2_timestamp`
   - `annotation_version` (e.g., `rt05-ann-v1`)
   - `adjudicator_id`, `adjudication_timestamp`, `adjudication_status` (`UNANNOTATED`, `AGREED`, `ADJUDICATED`, `PENDING_ADJUDICATION`, `INCOMPLETE`)
   - `provenance_tag` (e.g., `HUMAN_ADJUDICATED_RT05`, never synthetic for real eval)

> **Important:** Severity and actionability are independent! A report can be `HIGH` severity yet unverified (safety allegation) or `LOW` severity yet `actionable=1` (minor broken signage).

## 3. Export, Dual-Review & Adjudication Workflow
1. Export eligible records without PII (`reporter_id`, `message_id` stripped) using `export_records_for_annotation()` or `scripts/validate_round2_data.py --export-annotations-out ...`. Original source files and prior annotation batches are never overwritten.
2. Annotator 1 and Annotator 2 label each record independently without seeing each other's tags (`annotator_1_*` and `annotator_2_*` columns).
3. `load_annotation_batch_with_report()` preserves all disagreements explicitly (`needs_adjudication = true`, `adjudication_status = "PENDING_ADJUDICATION"`) rather than silently choosing one annotator, and rejects duplicate `record_id` submissions and sentiment terms.
4. High Cohen's kappa measures annotator consistency only—**never** treat high agreement as proof of ground-truth correctness.
5. A senior adjudicator resolves flagged rows in `adjudicator_*` columns with `adjudication_notes` before calling `prepare_evaluation_ready_annotations()`.
