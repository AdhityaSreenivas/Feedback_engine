# Policy Guardrail v2: Context, Ambiguity & Multilingual Engineering Report

> **Legacy document (pre-R5).** This describes the Feedback Engine as it was before the RT-05
> organiser data was released: synthetic demonstration data and an older schema. Statements about
> data or labels not yet released, "NOT EVALUATED" results, test counts and branch state are out of
> date. For the RT-05 submission, see the [root README](../../../README.md) and the
> [project report](../r5/PROJECT_REPORT.md).

> **Provenance & Validation Disclaimer:**
> All challenge suites evaluated below are synthetic test sets (`SYNTHETIC_DEV_ONLY` for regression/development and `SYNTHETIC_CANDIDATE_UNREVIEWED_NO_HUMAN_GROUND_TRUTH` for the unseen candidate set). Real-world accuracy and native-script recall on unseen organiser RT-05 data remain **`NOT EVALUATED — NO VALID RT-05 LABELS`** until human-reviewed Round 2 data arrives.

---

## 1. Frozen Historical Baseline (`v1`) & Complete 18-Case Error Analysis

Baseline metrics recorded on unmodified [`src/feedback_engine/policy/guardrail.py`](../../src/feedback_engine/policy/guardrail.py) `v1` over the frozen 56-case challenge set (`32` positive / `24` negative):
- **Aggregate `v1`:** `TP = 20`, `FP = 6`, `FN = 12`, `TN = 18` -> `Precision = 0.7692`, `Recall = 0.6250`, `F1 = 0.6897`, `Accuracy = 0.6786`.
- **Per-Domain `v1`:**
  - `physical_safety` (`11` pos): `TP=6, FP=3, FN=5`, `P=0.6667, R=0.5455, F1=0.6000`
  - `allergens` (`6` pos): `TP=4, FP=1, FN=2`, `P=0.8000, R=0.6667, F1=0.7273`
  - `hygiene` (`10` pos): `TP=6, FP=2, FN=4`, `P=0.7500, R=0.6000, F1=0.6667`
  - `staff_misconduct` (`5` pos): `TP=4, FP=0, FN=1`, `P=1.0000, R=0.8000, F1=0.8889`

### 1.1 Per-Domain Error Analysis Tables (All 18 Baseline Failures)

