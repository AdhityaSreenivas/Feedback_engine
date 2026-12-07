# Independent Guardrail Validation — Two-Reviewer Blinded Packet Instructions

> **Validation Status:** `BLOCKED_PENDING_HUMAN_REVIEW`
> **Strict Blinding Guarantee:** Reviewers 1 and 2 receive **only** their independently shuffled CSV (`reviewer_1_blinded.csv` or `reviewer_2_blinded.csv`), which strips all `case_id` domain codes (`PS`/`AL`/`HY`/`SM`), strips `policy_domain_candidate`, excludes all guardrail outputs and matched spans, and randomizes item ordering.

---

## 1. Workflow Overview

1. **Reviewer 1 (Safety / Ops SME & Indic Reviewer Pass 1):** Complete `reviewer_1_blinded.csv` independently without consulting Reviewer 2 or any scripts/model files.
2. **Reviewer 2 (Independent Pass 2):** Complete `reviewer_2_blinded.csv` independently using your own human ID (`reviewer_id`) and UTC timestamps.
3. **Adjudicator Pass (After Both Submissions Are Locked):** Use `adjudicator_case_key.csv` (restricted strictly to post-review consolidation) and run:
   ```bash
   .venv/bin/python scripts/evaluate_policy_guardrail_human_review.py \
     --reviewer1-csv data/annotations/qg1_reviewer_packet/reviewer_1_blinded.csv \
     --reviewer2-csv data/annotations/qg1_reviewer_packet/reviewer_2_blinded.csv \
     --key-csv data/annotations/qg1_reviewer_packet/adjudicator_case_key.csv \
     --merged-adjudication-out data/annotations/qg1_reviewer_packet/adjudicated_submissions.csv
   ```
4. **Resolve Disagreements & Evaluate Guardrail Against Human Ground Truth:** Fill `final_*` columns and set `adjudication_status = ADJUDICATED` for any disagreements, then run the reproducible evaluation command against `--adjudication-csv`.

---

## 2. Policy Domain Definitions (`reviewer_expected_policy_domain`)

Every row (`128` total) must assign `reviewer_expected_trigger` (`TRUE` or `FALSE`) and `reviewer_expected_policy_domain`:

| Allowed Value | Warrants `vol = 1` Safety Escalation? | Definition & Inclusion Criteria | Explicit Exclusions (`FALSE` / `NONE`) |
|---|---|---|---|
| **`physical_safety`** | `TRUE` | Exposed/live wires, electrical shock, sparking equipment, shattered glass on sales floor, gas/LPG leaks, falling ceiling/racks, oily/slippery falls, physical shopper injury | Price shock (*"sticker shock"*), *"wire transfer"*, sparkling beverages, clean electrical inspection confirmation |
| **`allergens`** | `TRUE` | Undeclared nuts/egg/dairy/gluten/shellfish, missing allergen labels, veg/non-veg adulteration claims, allergic reaction/hives/throat swelling | Normal packaged nut/sesame grocery purchases with zero label/reaction defect; neutral policy chart praise |
| **`hygiene`** | `TRUE` | Cockroaches, rats/mice, maggots, worms, mold/fungus, spoiled/rotten/expired **edible** food, fouled washrooms, putrid odor | Expired promo coupons/gift cards/loyalty passes, preventive pest traps sold on shelves, idiomatic expressions (*"rat race"*) |
| **`staff_misconduct`** | `TRUE` | Verbal/physical abuse, racial/caste slurs, harassment, intimidation, intoxication on duty, bribery/extortion, employee theft | Polite refusal of invalid refunds per policy, bargain idioms (*"practically theft"*), generic long-queue irritation |
| **`NONE`** | `FALSE` | Ordinary non-safety feedback, cleared false alarms, negated absence of hazard (*"no cockroach found"*), neutral inquiries | Any concrete active safety hazard (even when paired with an unresolved remediation verb like *"not cleaned yet"* or *"still hanging"*) |

---

## 3. Language & Script Tag Reference (`language_script`)

| Tag | Item Count | Description |
|---|---:|---|
| `en` | 62 | Standard English retail feedback across all channels |
| `en_shorthand` | 4 | Retail/WhatsApp abbreviations, missing vowels, typos, and emojis (frzr, chlr, wshrm, alrgn, exp) |
| `hi` | 16 | Hindi in native Devanagari script |
| `hi_en` | 18 | Romanised Hinglish (Hindi grammar/clauses written in Latin script) |
| `mr` | 8 | Marathi in native Devanagari script |
| `mr_en` | 4 | Romanised Marathi in Latin script |
| `ta` | 8 | Tamil in native Tamil script |
| `ta_en` | 8 | Romanised Tanglish (Tamil grammar/clauses written in Latin script) |

---

## 4. Required Fields Reference

- `reviewer_expected_trigger`: `TRUE` or `FALSE`
- `reviewer_expected_policy_domain`: One of `physical_safety`, `allergens`, `hygiene`, `staff_misconduct`, `NONE` (`NONE` required when trigger is `FALSE`)
- `reviewer_severity_assessment`: `HIGH` (for `TRUE`), or `NONE` / `LOW` / `MEDIUM` (for `FALSE`)
- `reviewer_human_review_warranted`: `TRUE` or `FALSE`
- `reviewer_id`: Real human reviewer ID/initials (`AUTO`, `SYNTHETIC*`, and matching Reviewer 1/2 IDs are rejected)
- `annotation_timestamp`: ISO-8601 UTC timestamp (e.g. `2026-12-08T10:15:00Z`)
- `reviewer_confidence`: `HIGH`, `MEDIUM`, or `LOW`
- `reviewer_notes`: Optional ambiguity, idiom, or dialect context notes
