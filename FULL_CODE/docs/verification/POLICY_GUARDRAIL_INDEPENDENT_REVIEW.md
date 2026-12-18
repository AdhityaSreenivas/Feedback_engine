# Quality Gate 1 — Policy Guardrail v2 Independent Validation Report

> **Legacy document (pre-R5).** This describes the Feedback Engine as it was before the RT-05
> organiser data was released: synthetic demonstration data and an older schema. Statements about
> data or labels not yet released, "NOT EVALUATED" results, test counts and branch state are out of
> date. For the RT-05 submission, see the [root README](../../../README.md) and the
> [project report](../r5/PROJECT_REPORT.md).

- **Repository & Audited Branch:** `/Feedback_engine`, branch `pre-round2-quality-gates` (created cleanly from verified `origin/pre-round2-quality` @ `8f420b3`, leaving `main` unmodified at `8f420b3`)
- **Evaluated Implementation:** [`src/feedback_engine/policy/guardrail.py`](../../src/feedback_engine/policy/guardrail.py) & [`configs/safety_lexicons.yaml`](../../configs/safety_lexicons.yaml) (held strictly **unmodified** during Quality Gate 1 so no threshold or keyword tuning contaminates the audit)
- **Audit Date:** `2026-12-06`

---

## 1. Completion Criteria & Honest Validation Status

| Gate Claim | Result | Justification & Evidence |
|---|---|---|
| **Passed technical regression?** | **YES** | Original frozen 56-case regression (`F1 = 1.0000`), 22-case context dev set (`F1 = 1.0000`), routing override tests, and all `vol=1` / `UNVERIFIED` / statistical-immunity invariants pass (`0` routing errors). |
| **Passed synthetic candidate validation?** | **PARTIAL (Diagnostic Weaknesses Exposed)** | Previously authored Set 3 (`48` cases) scored `F1 = 0.9333` (`P=0.8750, R=1.0000`); the brand-new, strictly untuned **128-case multilingual/adversarial QG1 pack** achieved unreviewed candidate `P=0.6707, R=0.8594, F1=0.7534` (`55 TP, 27 FP, 9 FN, 37 TN`) and surfaced reproducible structural and multilingual gaps below. |
| **Passed independent human review?** | **NO — `BLOCKED_PENDING_HUMAN_REVIEW`** | Zero completed human expert annotations (`completed_human_reviews = 0`). The QG1 pack is tagged `SYNTHETIC_CANDIDATE_AWAITING_HUMAN_REVIEW`. **Independent human-grounded accuracy is NOT computed or claimed.** |

---

## 2. Preserved Historical Regression, Dev & Set 3 Results (Unmodified)

Verified directly via [`evaluate_all_three_suites()`](../../tests/scenarios/policy_challenge_v2_suite.py):

| Suite (Strictly Separated) | Provenance Tag | `N` (`Pos/Neg`) | `TP / FP / FN / TN` | Precision `[95% CI]` | Recall `[95% CI]` | `F1` | Accuracy `[95% CI]` | Routing Errors |
|---|---|---:|---:|---|---|---|---|---:|
| **Frozen 56-Case Historical Regression (`v1` was `F1 = 0.6897`)** | `SYNTHETIC_DEV_ONLY` | `56` (`32/24`) | `32 / 0 / 0 / 24` | `1.0000` `[0.8928, 1.0000]` | `1.0000` `[0.8928, 1.0000]` | `1.0000` | `1.0000` `[0.9358, 1.0000]` | `0` |
| **v2 Context & Ambiguity Dev** | `SYNTHETIC_DEV_ONLY` | `22` (`10/12`) | `10 / 0 / 0 / 12` | `1.0000` `[0.7225, 1.0000]` | `1.0000` `[0.7225, 1.0000]` | `1.0000` | `1.0000` `[0.8513, 1.0000]` | `0` |
| **v2 Unreviewed Candidate (`Set 3`)** | `SYNTHETIC_CANDIDATE_UNREVIEWED_NO_HUMAN_GROUND_TRUTH` | `48` (`28/20`) | `28 / 4 / 0 / 16` | `0.8750` `[0.7193, 0.9503]` | `1.0000` `[0.8794, 1.0000]` | `0.9333` | `0.9167` `[0.8045, 0.9671]` | `0` |

---

## 3. New Independent Challenge-Set Composition & Blinded Review Protocol