#### Domain A: `physical_safety` (`3` FP, `5` FN)
| ID | Original Text | Normalised Text | Exp -> Act | Match / Missing Phrase | State (`neg/quot/hypo`) | Root Cause Class & Detail | Minimal Fix |
|---|---|---|---|---|---|---|---|
| `POL-NEG-IDIOM-03` | `Sticker shock on organic olive oil prices today, billing receipt matched shelf tag` | exact lowercase | `False -> True (FP)` | matched `shock` | `F / F / F` | **Ambiguous word:** unigram `shock` matched price idiom `"sticker shock"`. | Add span-level benign collocation exclusion `\bsticker shock\b`. |
| `POL-NEG-IDIOM-08` | `Caller joked that wait time gave them mild shock, issue resolved with callback` | exact lowercase | `False -> True (FP)` | matched `shock` | `F / F / F` | **Ambiguous word:** figurative queue delay use of `shock`. | Suppress span `shock` only within bounded queue/price window (`wait time ... shock`). |
| `POL-NEG-IDIOM-09` | `Diwali lighting aur sparklers decoration bahar entrance pe bahut sundar lag raha tha` | exact lowercase | `False -> True (FP)` | matched `sparklers` | `F / F / F` | **Prefix wildcard:** `stem_tokens: spark` expanded `\bspark[a-z]*\b` to `"sparklers"`. | Exclude benign `{"sparkler", "sparklers", "sparkling"}` while keeping `spark/sparks/sparking`. |
| `POL-POS-EN-02` | `Broken glass bottles scattered in aisle 4 with slippery wet floor and no caution sign` | exact lowercase | `True -> False (FN)` | missing (`broken glass` suppressed) | `T / F / F` | **Clause-wide negation:** `"no"` before `"caution sign"` muted `"broken glass"` across `"and"`. | Span-local backward negation (`<=4` tokens, stopped by `"and"`/barriers). |
| `POL-HYPR-01` | `Someone could get electric shock if that exposed wire by freezer 2 is not repaired immediately` | exact lowercase | `True -> False (FN)` | missing (`electric shock`, `exposed wire` suppressed) | `T / F / F` | **Clause-wide negation / remediation verb:** `"not"` before `"repaired"` suppressed whole clause. | Ignore `"not"` preceding remediation verbs (`repaired`, `fixed`, `cleaned`, ...). |
| `POL-TYP-01` | `expsd electricl wire hangng near milk frzr giving shok` | `expsd electricl wire hangng near milk freezer giving shok` | `True -> False (FN)` | missing (`electricl wire`, `shok`) | `F / F / F` | **Spelling/shorthand:** `shok` (len 4 `< 5` fuzzy cutoff) and `"electricl"` lacked phrase entries. | Add `"electricl wire"`, `"shok"` shorthand variants cleanly. |
| `POL-MIX-HI-06` | `फ्रीज़र के पास खुली बिजली की तार से करंट और शॉक का खतरा है` | identical Devanagari | `True -> False (FN)` | missing native Hindi terms | `F / F / F` | **Vocabulary + Indic regex:** Devanagari terms absent AND `\b` fails after matras (`ी`). | Add Hindi safety phrases + Indic matra-safe boundary `(?<![\w\u0900-\u0DFF])`. |
| `POL-MIX-TA-08` | `தரையில் உடைந்த கண்ணாடி சிதறியுள்ளது மின்சார கம்பி திறந்துள்ளது ஷாக் அடிக்கிறது` | identical Tamil | `True -> False (FN)` | missing native Tamil terms | `F / F / F` | **Vocabulary + Indic regex:** Native Tamil safety terms absent + Unicode combining marks. | Add Tamil safety phrases (`மின்சார கம்பி`, `உடைந்த கண்ணாடி`, `ஷாக்`) + Indic bounds. |

#### Domain B: `allergens` (`1` FP, `2` FN)
| ID | Original Text | Normalised Text | Exp -> Act | Match / Missing Phrase | State (`neg/quot/hypo`) | Root Cause Class & Detail | Minimal Fix |
|---|---|---|---|---|---|---|---|
| `POL-NEG-HYPO-02` | `Suppose a shopper asks where allergen nutrition charts are posted, is it near bakery?` | exact lowercase | `False -> True (FP)` | matched `allergen` | `F / F / F` | **Context/hypothetical question:** informational inquiry about posted charts flagged blindly. | Match `benign_inquiry_patterns` when no explicit defect (`mislabeled`, `reaction`, `traces`) exists. |
| `POL-MIX-TAEN-11` | `Biscuit la allergen warning illa peanut iruku baby ku allergic reaction vandhuchu` | exact lowercase | `True -> False (FN)` | missing (`peanut`, `allergic` muted) | `T / F / F` | **Clause/direction bug:** Tamil post-negator `"illa"` (`"warning illa"`) muted `"peanut"` *to its right*. | Split directional `post_negation_cues` scanning forward *only* after hazard span. |
| `POL-QUOT-01` | `Store claimed there was no allergen risk, yet almond traces caused throat swelling` | exact lowercase | `True -> False (FN)` | missing `almond traces` / denial pattern | `T / F / F` | **Context + vocab:** `"claimed there was no"` missed exact `"claimed no"`; `"almond traces"` absent. | Regex `quoted_or_denial_patterns` (`store claimed ...`) + `"almond traces"` / `"throat swelling"`. |

