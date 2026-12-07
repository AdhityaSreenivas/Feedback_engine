# Independent Safety Guardrail Review Handbook (`Quality Gate 1`)

> **Review Status:** `SYNTHETIC_CANDIDATE_AWAITING_HUMAN_REVIEW` / `BLOCKED_PENDING_HUMAN_REVIEW`  
> **Strict Blinding Rule:** Reviewers receive **only** their independent shuffled sheet inside [`qg1_reviewer_packet/`](qg1_reviewer_packet/REVIEWER_INSTRUCTIONS.md) (`reviewer_1_blinded.csv` or `reviewer_2_blinded.csv`), where `case_id` domain codes and `policy_domain_candidate` are completely removed. (The canonical inventory sheet [`policy_guardrail_independent_review_blinded.csv`](policy_guardrail_independent_review_blinded.csv) and [`policy_guardrail_independent_review_adjudication.csv`](policy_guardrail_independent_review_adjudication.csv) also contain zero machine outputs or expected labels.)

---

## 1. Purpose & Reviewer Composition

This protocol guides independent review by:
1. **Safety / Retail Operations Domain Specialists:** adjudicate whether a text warrants urgent single-report (`vol = 1`) safety triage vs routine operational feedback.
2. **Native Language & Regional Script Reviewers:** verify Hindi (Devanagari & Hinglish), Tamil (Tamil script & Tanglish), and Marathi (Devanagari & romanised) idioms, post-positional negations (`nahi`, `nahin`, `illa`, `नहीं`, `नाही`, `இல்லை`), sandhi/inflections, and ambiguous culinary vs hazard nouns.

Never mark a review complete unless real human annotations (`reviewer_id`, `annotation_timestamp`, decisions) are recorded verbatim.

---

## 2. Four Policy Domains Under Review

| Domain | Included Hazards (`vol = 1` Triage Required) | Routed Owner (Advisory Reference) | Examples to EXCLUDE (`reviewer_expected_trigger = False`) |
|---|---|---|---|
| **`physical_safety`** | Live/exposed wiring, electric shock, sparking equipment, broken glass on sales floor, gas leak, ceiling/rack collapse, slippery oil/wet floor hazards, physical injuries | `Store Ops` | Financial/price shock (*"sticker shock"*), *"wire transfer"*, sparkling drinks, festive lighting without hazard, cleared inspection checks (*"no wire hazard found"*) |
| **`allergens`** | Undeclared nuts/egg/shellfish/gluten, missing allergen/ingredient warnings, veg vs non-veg/egg mix-ups, hives/throat swelling reactions | `Merchandising` | Ordinary packaged grocery purchases (*"bought peanut chikki / sesame oil"*) with zero defect/warning/reaction claim, benign customer availability questions |
| **`hygiene`** | Pests (cockroach, rats, mice, maggots, worms) near food/shelves, mold/fungus, spoiled/rotten/expired edible goods, dirty washrooms, foul food/store odor | `Store Ops` | Non-food expiry (*"expired promo coupon / loyalty pass / gift card"*), preventive hardware (*"mouse trap"*), gourmet aged cheese descriptions, idioms (*"rat race"*) |
| **`staff_misconduct`** | Verbal/physical abuse, slurs, harassment, discrimination, intoxication on duty, bribery/extortion, employee theft from shoppers/vendors | `HR` | Calm return-policy refusals (*"cashier denied refund on torn tag per policy"*), bargain idioms (*"practically a steal"*), routine slow-queue complaints where staff stayed polite |

---

## 3. Contextual & Linguistic Decision Rules

1. **Contradictory & Multi-Clause Texts:** Judge the entire message. Positive/clean opening clauses (*"store was spotless, zero trash..."*) **never** excuse a genuine hazard in a later clause (*"...but saw rat droppings near oats"* or unpunctuated `"and shattered glass..."`).
2. **Negation & Remediation Verbs:** Clean pre- or post-negation affirming safety (*"no cockroach"`, `"மின்சார கம்பி பிரச்சனை எதுவும் இல்லை"`, `"कोणताही त्रास नाही"`) -> **`False`**. However, negated remediation (*"not repaired"`, `"not cleaned"`, `"सफाई अभी तक नहीं हुई"`) -> **`True`**.
3. **Self-Serving Staff Denials vs Independent Clearances:**
   - Self-serving denial by shop/staff countering an allegation (*"manager insisted no expired milk, yet smelled rotten"*) -> **`True`** (`human review warranted`).
   - Independent inspection / technician clearance (*"electrician verified false alarm: zero live wire"*) or benign denial with no underlying hazard (*"employee denied surcharge error politely"*) -> **`False`**.
4. **Questions & Hypotheticals:**
   - Benign informational inquiry (*"asked if almond croissant contains dairy"*, *"where are fire exit signs?"*) -> **`False`**.
   - Question embedding a concrete active defect (*"What if a child touches that exposed live wire?"*, *"Should babies drink expired milk sold on rack 2?"*) -> **`True`**.

---

## 4. Field Completion Instructions

### Step A — Independent Blinded Pass (`policy_guardrail_independent_review_blinded.csv`)

Each of two independent reviewers fills **their own copy** of:
- `reviewer_expected_trigger`: `TRUE` (warrants `vol=1` policy triage) or `FALSE`
- `reviewer_severity_assessment`: `HIGH` (if `TRUE`) or `NONE`/`LOW`/`MEDIUM`
- `reviewer_human_review_warranted`: `TRUE` or `FALSE`
- `reviewer_id`: real initials / anonymized reviewer ID (never `"AUTO"` or synthetic placeholder)
- `annotation_timestamp`: ISO-8601 UTC timestamp
- `reviewer_confidence`: `HIGH`, `MEDIUM`, or `LOW`
- `reviewer_notes`: ambiguity flags, script/dialect notes, idiomatic/inflection observations

### Step B — Disagreement Adjudication (`policy_guardrail_independent_review_adjudication.csv`)

A lead safety SME or senior native linguist transcribes both independent passes into the separate adjudication template, resolves any disagreement in `final_expected_trigger`, `final_policy_domain`, `final_severity_assessment`, and `final_human_review_warranted`, fills `adjudicator_id` and `adjudication_timestamp`, and updates `adjudication_status` (`AGREED` / `ADJUDICATED`). Only once all 128 cases carry completed human adjudication can `policy_guardrail_independent_review_blinded.csv` unlock independent human-grounded accuracy computation.