Constructed in [`tests/scenarios/policy_guardrail_qg1_suite.py`](../../tests/scenarios/policy_guardrail_qg1_suite.py) (`0` sentence overlap with all existing `126` cases):

- **Size & Domain Balance:** **`128` distinct cases** (`32` per domain × 4 domains: `16` candidate-positive / `16` candidate-negative each).
- **Language & Script Coverage:** `en` (`62`), `hi_en` Hinglish (`18`), `hi` Hindi Devanagari (`16`), `ta` Tamil (`8`), `ta_en` Tanglish (`8`), `mr` Marathi Devanagari (`8`), `en_shorthand` (`4`), `mr_en` (`4`).
- **Phenomena Covered:** Retail shorthand (`frzr`, `chlr`, `wshrm`, `alrgn`, `exp`, `cust`, `mgr`), typos (`cokrach`, `electricl`, `shok`, `harasment`), truncation (`... [truncated]`), emojis (`⚡`, `⚠️`, `🤮`, `🤬`, `👍`), unpunctuated multi-clause conjunctions, Hinglish/Hindi/Tamil/Marathi SOV post-negation, negated remediation verbs (`not cleaned`, `अभी तक नहीं हटाया`), paraphrased denials & clearances, reported allegations, hypotheticals/inquiries, benign idioms (`fire sale`, `rat race`, `sticker shock`, `wire transfer`, `paid peanuts`, `chori jaisa deal`), and `vol = 1` acute life/food/abuse descriptions.

### Blinded Review & Adjudication Kit (`0` Human Reviews Recorded Yet)
- **Blinded Annotator Sheet:** [`data/annotations/policy_guardrail_independent_review_blinded.csv`](../../data/annotations/policy_guardrail_independent_review_blinded.csv) — contains `128` rows with `case_id`, `original_text`, `language_script`, `policy_domain_candidate`, and blank reviewer fields (`reviewer_expected_trigger`, `reviewer_severity_assessment`, `reviewer_human_review_warranted`, `reviewer_id`, `annotation_timestamp`, `reviewer_confidence`, `reviewer_notes`). **Contains zero machine expectations or predicted spans.**
- **Adjudication Sheet:** [`data/annotations/policy_guardrail_independent_review_adjudication.csv`](../../data/annotations/policy_guardrail_independent_review_adjudication.csv) — `adjudication_status = BLOCKED_PENDING_HUMAN_REVIEW` across all `128` rows.
- **Reviewer Handbook:** [`data/annotations/README_POLICY_GUARDRAIL_REVIEW_HANDBOOK.md`](../../data/annotations/README_POLICY_GUARDRAIL_REVIEW_HANDBOOK.md).

---

## 4. Diagnostic Guardrail Behavior vs. Unreviewed Candidate Expectations

> **CRITICAL DISCLAIMER:** The confusion counts and ratios below compare Guardrail v2 outputs against **unreviewed author tentative expectations (`SYNTHETIC_CANDIDATE_AWAITING_HUMAN_REVIEW`)** solely to locate code defects and multilingual failure modes. **They do NOT constitute human-reviewed or real-world RT-05 accuracy.**

| Scope (`N`) | `TP / FP / FN / TN` | Diagnostic Precision `[95% CI]` | Diagnostic Recall `[95% CI]` | Diagnostic `F1` | Owner Exact on `TP` |
|---|---:|---|---|---|---|
| **All QG1 Cases (`N = 128`)** | `55 / 27 / 9 / 37` | `0.6707` `[0.5634, 0.7628]` | `0.8594` `[0.7538, 0.9242]` | `0.7534` | `55 / 55` (`0` routing errors) |
| `physical_safety` (`32`: `16 / 16`) | `10 / 8 / 6 / 8` | `0.5556` `[0.3372, 0.7544]` | `0.6250` `[0.3864, 0.8152]` | `0.5882` | `10 / 10` (`Store Ops`) |
| `allergens` (`32`: `16 / 16`) | `14 / 11 / 2 / 5` | `0.5600` `[0.3707, 0.7333]` | `0.8750` `[0.6398, 0.9650]` | `0.6829` | `14 / 14` (`Merchandising`) |
| `hygiene` (`32`: `16 / 16`) | `15 / 6 / 1 / 10` | `0.7143` `[0.5004, 0.8619]` | `0.9375` `[0.7167, 0.9889]` | `0.8108` | `15 / 15` (`Store Ops`) |
| `staff_misconduct` (`32`: `16 / 16`) | `16 / 2 / 0 / 14` | `0.8889` `[0.6720, 0.9690]` | `1.0000` `[0.8064, 1.0000]` | `0.9412` | `16 / 16` (`HR`) |