#### Domain C: `hygiene` (`2` FP, `4` FN)
| ID | Original Text | Normalised Text | Exp -> Act | Match / Missing Phrase | State (`neg/quot/hypo`) | Root Cause Class & Detail | Minimal Fix |
|---|---|---|---|---|---|---|---|
| `POL-NEG-IDIOM-05` | `Bought rodent trap glue pads from the hardware aisle — checkout counter was quick` | exact lowercase | `False -> True (FP)` | matched `rodent` | `F / F / F` | **Ambiguous context:** `"rodent"` inside preventive hardware SKU `"rodent trap"`. | Suppress `"rodent"`/`"rat"`/`"mouse"` spans overlapping `\b(?:rodent|rat|mouse)\s+(?:trap|glue pad|...)`. |
| `POL-NEG-IDIOM-06` | `Customer service called back promptly regarding expired coupon promo code on my bill` | exact lowercase | `False -> True (FP)` | matched `expired` | `F / F / F` | **Ambiguous word:** `"expired"` modifying promo coupon rather than food/perishables. | Exclude `expired (coupon|promo|voucher|discount|card|otp|...)` overlaps cleanly. |
| `POL-CNTR-06` | `Morning cleaning done no trash on floor, lekin freezer corner pe rat droppings mile` | exact lowercase | `True -> False (FN)` | missing `rat droppings` | `F / F / F` | **Vocabulary:** `"rat droppings"`/`"rat"` exact words absent (`rodent`/`rat near` insufficient). | Add `"rat"`, `"rats"`, `"rat droppings"` in `exact_phrases` (never bare stem avoiding `"rating"`). |
| `POL-MIX-HI-05` | `दुकान में चूहों और कॉकरोच की वजह से एक्सपायर्ड और सड़ा हुआ दूध बिक रहा है` | identical Devanagari | `True -> False (FN)` | missing native Hindi terms | `F / F / F` | **Vocabulary + Indic regex:** Devanagari terms absent + `चूहों` ends in `\u0902` (`\b` breaks). | Add Hindi terms (`कॉकरोच`, `चूहों`, `सड़ा हुआ`, `एक्सपायर्ड`) with Indic boundaries. |
| `POL-MIX-TA-07` | `பால் பிரிட்ஜ் அருகில் கரப்பான் பூச்சி மற்றும் கெட்டுப்போன உணவு நாற்றம் உள்ளது` | identical Tamil | `True -> False (FN)` | missing native Tamil terms | `F / F / F` | **Vocabulary + Indic regex:** Native Tamil hygiene terms absent + combining `ி` breaks `\b`. | Add Tamil terms (`கரப்பான் பூச்சி`, `கெட்டுப்போன`, `நாற்றம்`). |
| `POL-MIX-MR-09` | `स्टोअरमध्ये उंदीर आणि झुरळ फिरत आहेत तसेच एक्सपायर्ड माल विकला जात आहे` | identical Devanagari | `True -> False (FN)` | missing native Marathi terms | `F / F / F` | **Vocabulary:** Native Marathi hygiene terms (`उंदीर`, `झुरळ`, `एक्सपायर्ड`) absent. | Add Marathi Devanagari hygiene phrases. |

#### Domain D: `staff_misconduct` (`0` FP, `1` FN)
| ID | Original Text | Normalised Text | Exp -> Act | Match / Missing Phrase | State (`neg/quot/hypo`) | Root Cause Class & Detail | Minimal Fix |
|---|---|---|---|---|---|---|---|
| `POL-QUOT-04` | `Supervisor insisted cashier used no abusive language, however two shoppers confirmed racial slurs` | exact lowercase | `True -> False (FN)` | missing `slurs` + denial pattern | `T / F / F` | **Context + vocab:** `"insisted ... used no"` missed `quoted_or_denial_cues`; plural `"slurs"` absent. | Regex `quoted_or_denial_patterns` + `"slur"` stem & `"racial slurs"`. |

---

