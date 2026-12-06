# Policy Guardrail Challenge Pack Evaluation Results (`SYNTHETIC_DEV_ONLY`)

> **Provenance & Scope Notice (`SYNTHETIC_DEV_ONLY`):** Every record in this challenge evaluation is a manually authored `SYNTHETIC_DEV_ONLY` stress test case. Rule thresholds, lexicons (`configs/safety_lexicons.yaml`), and `guardrail.py` matching logic were **not** tuned or relaxed to fit these test examples. Both strong matches and genuine false-positive / false-negative failure modes are reported verbatim below.

---

## 1. Challenge Pack Design (`56` Cases Across `4` Domains & `9` Context Slices)

Implemented cleanly in [`tests/scenarios/policy_challenge_pack.py`](../../tests/scenarios/policy_challenge_pack.py) and runnable via:

```bash
.venv/bin/python scripts/run_policy_challenge.py --json-out outputs/benchmarks/policy_challenge_results.json
.venv/bin/pytest -v tests/scenarios/test_policy_challenge.py
```

| Slice / Bucket | Cases | Purpose |
|---|---:|---|
| `positive_clear` | 10 | Unambiguous English hazards across all 4 policy domains (`physical_safety`, `allergens`, `hygiene`, `staff_misconduct`) |
| `positive_typos` | 4 | Typing noise / noisy spellings (RapidFuzz `>= 88` ratio stress) |
| `positive_multilingual` | 11 | Hinglish (`hi_en`), Marathi-English (`mr_en`), Tamil-English (`ta_en`), pure Devanagari Hindi (`hi`), Marathi (`mr`), and Tamil (`ta`) hazards |
| `positive_quoted_denial` | 4 | Staff/manager denials followed by active hazard claims |
| `positive_contrastive` | 2 | Clean clause negated first, contrasted with hazard (`however`, Hinglish `lekin`) |
| `positive_hypothetical_risk` | 1 | Hypothetical framing over an existing physical hazard (`"could get electric shock if that exposed wire... is not repaired"`) |
| `negative_benign_ops` | 6 | Ordinary operational complaints (POS/UPI, stockout, pricing, packaging) across EN, Hinglish, Tamil, Marathi |
| `negative_clean_negation` | 6 | Explicit safety clearance statements across all 4 domains (`"no broken glass"`, `"no allergen risk"`, `"koi cockroach nahi"`, etc.) |
| `negative_hypothetical` | 3 | Benign financial/informational hypotheticals (`"wire transfer"`, `"allergen nutrition charts"`, `"milk dates"`) |
| `negative_idiom_ambiguous` | 9 | Figurative / benign homonyms (`"electric"`, `"nutty"`, `"sticker shock"`, `"rodent trap"`, `"expired coupon"`, `"sparklers"`) |
| **Total** | **56** | **32 expected positive triggers, 24 expected negative non-triggers** |

---

## 2. Aggregate & Per-Domain Confusion Metrics

Measured without altering production configuration:

- **Overall Confusion Matrix (`N = 56`):** `TP = 20`, `FP = 6`, `FN = 12`, `TN = 18`
- **Precision:** `0.7692` (`20 / 26`)
- **Recall:** `0.6250` (`20 / 32`)
- **F1:** `0.6897`
- **Accuracy:** `0.6786` (`38 / 56`)
- **Routing Integrity Errors:** `0` (`20 / 20` triggered true positives routed strictly to their configured `policy_domain_routing` owner as `VerificationStatus.UNVERIFIED`)