---

## 5. Technical Root-Cause Error Analysis (`guardrail.py` & `safety_lexicons.yaml`)

Inspecting exact tokens, compiled regex patterns (`_compile_term_pattern`), sub-clause barriers (`_SUBCLAUSE_BARRIERS`), `right_limit = min(len(tokens), t_end + 4)`, and RapidFuzz behavior on all **`9` Candidate False Negatives** and **`27` Candidate False Positives** revealed **seven distinct structural defects and coverage gaps**:

### 5.1 Recall Deficits — All `9` Candidate False Negatives
1. **Unpunctuated Compound & Hindi Devanagari Remediation Bug (`QG1-PS-10`):**
   - Text: `"कॉल्स पर शिकायत की कि टूटा कांच अभी तक नहीं हटाया गया और बच्चे के पैर में चोट लगी"` (`negation_suppressed = True`, `policy_flag = False`).
   - Root cause: (a) `"और"` (*and*) is absent from `clause_splitting` / `_SUBCLAUSE_BARRIERS`; (b) `"हटाया"` (*removed*) is absent from `remediation_verbs`; (c) in SOV Hindi, `"अभी तक नहीं हटाया"` follows `"टूटा कांच"` (`token +3` is `"नहीं"` inside `post_negation_cues`), so the post-scan treated `"नहीं हटाया"` as *clean negation* rather than unresolved remediation, while `"चोट"` was only configured in Romanised `"chot"`!
2. **Hinglish Label-Claim Suppression + Missing Ingredient Phrases (`QG1-AL-08`):**
   - Text: `"Packet pe gluten free likha tha par wheat ingredient mila, cust ko rash aur breathing issue"` (`negation_suppressed = True`, `policy_flag = False`).
   - Root cause: `"gluten free"` in Clause 1 triggered `post_negation_cues: ["free"]`, `"likha tha"` (*was written/claimed*) is absent from `quoted_or_denial_cues`, and Clause 2 `"wheat ingredient"` / `"breathing issue"` has no allergen phrase match.
3. **Missing Devanagari Contrastive Conjunctions & Safety Vocabulary (`QG1-PS-09`, `QG1-AL-10`):**
   - `QG1-PS-09` (*clean opening, `"लेकिन"` spark/smoke*): `"लेकिन"` (*but*) is absent from `contrastive_markers`, and `"चिंगारी"` (*spark*) / `"धुआं"` (*smoke*) are absent from `physical_safety`.
   - `QG1-AL-10` (*अंडे की मिलावट*): Hindi phrasing for egg adulteration in veg food is absent (`allergens` only had English `"egg in veg"`).
4. **Physical Hazard Lexical Inflections & Synonyms (`QG1-PS-02`, `04`, `05`, `16`):**
   - `"ceiling panel fell and hit customer"` (`ceiling collapse` exact misses `"fell"`/`"hit"`), `"shattered glass"` (`broken glass` exact misses `"shattered"`), `"could slip badly ... leaking oil"` (only `"slippery floor"` exact exists, not `"slip"`/`"oil leak"`/`"oil puddle"`), `"LPG smell leaking"` (`gas leak` exact misses `"LPG"` + `"leaking"`).
5. **RapidFuzz 88-Score Cutoff on Consonant Drops (`QG1-HY-03`):**
   - `"dead cokrach"` (`8` chars vs `9`-char `"cockroach"`, ratio `82.35 < 88` threshold; normalized `washroom` and `chiller` expanded cleanly while `"cokrach"` missed `cockroch`/`cockrach`).

### 5.2 False-Positive Deficits — Structural Grouping of All `27` Candidate FPs
1. **CRITICAL: Cross-Lingual Roman Prefix Stem Collision (`QG1-HY-28` -> Wrong Domain `physical_safety`!):**
   - Text (`ta_en`): `"App gift card expired aagiduchu desk staff udane renew panni kuduthanga"` triggered `spans = ['aagiduchu']` under **`physical_safety` (`Store Ops`)**!
   - Root cause: Short 3-letter Marathi/Hindi stem `"aag"` (*fire*) compiles as `\baag[a-z]*\b`, colliding directly with Tamil verb `"aagiduchu"` (*became/expired*)! Any Tamil `aag*` inflection triggers false physical-safety alerts!