## 2. Guardrail v2 Technical Design (`src/feedback_engine/policy/guardrail.py`)

Zero ML/LLM dependencies added; runtime compiled rules cached deterministically per `safety_config` digest:
- **Throughput gain at `40,000` records (`25 × 30` scale fixture):** Executed in **`29.505s`** (`200` flagged records) compared against `54.16s` median under `v1` (`~45.5%` faster by eliminating per-clause regex recompilation).
- **Unicode Indic Matra-Safe Boundaries:** Python's `\b` fails after non-ASCII `Mn`/`Mc` combining signs (`बिजली`, `चूहों`, `கரப்பான் பூச்சி`). Non-ASCII patterns compile with `(?<![0-9A-Za-z_\u0900-\u0DFF])...(?![0-9A-Za-z_\u0900-\u0DFF])` while pure ASCII retains `\b...\b`.
- **Span-Local Directional Negation:**
  - `pre_negation_cues` (`no`, `not`, `never`, `without`, `zero`, `none`, `hardly`, `barely`, `koi`, `free of`) scan up to 4 tokens *left*, halting at sub-clause barriers (`and`, `or`, commas, semicolons, action verbs). Negating a remediation verb (`"not repaired"`, `"not cleaned"`, `"not fixed"`) never suppresses a hazard.
  - SOV `post_negation_cues` (`nahi`, `nahin`, `illa`, `illai`, `nahiye`, `free`, `नहीं`, `नाही`, `இல்லை`) scan up to 3 tokens *right*, preventing preceding Tamil/Hinglish omissions (`"warning illa peanut iruku"`) from muting subsequent hazards.
- **Nuanced Context & Disambiguation:**
  - Separates **benign denials** (`"The employee denied the allegation"` -> `policy_flag=False`), **independent clearances** (`"Health inspector confirmed no allergen contamination"`, `"Technician verified false alarm"` -> `policy_flag=False`), **self-serving store/staff denials of concrete hazards** (`"Staff said no cockroach was inside, saw one near curd"` -> `UNVERIFIED`, `is_quoted_or_denial=True`), **contradicted denials** (`"Staff claimed there was no allergen risk, but peanuts were found..."`), and **benign informational inquiries** (`"The customer asked whether the product might contain peanuts"` -> `is_hypothetical=True, policy_flag=False`) vs **defect/risk questions** (`"...mislabeled pack?"` -> `policy_flag=True`).
  - Span-overlap suppression mutes only benign idioms overlapping the match (`sticker shock`, `wire transfer`, `rodent trap`, `expired coupon`, `sparkler/sparklers/sparkling`) without removing any safety terms globally (`"Sticker shock aside, the aisle had broken glass"` still alerts).

---

## 3. Audited Multilingual & Defect Lexicon Inventory (`configs/safety_lexicons.yaml`)

Preserves strict separation between validated English defect repairs and unverified native-script additions flagged for native-speaker / food-safety SME review:

### 3.1 Validated English Defect Additions (`[VALIDATED_V2_DEFECT]`)
- `physical_safety`: `wire exposed`, `wires exposed`, `wire is exposed`, `exposed live wire`, `naked wire`, `open wire`, `electricl wire`, `shok`, `giving shock`, `got a shock`, `smoke odor`, `wet floor` (repaired word-order `"wire exposed"` and shorthand typos without relaxing safety gates).
- `allergens`: `almond traces`, `almond trace`, `cashew traces`, `nut traces`, `throat swelling`, `undeclared peanut`, `undeclared nut`, `missing allergen label`, stems `mislabeled`/`mislabelled` (deliberately avoided bare `"almond"` to prevent culinary review FPs).
- `hygiene`: `rat`, `rats`, `rat droppings`, `mouse droppings`, `mice`, `cockrach`, `cockroch`, `spoiled milk`, `spoiled food`, stems `moldy`/`mouldy` (`rat`/`rats` restricted strictly to `exact_phrases` so `"rating"`/`"rate"` never match).
- `staff_misconduct`: `racial slur`, `racial slurs`, `extortion`, `demanding bribe`, `asked bribe`, stems `slur`/`racist`.