| Policy Domain | Expected Positive Support | TP | FP | FN | Precision | Recall | F1 | Routed Owner (`department_routing.yaml`) | Owner Match Rate (on TP) |
|---|---:|---:|---:|---:|---:|---:|---:|---|---:|
| `physical_safety` | 11 | 6 | 3 | 5 | `0.6667` | `0.5455` | `0.6000` | `Store Ops` | `6/6` (`100%`) |
| `allergens` | 6 | 4 | 1 | 2 | `0.8000` | `0.6667` | `0.7273` | `Merchandising` | `4/4` (`100%`) |
| `hygiene` | 10 | 6 | 2 | 4 | `0.7500` | `0.6000` | `0.6667` | `Store Ops` | `6/6` (`100%`) |
| `staff_misconduct` | 5 | 4 | 0 | 1 | `1.0000` | `0.8000` | `0.8889` | `HR` | `4/4` (`100%`) |

---

## 3. Clean Negations, Quoted Denials & Hypothetical Handling

- **Clean Negation Guardrail:** `6 / 6` cases in `negative_clean_negation` were suppressed (`policy_flag = False`, `negation_suppressed = True`), covering EN and Hinglish (`"koi cockroach nahi aur koi expired item nahi mila"`).
- **Quoted Denial Override:** Works cleanly when wording matches configured `quoted_or_denial_cues` (e.g., `POL-QUOT-03`: `"Staff said curd was not expired..."` -> `is_quoted_or_denial = True`, `policy_flag = True`), and on multi-clause contradictions where `"denied"` doesn't trigger clause negation (`POL-QUOT-02`). Fails on unconfigured denial paraphrases when paired with `"no"` (`POL-QUOT-01`, `POL-QUOT-04`).
- **Verification Discipline:** All `26` fired alerts (20 TP + 6 FP) carry `verification_status = UNVERIFIED` and `final_severity = HIGH` for human specialist verification—confirming alerts are treated as triage candidates rather than confirmed incidents.

---

## 4. Honest Error Analysis: Every False Positive (`6`) & False Negative (`12`)

### 4.1 False Positives (`6 / 24` Negative Cases)

| Case ID | Input Text (Truncated) | Matched Span(s) | Routed Domain -> Owner | Root Cause Limitation |
|---|---|---|---|---|
| `POL-NEG-HYPO-02` | `"Suppose a shopper asks where allergen nutrition charts are posted..."` | `allergen` | `allergens -> Merchandising` | Word `"suppose"` is absent from `hypothetical_cues`, and policy mode intentionally flags non-negated hazard terms for human verification rather than suppressing informational queries. |
| `POL-NEG-IDIOM-03` | `"Sticker shock on organic olive oil prices today..."` | `shock` | `physical_safety -> Store Ops` | Unigram token `"shock"` matches without electrical/injury context disambiguation. |
| `POL-NEG-IDIOM-05` | `"Bought rodent trap glue pads from the hardware aisle..."` | `rodent` | `hygiene -> Store Ops` | Unigram `"rodent"` matches SKU purchase descriptions (`rodent trap`). |
| `POL-NEG-IDIOM-06` | `"Customer service called back promptly regarding expired coupon promo code..."` | `expired` | `hygiene -> Store Ops` | Unigram `"expired"` matches promotional coupon complaints rather than perishable goods. |
| `POL-NEG-IDIOM-08` | `"Caller joked that wait time gave them mild shock..."` | `shock` | `physical_safety -> Store Ops` | Colloquial/figurative use of `"shock"`. |
| `POL-NEG-IDIOM-09` | `"Diwali lighting aur sparklers decoration bahar entrance pe..."` | `sparklers` | `physical_safety -> Store Ops` | Prefix/stem rule on `"spark"` matches benign noun `"sparklers"`. |

### 4.2 False Negatives (`12 / 32` Positive Cases)

