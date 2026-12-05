# RT-05 Operational Annotation Handbook

## 1. Purpose
Public datasets (HingCorpus, MahaSent, DravidianCodeMix, Bitext, Twitter Support) do **not** contain the RT-05 operational taxonomy, severity scale, or actionability criteria. Sentiment polarity (`positive`, `negative`, `neutral`) must **never** be mapped directly into operational issue types or actionability.

This handbook governs human-reviewed labelling of RT-05 operational datasets once released by the organisers (or internal development pilot samples).

## 2. Three Independent Annotation Targets

For every feedback item, annotators provide **three separate labels**:

1. **`issue_type`**: Select the primary operational category from `configs/taxonomy.yaml` (updated to the organiser's ~30-class taxonomy in Round 2).
2. **`severity`** (`LOW`, `MEDIUM`, `HIGH`):
   - `HIGH`: Physical safety risk, allergen mislabelling, food/store hygiene contamination, staff misconduct, or severe equipment/cold-chain outage risking spoilage/health.
   - `MEDIUM`: Actionable store-ops, stockout, billing/POS, pricing, or app issue causing friction without immediate health/safety hazard.
   - `LOW`: Minor inconvenience, vague complaint, or praise with minimal impact.
3. **`actionable`** (`0` or `1`):
   - `1` (Actionable): Identifies a concrete, verifiable operational fault or asset/process failure a functional owner (`Store Ops`, `Supply Chain`, `Merchandising`, `Digital`, `HR`) can inspect or fix.
   - `0` (Non-actionable): Generic praise (*"good store"*), vague rants (*"worst experience"* with no specifics), or unactionable chatter.

> **Important:** Severity and actionability are independent! A report can be `HIGH` severity yet unverified (safety allegation) or `LOW` severity yet `actionable=1` (minor broken signage).

## 3. Dual-Review & Adjudication Workflow
1. Annotator 1 and Annotator 2 label each record independently without seeing each other's tags (`annotator_1_*` and `annotator_2_*` columns in `annotation_template.csv`).
2. Any record where `annotator_1_issue != annotator_2_issue`, `annotator_1_severity != annotator_2_severity`, or `annotator_1_actionable != annotator_2_actionable` is flagged `needs_adjudication = true`.
3. A senior adjudicator resolves flagged rows in `adjudicator_*` columns with `adjudication_notes`.
4. Never fabricate fake ground-truth rows to simulate training data.
