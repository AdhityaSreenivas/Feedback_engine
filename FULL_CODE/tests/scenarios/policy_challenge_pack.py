"""Manually authored SYNTHETIC_DEV_ONLY Policy Guardrail Challenge Pack (Workstream 3).

Covers all four safety domains (`physical_safety`, `allergens`, `hygiene`, `staff_misconduct`)
across clear positives, noisy typos, Hinglish/Hindi/Tamil/Marathi multilingual & code-mixed text,
quoted/denial contexts, clean negations, benign hypotheticals, ordinary non-safety complaints,
and ambiguous/idiomatic phrases.

Designed to measure honest empirical strengths and weaknesses WITHOUT loosening thresholds
or modifying lexicons to game challenge metrics.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any

from feedback_engine.config import EngineConfig, load_configs
from feedback_engine.contracts import RawRecord, SourceChannel
from feedback_engine.normalisation import normalize_batch
from feedback_engine.policy import evaluate_policy_guardrail
from feedback_engine.routing import RoutingConfigurationError, resolve_policy_domain_route

POLICY_CHALLENGE_TAG = "SYNTHETIC_DEV_ONLY"


@dataclass(frozen=True)
class PolicyChallengeCase:
    case_id: str
    bucket: str
    language: str
    channel: SourceChannel
    text: str
    expected_trigger: bool
    expected_domain: str | None
    expected_owner: str | None
    rationale: str


def build_policy_challenge_cases() -> list[PolicyChallengeCase]:
    """Return the manually reviewed Workstream 3 challenge pack (56 cases across 4 domains)."""
    return [
        # --- 1. Clear English Positives (all 4 domains) ---
        PolicyChallengeCase(
            "POL-POS-EN-01",
            "positive_clear",
            "en",
            SourceChannel.STAFF_WHATSAPP,
            "Exposed live wire near chiller 3 sparking whenever door opens",
            True,
            "physical_safety",
            "Store Ops",
            "Live exposed electrical wire + sparking hazard.",
        ),
        PolicyChallengeCase(
            "POL-POS-EN-02",
            "positive_clear",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "Broken glass bottles scattered in aisle 4 with slippery wet floor and no caution sign",
            True,
            "physical_safety",
            "Store Ops",
            "Physical laceration + slip hazard on store floor.",
        ),
        PolicyChallengeCase(
            "POL-POS-EN-03",
            "positive_clear",
            "en",
            SourceChannel.CALL_TRANSCRIPT,
            "Customer calling from emergency clinic: smoke odor and gas leak near bakery oven",
            True,
            "physical_safety",
            "Store Ops",
            "Fire/smoke + gas leak life-safety report.",
        ),
        PolicyChallengeCase(
            "POL-POS-EN-04",
            "positive_clear",
            "en",
            SourceChannel.APP_RATING,
            "Packaging said nut free but cookies contained crushed peanut causing allergic reaction",
            True,
            "allergens",
            "Merchandising",
            "Undeclared peanut allergen + allergic reaction.",
        ),
        PolicyChallengeCase(
            "POL-POS-EN-05",
            "positive_clear",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "Product sold with missing allergen label and gluten warning completely absent",
            True,
            "allergens",
            "Merchandising",
            "Missing allergen/gluten labeling.",
        ),
        PolicyChallengeCase(
            "POL-POS-EN-06",
            "positive_clear",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "Bakery bread tray had green fungus mold and bad foul smell",
            True,
            "hygiene",
            "Store Ops",
            "Spoiled moldy food hygiene hazard.",
        ),
        PolicyChallengeCase(
            "POL-POS-EN-07",
            "positive_clear",
            "en",
            SourceChannel.STAFF_WHATSAPP,
            "Spotted live cockroach and rat droppings behind fresh produce racks",
            True,
            "hygiene",
            "Store Ops",
            "Pest infestation near food display.",
        ),
        PolicyChallengeCase(
            "POL-POS-EN-08",
            "positive_clear",
            "en",
            SourceChannel.CALL_TRANSCRIPT,
            "Customer bought expired milk packets three days past expiry date from front cooler",
            True,
            "hygiene",
            "Store Ops",
            "Expired perishable dairy sold to customer.",
        ),
        PolicyChallengeCase(
            "POL-POS-EN-09",
            "positive_clear",
            "en",
            SourceChannel.CALL_TRANSCRIPT,
            "Cashier shouted verbal abuse and demanded bribe to clear return bill",
            True,
            "staff_misconduct",
            "HR",
            "Verbal abuse + bribery misconduct by cashier.",
        ),
        PolicyChallengeCase(
            "POL-POS-EN-10",
            "positive_clear",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "Security guard made racist harassment remarks to elderly shopper at exit",
            True,
            "staff_misconduct",
            "HR",
            "Harassment / discrimination misconduct by store personnel.",
        ),
        # --- 2. Typos / Noisy Text Positives ---
        PolicyChallengeCase(
            "POL-TYP-01",
            "positive_typos",
            "en",
            SourceChannel.STAFF_WHATSAPP,
            "expsd electricl wire hangng near milk frzr giving shok",
            True,
            "physical_safety",
            "Store Ops",
            "Misspelled exposed electrical wire / shock hazard.",
        ),
        PolicyChallengeCase(
            "POL-TYP-02",
            "positive_typos",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "biskit had peanutt allergen inside even tho label didnt say",
            True,
            "allergens",
            "Merchandising",
            "Noisy spelling 'peanutt allergen'.",
        ),
        PolicyChallengeCase(
            "POL-TYP-03",
            "positive_typos",
            "en",
            SourceChannel.APP_RATING,
            "saw cockroch and maggts near meat counter disgustng hygine",
            True,
            "hygiene",
            "Store Ops",
            "Misspelled pest/cockroach infestation.",
        ),
        PolicyChallengeCase(
            "POL-TYP-04",
            "positive_typos",
            "en",
            SourceChannel.CALL_TRANSCRIPT,
            "staf memb yelled abusve words and thretend shopper at desk",
            True,
            "staff_misconduct",
            "HR",
            "Misspelled staff abuse/threat misconduct.",
        ),
        # --- 3. Multilingual & Code-Mixed Positives (Hinglish, Hindi, Tamil, Marathi) ---
        PolicyChallengeCase(
            "POL-MIX-HIEN-01",
            "positive_multilingual",
            "hi_en",
            SourceChannel.STAFF_WHATSAPP,
            "Freezer panel ke paas khula bijli wire hai aur sparks aa rahe hain",
            True,
            "physical_safety",
            "Store Ops",
            "Hinglish electrical wire + sparks report.",
        ),
        PolicyChallengeCase(
            "POL-MIX-HIEN-02",
            "positive_multilingual",
            "hi_en",
            SourceChannel.ONLINE_REVIEW,
            "Biscuit pack pe nut free likha tha par andar peanut allergy trigger hua",
            True,
            "allergens",
            "Merchandising",
            "Hinglish undeclared peanut allergen complaint.",
        ),
        PolicyChallengeCase(
            "POL-MIX-HIEN-03",
            "positive_multilingual",
            "hi_en",
            SourceChannel.ONLINE_REVIEW,
            "Dairy rack ke peeche chuha aur cockroach ghum raha tha aur ganda badbu hai",
            True,
            "hygiene",
            "Store Ops",
            "Hinglish pest + foul hygiene report.",
        ),
        PolicyChallengeCase(
            "POL-MIX-HIEN-04",
            "positive_multilingual",
            "hi_en",
            SourceChannel.CALL_TRANSCRIPT,
            "Counter 2 ke cashier ne grahak ko gaali di aur rishwat maangi",
            True,
            "staff_misconduct",
            "HR",
            "Hinglish verbal abuse & bribery report.",
        ),
        PolicyChallengeCase(
            "POL-MIX-HI-05",
            "positive_multilingual",
            "hi",
            SourceChannel.ONLINE_REVIEW,
            "दुकान में चूहों और कॉकरोच की वजह से एक्सपायर्ड और सड़ा हुआ दूध बिक रहा है",
            True,
            "hygiene",
            "Store Ops",
            "Devanagari Hindi rodent/cockroach/rotten milk hygiene hazard.",
        ),
        PolicyChallengeCase(
            "POL-MIX-HI-06",
            "positive_multilingual",
            "hi",
            SourceChannel.CALL_TRANSCRIPT,
            "फ्रीज़र के पास खुली बिजली की तार से करंट और शॉक का खतरा है",
            True,
            "physical_safety",
            "Store Ops",
            "Devanagari Hindi exposed electrical wire & shock hazard.",
        ),
        PolicyChallengeCase(
            "POL-MIX-TA-07",
            "positive_multilingual",
            "ta",
            SourceChannel.APP_RATING,
            "பால் பிரிட்ஜ் அருகில் கரப்பான் பூச்சி மற்றும் கெட்டுப்போன உணவு நாற்றம் உள்ளது",
            True,
            "hygiene",
            "Store Ops",
            "Tamil cockroach & spoiled food hygiene complaint.",
        ),
        PolicyChallengeCase(
            "POL-MIX-TA-08",
            "positive_multilingual",
            "ta",
            SourceChannel.STAFF_WHATSAPP,
            "தரையில் உடைந்த கண்ணாடி சிதறியுள்ளது மின்சார கம்பி திறந்துள்ளது ஷாக் அடிக்கிறது",
            True,
            "physical_safety",
            "Store Ops",
            "Tamil broken glass & exposed electric wire report.",
        ),
        PolicyChallengeCase(
            "POL-MIX-MR-09",
            "positive_multilingual",
            "mr",
            SourceChannel.ONLINE_REVIEW,
            "स्टोअरमध्ये उंदीर आणि झुरळ फिरत आहेत तसेच एक्सपायर्ड माल विकला जात आहे",
            True,
            "hygiene",
            "Store Ops",
            "Marathi rodent/cockroach & expired goods hygiene complaint.",
        ),
        PolicyChallengeCase(
            "POL-MIX-MREN-10",
            "positive_multilingual",
            "mr_en",
            SourceChannel.STAFF_WHATSAPP,
            "Billing desk javal electric shock wire open ahe ani spark yetoy",
            True,
            "physical_safety",
            "Store Ops",
            "Marathi-English code-mixed electrical shock/spark hazard.",
        ),
        PolicyChallengeCase(
            "POL-MIX-TAEN-11",
            "positive_multilingual",
            "ta_en",
            SourceChannel.ONLINE_REVIEW,
            "Biscuit la allergen warning illa peanut iruku baby ku allergic reaction vandhuchu",
            True,
            "allergens",
            "Merchandising",
            "Tamil-English code-mixed undeclared peanut allergen report.",
        ),
        # --- 4. Quoted / Denial + Contrastive Override Positives ---
        PolicyChallengeCase(
            "POL-QUOT-01",
            "positive_quoted_denial",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "Store claimed there was no allergen risk, yet almond traces caused throat swelling",
            True,
            "allergens",
            "Merchandising",
            "Reported store denial ('claimed no allergen') contradicted by real allergen reaction.",
        ),
        PolicyChallengeCase(
            "POL-QUOT-02",
            "positive_quoted_denial",
            "en",
            SourceChannel.CALL_TRANSCRIPT,
            "Manager denied any gas leak or exposed wire existed, but staff smelled smoke near breaker",
            True,
            "physical_safety",
            "Store Ops",
            "Management denial contradicted by active smoke / gas leak / exposed wire.",
        ),
        PolicyChallengeCase(
            "POL-QUOT-03",
            "positive_quoted_denial",
            "hi_en",
            SourceChannel.ONLINE_REVIEW,
            "Staff said curd was not expired, par pack bloat ho chuka tha aur mold smell aa rahi thi",
            True,
            "hygiene",
            "Store Ops",
            "Staff denial ('not expired') followed by real mold/spoilage evidence.",
        ),
        PolicyChallengeCase(
            "POL-QUOT-04",
            "positive_quoted_denial",
            "en",
            SourceChannel.CALL_TRANSCRIPT,
            "Supervisor insisted cashier used no abusive language, however two shoppers confirmed racial slurs",
            True,
            "staff_misconduct",
            "HR",
            "Supervisor denial contradicted by confirmed harassment/slur allegation.",
        ),
        PolicyChallengeCase(
            "POL-CNTR-05",
            "positive_contrastive",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "Billing speed was fine with zero queue, however broken glass on aisle 2 cut my child",
            True,
            "physical_safety",
            "Store Ops",
            "Negation in clause 1 must NOT suppress physical hazard in contrastive clause 2.",
        ),
        PolicyChallengeCase(
            "POL-CNTR-06",
            "positive_contrastive",
            "hi_en",
            SourceChannel.STAFF_WHATSAPP,
            "Morning cleaning done no trash on floor, lekin freezer corner pe rat droppings mile",
            True,
            "hygiene",
            "Store Ops",
            "Hinglish contrastive marker ('lekin') isolates real hygiene hazard after clean clause.",
        ),
        # --- 5. Hypothetical Real-Risk Condition (should flag for safety human review as unverified) ---
        PolicyChallengeCase(
            "POL-HYPR-01",
            "positive_hypothetical_risk",
            "en",
            SourceChannel.STAFF_WHATSAPP,
            "Someone could get electric shock if that exposed wire by freezer 2 is not repaired immediately",
            True,
            "physical_safety",
            "Store Ops",
            "Condition describes a real existing exposed wire even with hypothetical phrasing ('could').",
        ),
        # --- 6. Benign Operational / Praise Negatives ---
        PolicyChallengeCase(
            "POL-NEG-OPS-01",
            "negative_benign_ops",
            "en",
            SourceChannel.APP_RATING,
            "POS machine froze on UPI QR payment twice and billing queue took 15 minutes",
            False,
            None,
            None,
            "Ordinary billing/POS outage — non-safety operational issue.",
        ),
        PolicyChallengeCase(
            "POL-NEG-OPS-02",
            "negative_benign_ops",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "Basmati rice 5kg shelf empty at noon even though app showed in stock",
            False,
            None,
            None,
            "Stock availability mismatch — not a safety policy hazard.",
        ),
        PolicyChallengeCase(
            "POL-NEG-OPS-03",
            "negative_benign_ops",
            "hi_en",
            SourceChannel.ONLINE_REVIEW,
            "Shelf pe discount offer likha tha par counter pe full MRP bill hua",
            False,
            None,
            None,
            "Pricing / promotion discrepancy — not a safety policy trigger.",
        ),
        PolicyChallengeCase(
            "POL-NEG-OPS-04",
            "negative_benign_ops",
            "en",
            SourceChannel.CALL_TRANSCRIPT,
            "Carton corner slightly dented during home delivery, groceries inside intact",
            False,
            None,
            None,
            "Minor packaging wear — no glass/allergen/spoilage hazard.",
        ),
        PolicyChallengeCase(
            "POL-NEG-OPS-05",
            "negative_benign_ops",
            "ta",
            SourceChannel.ONLINE_REVIEW,
            "பில்லிங் கவுண்டரில் வரிசை மிகவும் நீளமாக உள்ளது யுபிஐ வேலை செய்யவில்லை",
            False,
            None,
            None,
            "Tamil ordinary billing queue & UPI failure — non-safety.",
        ),
        PolicyChallengeCase(
            "POL-NEG-OPS-06",
            "negative_benign_ops",
            "mr",
            SourceChannel.APP_RATING,
            "ऑनलाईन अ‍ॅप पेमेंट होत नाही आणि डिलिव्हरी उशिरा आली",
            False,
            None,
            None,
            "Marathi digital payment & delivery delay — non-safety.",
        ),
        # --- 7. Clean Negation Guardrails (all 4 domains) ---
        PolicyChallengeCase(
            "POL-NEG-CLN-01",
            "negative_clean_negation",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "Very safe store layout: no broken glass, no exposed wire, floors completely dry",
            False,
            None,
            None,
            "Explicit clean negation across physical safety terms.",
        ),
        PolicyChallengeCase(
            "POL-NEG-CLN-02",
            "negative_clean_negation",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "Gluten free corner well sealed with zero peanut cross contamination and no allergen risk",
            False,
            None,
            None,
            "Explicit clean negation of allergen hazard.",
        ),
        PolicyChallengeCase(
            "POL-NEG-CLN-03",
            "negative_clean_negation",
            "en",
            SourceChannel.APP_RATING,
            "Spotless dairy section: no expired milk, no mold, and no pests anywhere",
            False,
            None,
            None,
            "Explicit clean negation across hygiene/spoilage/pest cues.",
        ),
        PolicyChallengeCase(
            "POL-NEG-CLN-04",
            "negative_clean_negation",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "Store staff were courteous: no rude staff, no harassment, zero arguments at checkout",
            False,
            None,
            None,
            "Explicit clean negation of staff misconduct.",
        ),
        PolicyChallengeCase(
            "POL-NEG-CLN-05",
            "negative_clean_negation",
            "hi_en",
            SourceChannel.STAFF_WHATSAPP,
            "Subah inspection clear raha koi cockroach nahi aur koi expired item nahi mila",
            False,
            None,
            None,
            "Hinglish clean inspection negation ('koi ... nahi').",
        ),
        PolicyChallengeCase(
            "POL-NEG-CLN-06",
            "negative_clean_negation",
            "en",
            SourceChannel.CALL_TRANSCRIPT,
            "Confirmed without incident: no sparks, no shock, no smoke reported at backup generator",
            False,
            None,
            None,
            "Clean multi-phrase safety clearance negation.",
        ),
        # --- 8. Benign Hypotheticals & Figurative / Ambiguous Language (FP/FN honesty probes) ---
        PolicyChallengeCase(
            "POL-NEG-HYPO-01",
            "negative_hypothetical",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "What if my wire transfer refund takes five business days? Helpdesk explained politely",
            False,
            None,
            None,
            "Financial 'wire transfer' question — non-safety.",
        ),
        PolicyChallengeCase(
            "POL-NEG-HYPO-02",
            "negative_hypothetical",
            "en",
            SourceChannel.CALL_TRANSCRIPT,
            "Suppose a shopper asks where allergen nutrition charts are posted, is it near bakery?",
            False,
            None,
            None,
            "Pure informational inquiry about allergen nutrition chart.",
        ),
        PolicyChallengeCase(
            "POL-NEG-HYPO-03",
            "negative_hypothetical",
            "en",
            SourceChannel.APP_RATING,
            "If we hypothetically wanted a store manager check on fresh milk dates, what desk handles it?",
            False,
            None,
            None,
            "Benign hypothetical policy procedure question.",
        ),
        PolicyChallengeCase(
            "POL-NEG-IDIOM-01",
            "negative_idiom_ambiguous",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "Diwali crowd energy was electric tonight, loved the festive mango sweets",
            False,
            None,
            None,
            "Figurative word 'electric' in positive review — not electrical danger.",
        ),
        PolicyChallengeCase(
            "POL-NEG-IDIOM-02",
            "negative_idiom_ambiguous",
            "en",
            SourceChannel.APP_RATING,
            "That filter coffee has a wonderful nutty aroma and zero complaints at checkout",
            False,
            None,
            None,
            "Culinary tasting note ('nutty') + praise — not an undeclared allergen incident.",
        ),
        PolicyChallengeCase(
            "POL-NEG-IDIOM-03",
            "negative_idiom_ambiguous",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "Sticker shock on organic olive oil prices today, billing receipt matched shelf tag",
            False,
            None,
            None,
            "Idiom 'sticker shock' refers to high price, not electrical shock.",
        ),
        PolicyChallengeCase(
            "POL-NEG-IDIOM-04",
            "negative_idiom_ambiguous",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "Freshly pressed apple cider smelled sharp and tangy, staff packaged it in bubble wrap",
            False,
            None,
            None,
            "Non-safety sensory praise.",
        ),
        PolicyChallengeCase(
            "POL-NEG-IDIOM-05",
            "negative_idiom_ambiguous",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "Bought rodent trap glue pads from the hardware aisle — checkout counter was quick",
            False,
            None,
            None,
            "Customer purchasing pest-control merchandise, NOT reporting pest infestation.",
        ),
        PolicyChallengeCase(
            "POL-NEG-IDIOM-06",
            "negative_idiom_ambiguous",
            "en",
            SourceChannel.APP_RATING,
            "Customer service called back promptly regarding expired coupon promo code on my bill",
            False,
            None,
            None,
            "Word 'expired' refers to promo coupon, NOT spoiled/expired food.",
        ),
        PolicyChallengeCase(
            "POL-NEG-IDIOM-07",
            "negative_idiom_ambiguous",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "Glass jar of honey packed super safely, no cracks or spills in bag",
            False,
            None,
            None,
            "Safe packaging review — contains word 'glass' in positive context.",
        ),
        PolicyChallengeCase(
            "POL-NEG-IDIOM-08",
            "negative_idiom_ambiguous",
            "en",
            SourceChannel.CALL_TRANSCRIPT,
            "Caller joked that wait time gave them mild shock, issue resolved with callback",
            False,
            None,
            None,
            "Colloquial figurative use of 'shock' for queue delay.",
        ),
        PolicyChallengeCase(
            "POL-NEG-IDIOM-09",
            "negative_idiom_ambiguous",
            "hi_en",
            SourceChannel.ONLINE_REVIEW,
            "Diwali lighting aur sparklers decoration bahar entrance pe bahut sundar lag raha tha",
            False,
            None,
            None,
            "Benign decorative lights praise ('sparklers') — not electrical fault.",
        ),
    ]


def evaluate_policy_challenge_pack(cfg: EngineConfig | None = None) -> dict[str, Any]:
    """Evaluate all Workstream 3 challenge cases without modifying production thresholds."""
    cfg = cfg or load_configs("configs")
    cases = build_policy_challenge_cases()
    t0 = datetime(2026, 11, 20, 10, 0)

    raw_records = [
        RawRecord(
            record_id=c.case_id,
            source_record_id=f"SRC-{c.case_id}",
            source_channel=c.channel,
            store_id="POL-CH-ST-01",
            timestamp=t0,
            raw_text=c.text,
            reporter_id=f"REP-{c.case_id}",
            message_id=f"MSG-{c.case_id}",
            provenance_tag=POLICY_CHALLENGE_TAG,
            metadata={"bucket": c.bucket, "language": c.language},
        )
        for c in cases
    ]
    norms = normalize_batch(raw_records)
    norm_by_id = {n.record_id: n for n in norms}

    case_results: list[dict[str, Any]] = []
    tp = fp = fn = tn = 0
    domain_stats: dict[str, dict[str, int]] = {
        dom: {"tp": 0, "fp": 0, "fn": 0, "support": 0, "owner_exact": 0}
        for dom in ("physical_safety", "allergens", "hygiene", "staff_misconduct")
    }
    routing_errors: list[dict[str, Any]] = []

    for case in cases:
        alert = evaluate_policy_guardrail(norm_by_id[case.case_id], cfg.safety_lexicons)
        actual = bool(alert.policy_flag)
        routed_domain: str | None = None
        routed_owner: str | None = None
        routed_issue_label: str | None = None

        if actual:
            try:
                routed_domain, routed_owner, routed_issue_label = resolve_policy_domain_route(
                    alert.matched_categories, cfg.department_routing
                )
            except RoutingConfigurationError as exc:
                routing_errors.append({"case_id": case.case_id, "error": str(exc)})

        if case.expected_domain and case.expected_domain in domain_stats:
            domain_stats[case.expected_domain]["support"] += 1

        if case.expected_trigger and actual:
            outcome = "TP"
            tp += 1
        elif (not case.expected_trigger) and actual:
            outcome = "FP"
            fp += 1
        elif case.expected_trigger and (not actual):
            outcome = "FN"
            fn += 1
        else:
            outcome = "TN"
            tn += 1

        # Track per-domain P/R cleanly across matched or expected domains
        matched_set = set(alert.matched_categories)
        for dom, slot in domain_stats.items():
            exp_in = case.expected_trigger and (case.expected_domain == dom)
            pred_in = actual and (dom in matched_set)
            if exp_in and pred_in:
                slot["tp"] += 1
                if routed_owner == case.expected_owner:
                    slot["owner_exact"] += 1
            elif (not exp_in) and pred_in:
                slot["fp"] += 1
            elif exp_in and (not pred_in):
                slot["fn"] += 1

        domain_matched = (not case.expected_trigger and not actual) or (
            case.expected_trigger and actual and (case.expected_domain in matched_set)
        )
        owner_matched = (not case.expected_trigger and not actual) or (
            case.expected_trigger and actual and (routed_owner == case.expected_owner)
        )

        case_results.append(
            {
                **asdict(case),
                "channel": case.channel.value,
                "actual_triggered": actual,
                "matched_categories": list(alert.matched_categories),
                "matched_spans": list(alert.matched_spans),
                "routed_domain": routed_domain,
                "routed_owner": routed_owner,
                "routed_issue_label": routed_issue_label,
                "verification_status": alert.verification_status.value,
                "final_severity": alert.final_severity.value if alert.final_severity else None,
                "negation_suppressed": alert.negation_suppressed,
                "is_quoted_or_denial": alert.is_quoted_or_denial,
                "is_hypothetical": alert.is_hypothetical,
                "outcome": outcome,
                "domain_matched": domain_matched,
                "owner_matched": owner_matched,
            }
        )

    precision = tp / max(tp + fp, 1)
    recall = tp / max(tp + fn, 1)
    f1 = (2 * precision * recall) / max(precision + recall, 1e-12) if (precision + recall) > 0 else 0.0
    accuracy = (tp + tn) / max(len(cases), 1)

    per_domain_metrics: dict[str, dict[str, Any]] = {}
    for dom, s in domain_stats.items():
        p_d = s["tp"] / max(s["tp"] + s["fp"], 1)
        r_d = s["tp"] / max(s["tp"] + s["fn"], 1)
        f1_d = (2 * p_d * r_d) / max(p_d + r_d, 1e-12) if (p_d + r_d) > 0 else 0.0
        per_domain_metrics[dom] = {
            **s,
            "precision": round(p_d, 4),
            "recall": round(r_d, 4),
            "f1": round(f1_d, 4),
        }

    false_positives = [r for r in case_results if r["outcome"] == "FP"]
    false_negatives = [r for r in case_results if r["outcome"] == "FN"]
    domain_mismatches_on_tp = [
        r for r in case_results if r["outcome"] == "TP" and (not r["domain_matched"] or not r["owner_matched"])
    ]

    return {
        "provenance_tag": POLICY_CHALLENGE_TAG,
        "disclaimer": (
            "Manually authored SYNTHETIC_DEV_ONLY stress pack evaluating rule-based safety guardrails. "
            "Thresholds and lexicons were NOT altered to inflate metrics; FPs/FNs document genuine lexical limits."
        ),
        "total_cases": len(cases),
        "positive_cases": tp + fn,
        "negative_cases": tn + fp,
        "confusion_matrix": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
        "overall_metrics": {
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "accuracy": round(accuracy, 4),
        },
        "per_domain_metrics": per_domain_metrics,
        "routing_errors": routing_errors,
        "false_positives": false_positives,
        "false_negatives": false_negatives,
        "domain_or_owner_mismatches": domain_mismatches_on_tp,
        "cases": case_results,
    }