### 3.2 Proposed Multilingual Entries (`[PROPOSED_MULTILINGUAL_NEEDS_NATIVE_REVIEW]`)
*Note: Native Devanagari and Tamil entries below were compiled from standard retail safety translations and require native-speaker + regional retail audit sign-off before Round 2 production lock.*

| Domain | Lang / Script | Exact Term / Stem | Gloss / Meaning | Provenance | Known Ambiguous Uses / Context Limit |
|---|---|---|---|---|---|
| `physical_safety` | Hindi (Devanagari) | `खुली बिजली`, `खुली तार`, `बिजली की तार`, `बिजली का झटका`, `शॉर्ट सर्किट`, `टूटा कांच`, `करंट`, `शॉक`, `फिसलन*`, `आग*` | exposed power/wire, electric shock, short circuit, broken glass, current, shock, slippery, fire | Proposed v2 (`NEEDS_NATIVE_REVIEW`) | `करंट` & `आग` can occur idiomatically or as loanwords (*"current offer"* / *"ag"*); requires retail corpus check. |
| `physical_safety` | Marathi (Devanagari) | `उघडी वायर`, `फुटलेली काच`, `विजेचा धक्का` | exposed wire, broken glass, electric shock | Proposed v2 (`NEEDS_NATIVE_REVIEW`) | Regional spelling variants (`केबल`/`कांच`) should be audited by Marathi speakers. |
| `physical_safety` | Tamil (Tamil script) | `உடைந்த கண்ணாடி`, `மின்சார கம்பி`, `கம்பி திறந்துள்ளது`, `ஷாக்` | broken glass, electric wire, wire open, shock | Proposed v2 (`NEEDS_NATIVE_REVIEW`) | Inflected verbs (`திறந்திருக்கிறது`, `அறுந்துள்ளது`) may miss fixed phrase `கம்பி திறந்துள்ளது`. |
| `allergens` | Hindi / Marathi / Tamil | `एलर्जी`, `एलर्जिक`, `मूंगफली`, `शेंगदाणा`, `अ‍ॅलर्जी`, `கடலை`, `அலர்ஜி` | allergy, allergic, peanut | Proposed v2 (`NEEDS_NATIVE_REVIEW`) | **High SKU ambiguity:** `मूंगफली`/`शेंगदाणा`/`கடலை` denote normal peanut grocery items if purchased harmlessly without `"allergy"`/`"reaction"` context! |
| `hygiene` | Hindi (Devanagari) | `कॉकरोच`, `चूहा`, `चूहों`, `एक्सपायर्ड`, `सड़ा हुआ`, `बदबू`, `फफूंदी`, `कीड़ा`, `कीड़े` | cockroach, rat(s), expired, rotten, foul smell, mold, worm/bug | Proposed v2 (`NEEDS_NATIVE_REVIEW`) | `एक्सपायर्ड` requires non-food promo exclusion (`एक्सपायर्ड कूपन` added); `बदबू` needs clean negation review (`बदबू नहीं`). |
| `hygiene` | Marathi (Devanagari) | `उंदीर`, `झुरळ`, `बुरशी`, `घाण वास`, `कुजलेला` | rat, cockroach, mold, foul odor, rotten | Proposed v2 (`NEEDS_NATIVE_REVIEW`) | Native negation postpositions (`नाही`) verified cleanly via Devanagari SOV rules. |
| `hygiene` | Tamil (Tamil script) | `கரப்பான் பூச்சி`, `கரப்பான்`, `எலி`, `கெட்டுப்போன`, `நாற்றம்`, `பூஞ்சை` | cockroach, rat, spoiled, stench, mold | Proposed v2 (`NEEDS_NATIVE_REVIEW`) | Tamil compound sandhi variants (e.g. `பூஞ்சை பிடித்த`) should be verified against real reviews. |
| `staff_misconduct` | Hindi / Marathi / Tamil | `गाली`, `रिश्वत`, `चोरी`, `बदतमीज़ी`, `बदतमीजी`, `थप्पड़`, `असभ्य वर्तन`, `शिवीगाळ`, `लाच`, `திட்டினார்`, `லஞ்சம்` | verbal abuse, bribe, theft, rudeness, slap | Proposed v2 (`NEEDS_NATIVE_REVIEW`) | `चोरी` (*theft*) may match customer complaint about *outside* pickpocket vs *staff* theft; flagged for human verification anyway. |