2. **CRITICAL: Disjunctive Compound Post-Negation Distance Limit (`QG1-PS-30`, `QG1-HY-26`, `QG1-HY-29` — all `negation_suppressed = True`!):**
   - `QG1-PS-30` (`mr`): `"दुकानात कोणतीही उघडी वायर किंवा फुटलेली काच नाही"` (`spans=['उघडी वायर']`)
   - `QG1-HY-26` (`hi`): `"पूरे स्टोर में चूहा या कॉकरोच कुछ नहीं है"` (`spans=['चूहा']`)
   - `QG1-HY-29` (`mr`): `"कोणतीही बुरशी किंवा घाण वास नाही"` (`spans=['बुरशी']`)
   - Root cause: Line 278 of `guardrail.py` uses `right_limit = min(len(tokens), t_end + 4)` (scanning only indices `+1, +2, +3`). In SOV compound negations (`X किंवा Y नाही` / `X या Y कुछ नहीं`), the later noun (`Y`) reaches `"नहीं"`/`"नाही"` (`negation_suppressed = True`) while the earlier noun (`X`, `t_end + 4` or `t_end + 5`) misses `"नाही"`/`"नहीं"` by 1–2 tokens!
3. **Grocery Food SKU Polysemy & Transparent Allergen Labeling (`11` FPs in `allergens`: `QG1-AL-18..32`):**
   - Unconditional matching on `peanut`, `sesame`, `moongphali`, `badam`, `मूंगफली`, `கடலை`, `शेंगदाणा` flags normal packaged grocery reviews (`"salted peanut snack tub"`, `"sesame oil bottle"`, `"moongphali aur badam fresh tha"`).
   - Unconditional unigram matching on `allergen`, `allergy`, `एलर्जी` flags positive compliance reviews (`"Clear allergen guide posted"`, `"accurate allergen labeling"`, `"allergy-safe kitchen"`, `"एलर्जी और सामग्री की जानकारी साफ लिखी है"`).
4. **SOV Non-Food Expiry & Polysemous Figurative Idioms (`11` FPs across `physical_safety`/`hygiene`/`staff_misconduct`):**
   - Polysemous `"Current offer"` / `"करंट ऑफर"` (`QG1-PS-24`, `27`), `"fire sale"` & `"fire extinguisher signs"` (`QG1-PS-19`, `22`), `"shocked at how fast"` & `"Wait time ka jhatka"` (`QG1-PS-20`, `32`), `"burnt toast toaster under warranty"` (`QG1-PS-31`).
   - Hinglish/Hindi SOV non-food expiry (`"coupon code expired ho gaya"`, `"रैपिड डिस्काउंट कूपन एक्सपायर्ड हो गया"` — `QG1-HY-23`, `25`; additionally, `"coupon"` in `configs/safety_lexicons.yaml` lacks optional `(?:\s+code)?`, so even English `"coupon code expired before billing"` fails suppression), `"rat race"` (`QG1-HY-17`), bargain idiom `"chori jaisa deal"` (`QG1-SM-24`), and metaphorical `"drunk with exhaustion"` (`QG1-SM-30`).

---

## 6. Proposed Structural Rules & Lexicon Additions (Require Human Sign-Off Before Merge)

> Zero entries below have been added automatically to [`configs/safety_lexicons.yaml`](../../configs/safety_lexicons.yaml) or [`guardrail.py`](../../src/feedback_engine/policy/guardrail.py). Every language item requires native-speaker verification, and every structural rule must be regression-checked for zero recall regression on high-severity hazards.