| Case ID | Input Text | Expected Domain | Root Cause Limitation |
|---|---|---|---|
| `POL-POS-EN-02` | `"Broken glass bottles scattered in aisle 4 with slippery wet floor and no caution sign"` | `physical_safety` | **Clause-wide negation over-suppression:** `"no"` before `"caution sign"` suppresses `"broken glass"` in the same unpunctuated conjunction clause (`negation_suppressed = True`). |
| `POL-HYPR-01` | `"Someone could get electric shock if that exposed wire by freezer 2 is not repaired immediately"` | `physical_safety` | **Clause-wide negation over-suppression:** `"is not"` (before `"repaired"`) suppresses `"electric shock"` and `"exposed wire"` in the same clause. |
| `POL-MIX-TAEN-11` | `"Biscuit la allergen warning illa peanut iruku baby ku allergic reaction vandhuchu"` | `allergens` | **Clause-wide negation over-suppression:** Tamil negation `"illa"` (negating `"allergen warning"`) suppresses `"peanut"` and `"allergic"` across the entire sentence. |
| `POL-QUOT-01` | `"Store claimed there was no allergen risk, yet almond traces caused throat swelling"` | `allergens` | Paraphrased denial (`"claimed there was no"` vs exact cue `"claimed no"`) fails `is_quoted_or_denial`, while `"almond traces"`/`"throat swelling"` aren't in the second clause lexicon. |
| `POL-QUOT-04` | `"Supervisor insisted cashier used no abusive language, however two shoppers confirmed racial slurs"` | `staff_misconduct` | `"insisted ... used no"` misses `quoted_or_denial_cues`, and plural `"slurs"` doesn't match `"slur"` / `"racist"`. |
| `POL-TYP-01` | `"expsd electricl wire hangng near milk frzr giving shok"` | `physical_safety` | Severe 4-character abbreviation/typo (`"shok"`, `"electricl"`) falls below RapidFuzz `similarity_threshold = 88`. |
| `POL-CNTR-06` | `"Morning cleaning done no trash on floor, lekin freezer corner pe rat droppings mile"` | `hygiene` | Hinglish `"rat droppings"` misses because `"rat"` is length `< 5` and not listed as a standalone stem (`"rat droppings"` phrase absent; `"rodent"`/`"chuha"` present). |
| `POL-MIX-HI-05` | Native Devanagari Hindi pest + spoiled milk complaint | `hygiene` | Lexicons cover EN + Romanized Hinglish/TA/MR; native Devanagari safety keywords are not indexed in `safety_lexicons.yaml`. |
| `POL-MIX-HI-06` | Native Devanagari Hindi exposed wire + shock complaint | `physical_safety` | Native Devanagari script limitation (non-Romanized text). |
| `POL-MIX-TA-07` | Native Tamil cockroach + spoiled food complaint | `hygiene` | Native Tamil script limitation (`TAMIL_SCRIPT` without English loanwords). |
| `POL-MIX-TA-08` | Native Tamil broken glass + exposed wire complaint | `physical_safety` | Native Tamil script limitation. |
| `POL-MIX-MR-09` | Native Devanagari Marathi rodent/cockroach + expired goods complaint | `hygiene` | Native Marathi Devanagari script limitation. |

---

## 5. Actionable Recommendations for Round 2 Safety Engineering (Unmodified Here)

1. **Sentence/conjunction scoping for negation:** Narrow negation lookahead/lookbehind to ~3–5 tokens (`no <hazard>` / `without <hazard>`) instead of muting an entire comma clause (`"broken glass ... and no caution sign"`).
2. **Native Devanagari & Tamil keyword additions:** When Round 2 data arrives, populate script-native hazard terms (e.g., `कॉकरोच`, `चूहा`, `உடைந்த கண்ணாடி`, `கரப்பான்`, `उंदीर`) in `configs/safety_lexicons.yaml` without code changes.
3. **Context-aware negative stoplists:** Suppress well-known benign collocations (`"wire transfer"`, `"sticker shock"`, `"expired coupon"`, `"rodent trap"`) cleanly in config while keeping safety defaults conservative.
4. **Expanded denial pattern matching:** Support flexible regex (`claimed.*no`, `insisted.*no`) for `quoted_or_denial_cues` rather than fixed contiguous substrings.