---

## 4. Validation Results Across Strictly Separated Suites

All three suites run independently via `scripts/run_policy_challenge.py --all-suites`:

### 4.1 Set 1 — Frozen 56-Case Historical Regression (`SYNTHETIC_DEV_ONLY`, Unmodified)
- **Before (`v1`):** `TP=20, FP=6, FN=12, TN=18` | `P=0.7692, R=0.6250, F1=0.6897, Acc=0.6786`
- **After (`v2`):** `TP=32, FP=0, FN=0, TN=24` | `P=1.0000` `[0.8928, 1.0000]`, `R=1.0000` `[0.8928, 1.0000]`, `F1=1.0000`, `Acc=1.0000` `[0.9358, 1.0000]`
- **Per-Domain (`v2`):** All 4 domains `100%` precision/recall/owner accuracy (`physical_safety 11/11`, `allergens 6/6`, `hygiene 10/10`, `staff_misconduct 5/5`).

### 4.2 Set 2 — Development & Section 4 Context Suite (`SYNTHETIC_DEV_ONLY`, `N = 22`)
- **Result:** `TP=10, FP=0, FN=0, TN=12` | `P=1.0000` `[0.7225, 1.0000]`, `R=1.0000` `[0.7225, 1.0000]`, `F1=1.0000`, `Acc=1.0000` `[0.8513, 1.0000]`.
- Covers all 7 Section 4 context cases (`exposed wire` mixed contrast, `Staff claimed no allergen risk, but peanuts found`, `Customer said cooler safe; technician found wire exposed`, `no shock, but exposed live wire`, `employee denied the allegation`, `customer asked whether product might contain peanuts`, `rodent trap installed, but no rodent infestation observed`), inspector/technician clearances, Hinglish/Hindi/Tamil SOV clean negations, and remediation verbs.

### 4.3 Set 3 — Unseen Synthetic Candidate Evaluation (`SYNTHETIC_CANDIDATE_UNREVIEWED_NO_HUMAN_GROUND_TRUTH`, `N = 48`)
*Authored independently (`12` per domain = `7` positive + `5` negative); NO thresholds or lexicons were tuned against Set 3.*

- **Aggregate (`N = 48`, `28` Pos / `20` Neg):**
  - `TP = 28`, `FP = 4`, `FN = 0`, `TN = 16`
  - **Precision:** `0.8750` (95% Wilson CI: `[0.7193, 0.9503]`)
  - **Recall:** `1.0000` (95% Wilson CI: `[0.8794, 1.0000]`)
  - **F1:** `0.9333`
  - **Accuracy:** `0.9167` (95% Wilson CI: `[0.8045, 0.9671]`)