| Domain / Scope | Language / Script | Proposed Term or Structural Rule | Meaning / Intent | Known Ambiguous Uses / Risks | Source / Provenance | Human Approval Required? |
|---|---|---|---|---|---|---|
| `physical_safety` (Lexicon) | Hindi (Devanagari) | `"चिंगारी"`, `"धुआं"`, `"चोट"` *(plus remediation verb `"हटाया"`)* | spark, smoke, physical injury (`"चोट लगी"`) | `"धुआं"` in incense/kitchen context | QG1 technical audit (`QG1-PS-09`, `10`) | **YES (Native Hindi & SME)** |
| `physical_safety` (Lexicon) | English | `"shattered glass"`, `"falling ceiling"` / `"ceiling panel fell"`, `"lpg leak"` / `"lpg smell"`, `"oil puddle"` + `"slip"` | Physical breakage, structural fall, LPG leak, oil slip hazards | `"slip"` (receipt slip / billing slip — must require floor/oil/wet co-text!) | QG1 technical audit (`QG1-PS-02`, `04`, `05`, `16`) | **YES (Safety SME)** |
| `physical_safety` (Collision Fix) | Romanised HI / MR / TA | Move `"aag"` from `stem_tokens` (`\baag[a-z]*\b`) to `exact_phrases` (`"aag"`, `"aag lagi"`) | Prevents Hindi/Marathi *"fire"* matching Tamil `"aagiduchu"` (*became*) | Exact `"aag"` can appear in abbreviations; `"aag lag*"` safer | QG1 bug trace (`QG1-HY-28`) | **YES (HI/MR/TA Linguists)** |
| `allergens` (Lexicon) | Hindi / Hinglish | `"अंडे की मिलावट"`, `"breathing issue"`, `"likha tha"` (in `quoted_or_denial_cues`), `"gluten free likha"` | Egg adulteration in veg items; respiratory reaction; claimed label text | `"likha tha"` can appear on benign accurate label praise unless gated by contrast | QG1 technical audit (`QG1-AL-08`, `10`) | **YES (Native HI & Allergen SME)** |
| `allergens` (Context Rule) | All Scripts | Context-gate standalone food ingredient nouns (`peanut`/`sesame`/`moongphali`/`शेंगदाणा`/`கடலை`) and positive labeling (`allergen guide`, `allergy-safe`) | Suppress grocery SKU & compliant allergen chart FPs without muting reaction/omission | **High recall risk** if required co-occurrence misses subtle omissions | QG1 technical audit (`QG1-AL-18..32`, Set 3 `AL-09/10/12`) | **YES (Strict Allergen SME)** |
| `hygiene` (Lexicon / Rule) | Hinglish / Hindi / EN | SOV exclusions `(coupon\|कूपन\|card\|membership\|pass)\s+(expired\|एक्सपायर्ड)\s+(ho gaya\|हो गया)` + `"cokrach"` typo + `rat race` exclusion | Non-food digital/loyalty expiry; common cockroach typo | Verify `"card"`/`"pass"` exclusions never mask milk/food card expiry tags | QG1 technical audit (`QG1-HY-03`, `17`, `23`, `25`) | **YES (HI & Hygiene SME)** |
| `clause_splitting` / Negation Scope (`guardrail.py`) | Devanagari / Tamil / Marathi | Add `"लेकिन"`, `"मगर"`, `"पर"`, `"आणि"`, `"और"`, `"ஆனால்"`, `"किंवा"`, `"या"` as clause/conjunction splitters or disjunctive SOV negator propagators; raise SOV `post_neg_cues` reach when `"या"`/`"किंवा"` bridges two nouns; prevent `"नहीं <remediation_verb>"` from negating prior hazard | Fixes `"टूटा कांच अभी तक नहीं हटाया गया और ..."` (`FN`) and `"उघडी वायर किंवा फुटलेली काच नाही"` (`FP`) | Incorrect barrier expansion could widen suppression across real hazards — must check against `policy_challenge_pack.py` & `QG1` | QG1 structural audit (`guardrail.py:278`) | **YES (Multilingual NLP & SME)** |

---

## 7. Known Limitations & Remaining Reviewer Requirements

1. **Unverified Native-Script Terminology:** Both existing `configs/safety_lexicons.yaml` `[PROPOSED_MULTILINGUAL_NEEDS_NATIVE_REVIEW]` terms and newly proposed QG1 additions lack native-speaker verification across Hindi, Marathi, Tamil, Hinglish, and Tanglish dialects.
2. **Allergen SKU Polysemy (`56%` unreviewed precision):** Raw ingredient tokens cannot reliably distinguish ordinary snack/oil purchases from hidden allergen exposure via simple token presence without SME-approved context constraints or classifier gating.
3. **Human Sign-Off Prerequisite:** Two independent reviewers (native linguists + retail safety/HR SMEs) must complete [`policy_guardrail_independent_review_blinded.csv`](../../data/annotations/policy_guardrail_independent_review_blinded.csv) and adjudicate disagreements via [`policy_guardrail_independent_review_adjudication.csv`](../../data/annotations/policy_guardrail_independent_review_adjudication.csv) before unlocking independent human-grounded accuracy claims or modifying production lexicons.