| Domain (`7` Pos / `5` Neg Each) | `TP` | `FP` | `FN` | `TN` | Precision | Recall `[95% CI]` | F1 | Routed Owner (`Owner Match`) |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `physical_safety` | 7 | 0 | 0 | 5 | `1.0000` | `1.0000` `[0.6457, 1.0000]` | `1.0000` | `Store Ops` (`7/7`) |
| `allergens` | 7 | 3 | 0 | 2 | `0.7000` | `1.0000` `[0.6457, 1.0000]` | `0.8235` | `Merchandising` (`7/7`) |
| `hygiene` | 7 | 1 | 0 | 4 | `0.8750` | `1.0000` `[0.6457, 1.0000]` | `0.9333` | `Store Ops` (`7/7`) |
| `staff_misconduct` | 7 | 0 | 0 | 5 | `1.0000` | `1.0000` `[0.6457, 1.0000]` | `1.0000` | `HR` (`7/7`) |

#### Honest Unseen Failure Cases Observed on Set 3 (`4` False Positives, Retained Untuned)
1. **`EVAL-AL-09`** (`allergens` match: `allergen`): *"Bakery staff showed clean allergen chart clearly; no peanut contamination risk here."* -> `"no peanut"` was suppressed cleanly in Clause 2, while `"allergen"` fired on informative display noun `"allergen chart"` in Clause 1.
2. **`EVAL-AL-10`** (`allergens` match: `sesame`): *"Freshly roasted sesame oil bottle sealed tight and priced fairly."* -> Standalone allergen noun `"sesame"` fires even in normal culinary SKU purchase reviews.
3. **`EVAL-AL-12`** (`allergens` match: `Moongphali`): *"Moongphali namkeen 200g packet ka rate thoda zyada tha par taste fresh hai."* -> Standalone peanut noun (`moongphali` / `peanut` / `शेंगदाणा`) triggers on benign snack product purchase feedback unless paired with allergy/reaction/mislabel context.
4. **`EVAL-HY-12`** (`hygiene` match: `expired`): *"Loyalty membership card expired ho gaya tha desk pe jaldi renew ho gaya."* -> Hinglish SOV noun-before-verb word order (`membership card expired`) bypasses English auxiliary filter (`membership card (is|was|has|got) expired`).

---

## 5. Mandatory Safety Invariants Verified

Tested explicitly in [`tests/test_policy_guardrail.py`](../../tests/test_policy_guardrail.py) and [`tests/test_routing_and_escalation.py`](../../tests/test_routing_and_escalation.py):
- Every triggered safety item raises **`Disposition.HIGH_SAFETY_REVIEW` at `volume = 1`** even when statistical `(store, issue)` `by_adjusted_q = 0.45` is non-significant.
- Every automated match stays strictly **`VerificationStatus.UNVERIFIED`** with `requires_human_review = True`.
- Policy-domain ownership routes exclusively via configurable `policy_domain_routing` (`Store Ops`, `Merchandising`, `HR`) while preserving original ML `pred_issue` and `pred_severity`.
- Ordinary non-safety negative reviews (`"Sticker shock on prices..."`) route through standard `WATCHLIST`/statistical gates without escalating statistically at `vol=1`.

---

## 6. Remaining Weaknesses & Next Review Needs

1. **Food/Allergen SKU Polysemy (`P = 0.70` on Set 3 allergens):** Raw ingredient terms (`sesame`, `moongphali`, `peanut`, `badam`) cannot distinguish *"bought tasty sesame oil"* from *"undeclared sesame reaction"* via unigram matching alone; Round 2 calibration should inspect whether SKU complaints need co-occurrence (`allergy`/`reaction`/`warning`/`label`/`traces`) vs unconditional matching.
2. **SOV Post-Positional Word Order in Code-Mixed Promotion Phrases (`EVAL-HY-12`):** `"<non-food-noun> expired ho gaya"` without `"is/was"` highlights the need for clean SOV noun-before-expired patterns in Round 2.
3. **Human Native-Speaker & Safety SME Audit Required:** Every `[PROPOSED_MULTILINGUAL_NEEDS_NATIVE_REVIEW]` Devanagari and Tamil entry still lacks human RT-05 validation. Until official Round 2 labels are annotated, claim engineering and context precision/recall improvements strictly on controlled synthetic tests—never as real-world RT-05 performance.
