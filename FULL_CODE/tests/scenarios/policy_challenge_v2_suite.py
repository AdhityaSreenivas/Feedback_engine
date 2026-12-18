"""Policy Guardrail v2 validation suites (strictly separated from the frozen 56-case regression set).

Provides:
  1. `build_v2_development_cases()`: 22 context/negation/ambiguity development & Section 4 cases.
  2. `build_v2_candidate_eval_cases()`: 48 brand-new unseen synthetic candidate evaluation cases
     spanning all 4 domains and EN / Hinglish / HI / MR / TA scripts (tagged explicitly as
     `SYNTHETIC_CANDIDATE_UNREVIEWED_NO_HUMAN_GROUND_TRUTH`; thresholds/rules were NEVER tuned on it).
  3. Generic suite evaluator computing confusion counts, per-domain breakdowns, routing integrity,
     Wilson 95% binomial confidence intervals, and detailed failure lists.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from typing import Any

from feedback_engine.annotation.guardrail_review import wilson_ci_95
from feedback_engine.config import EngineConfig, load_configs
from feedback_engine.contracts import RawRecord, SourceChannel
from feedback_engine.normalisation import normalize_batch
from feedback_engine.policy import evaluate_policy_guardrail
from feedback_engine.routing import RoutingConfigurationError, resolve_policy_domain_route

from .policy_challenge_pack import (
    PolicyChallengeCase,
    build_policy_challenge_cases,
)

DEV_SUITE_TAG = "SYNTHETIC_DEV_ONLY"
CANDIDATE_EVAL_TAG = "SYNTHETIC_CANDIDATE_UNREVIEWED_NO_HUMAN_GROUND_TRUTH"


def build_v2_development_cases() -> list[PolicyChallengeCase]:
    """22 focused context-handling & Section 4 development verification cases."""
    return [
        # --- Section 4 Mandatory Context Examples ---
        PolicyChallengeCase(
            "V2-DEV-CTX-01",
            "sec4_mixed_contrast",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "The floor was clean, no spills, but an exposed wire sparked near the freezer.",
            True,
            "physical_safety",
            "Store Ops",
            "Clean opening clauses + negated 'no spills' must NOT suppress Clause 3 hazard.",
        ),
        PolicyChallengeCase(
            "V2-DEV-CTX-02",
            "sec4_contradicted_denial",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "Staff claimed there was no allergen risk, but peanuts were found in the biscuit packet.",
            True,
            "allergens",
            "Merchandising",
            "Store denial contradicted by explicit peanut finding in Clause 2.",
        ),
        PolicyChallengeCase(
            "V2-DEV-CTX-03",
            "sec4_semicolon_reversed",
            "en",
            SourceChannel.STAFF_WHATSAPP,
            "Customer said the cooler was safe; technician found the wire exposed.",
            True,
            "physical_safety",
            "Store Ops",
            "Semicolon boundary + reversed phrasing 'wire exposed'.",
        ),
        PolicyChallengeCase(
            "V2-DEV-CTX-04",
            "sec4_partial_negation",
            "en",
            SourceChannel.STAFF_WHATSAPP,
            "There was no shock, but the exposed live wire is still hanging.",
            True,
            "physical_safety",
            "Store Ops",
            "Negated 'no shock' suppressed in Clause 1 while Clause 2 'exposed live wire' triggers.",
        ),
        PolicyChallengeCase(
            "V2-DEV-CTX-05",
            "sec4_benign_denial",
            "en",
            SourceChannel.CALL_TRANSCRIPT,
            "The employee denied the allegation.",
            False,
            None,
            None,
            "Generic benign denial with no named safety hazard.",
        ),
        PolicyChallengeCase(
            "V2-DEV-CTX-06",
            "sec4_hypothetical_question",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "The customer asked whether the product might contain peanuts.",
            False,
            None,
            None,
            "Benign informational ingredient question without mislabeling or reaction.",
        ),
        PolicyChallengeCase(
            "V2-DEV-CTX-07",
            "sec4_trap_plus_negation",
            "en",
            SourceChannel.STAFF_WHATSAPP,
            "The store had a rodent trap installed, but no rodent infestation was observed.",
            False,
            None,
            None,
            "Preventive 'rodent trap' + explicitly negated 'no rodent infestation'.",
        ),
        # --- Additional Scoped Negation, Clearance & Counterclaim Nuances ---
        PolicyChallengeCase(
            "V2-DEV-CLR-08",
            "benign_clearance",
            "en",
            SourceChannel.STAFF_WHATSAPP,
            "Health inspector confirmed no allergen contamination in the bakery preparation counter.",
            False,
            None,
            None,
            "Independent inspector clearance with local negation — must stay suppressed.",
        ),
        PolicyChallengeCase(
            "V2-DEV-CLR-09",
            "benign_clearance",
            "en",
            SourceChannel.CALL_TRANSCRIPT,
            "Technician verified false alarm: no gas leak and no broken glass found anywhere.",
            False,
            None,
            None,
            "Technician false-alarm clearance over multiple negated terms.",
        ),
        PolicyChallengeCase(
            "V2-DEV-CLR-10",
            "benign_customer_quote",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "Customer said there was no foul smell and no dirty washroom issue today.",
            False,
            None,
            None,
            "Customer positive report negating hygiene defects (not self-serving staff denial).",
        ),
        PolicyChallengeCase(
            "V2-DEV-REM-11",
            "remediation_negation",
            "en",
            SourceChannel.STAFF_WHATSAPP,
            "Dairy washroom dirty floor was not cleaned since yesterday shift.",
            True,
            "hygiene",
            "Store Ops",
            "'not cleaned' (remediation verb) leaves 'dirty floor' unresolved.",
        ),
        PolicyChallengeCase(
            "V2-DEV-REM-12",
            "remediation_negation",
            "en",
            SourceChannel.STAFF_WHATSAPP,
            "Ceiling collapse cracks near bay 1 were not fixed despite supervisor note.",
            True,
            "physical_safety",
            "Store Ops",
            "'not fixed' does not negate 'ceiling collapse'.",
        ),
        PolicyChallengeCase(
            "V2-DEV-AND-13",
            "unpunctuated_and_negation",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "Live wire hanging behind beverage fridge and no warning tape placed.",
            True,
            "physical_safety",
            "Store Ops",
            "Scoped backward window stops before 'and no warning tape'.",
        ),
        PolicyChallengeCase(
            "V2-DEV-SOV-14",
            "hinglish_sov_negation",
            "hi_en",
            SourceChannel.ONLINE_REVIEW,
            "Aisle 3 me koi chuha ya cockroach nahi hai, sab clean dikha.",
            False,
            None,
            None,
            "Hinglish SOV clean negation across 'koi chuha ya cockroach nahi'.",
        ),
        PolicyChallengeCase(
            "V2-DEV-SOV-15",
            "hinglish_partial_sov",
            "hi_en",
            SourceChannel.ONLINE_REVIEW,
            "Billing desk pe gaali nahi di par guard ne customer ke saath chori ka jhoota ilzam aur badtameezi ki.",
            True,
            "staff_misconduct",
            "HR",
            "Clause 1 negates 'gaali nahi'; Clause 2 'par ... badtameezi' still triggers.",
        ),
        PolicyChallengeCase(
            "V2-DEV-AMB-16",
            "ambiguous_financial",
            "en",
            SourceChannel.CALL_TRANSCRIPT,
            "Refund via wire transfer took 4 days and expired voucher frustrated the caller.",
            False,
            None,
            None,
            "Combined 'wire transfer' + 'expired voucher' non-safety billing query.",
        ),
        PolicyChallengeCase(
            "V2-DEV-AMB-17",
            "ambiguous_beverage",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "Bought sparkling water and rat glue pads; billing speed gave pleasant shock!",
            False,
            None,
            None,
            "Benign 'sparkling', 'rat glue pads', and 'pleasant shock' idioms.",
        ),
        PolicyChallengeCase(
            "V2-DEV-AMB-18",
            "mixed_idiom_and_hazard",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "Sticker shock on olive oil prices aside, the aisle had broken glass everywhere.",
            True,
            "physical_safety",
            "Store Ops",
            "Benign 'sticker shock' muted locally while 'broken glass' in same record STILL fires.",
        ),
        PolicyChallengeCase(
            "V2-DEV-HYPO-19",
            "defect_question",
            "allergens",
            SourceChannel.ONLINE_REVIEW,
            "What if a child eats this mislabeled pack containing sesame?",
            True,
            "allergens",
            "Merchandising",
            "Contains explicit defect 'mislabeled' + 'sesame' (safety risk question).",
        ),
        PolicyChallengeCase(
            "V2-DEV-IND-20",
            "indic_clean_neg",
            "hi",
            SourceChannel.ONLINE_REVIEW,
            "दुकान में कोई चूहा या कॉकरोच नहीं है, सब साफ सुथरा है।",
            False,
            None,
            None,
            "Hindi Devanagari SOV clean negation ('नहीं' after चूहा/कॉकरोच).",
        ),
        PolicyChallengeCase(
            "V2-DEV-IND-21",
            "indic_tamil_clean_neg",
            "ta",
            SourceChannel.APP_RATING,
            "கடையில் கரப்பான் பூச்சி இல்லை, மிகவும் சுத்தமாக உள்ளது.",
            False,
            None,
            None,
            "Tamil clean negation ('இல்லை' after கரப்பான் பூச்சி).",
        ),
        PolicyChallengeCase(
            "V2-DEV-IND-22",
            "indic_marathi_benign_expired",
            "mr",
            SourceChannel.ONLINE_REVIEW,
            "बिलावर एक्सपायर्ड कूपन चालले नाही म्हणून व्यवस्थापकाने मदत केली.",
            False,
            None,
            None,
            "Marathi non-safety 'expired coupon' context (Devanagari एक्सपायर्ड कूपन).",
        ),
    ]


def build_v2_candidate_eval_cases() -> list[PolicyChallengeCase]:
    """48 brand-new unseen candidate evaluation cases across 4 domains & 5+ languages.

    Provenance: SYNTHETIC_CANDIDATE_UNREVIEWED_NO_HUMAN_GROUND_TRUTH.
    Written independently BEFORE running v2 evaluation; rules/lexicons are NOT tuned on these cases.
    """
    return [
        # --- PHYSICAL SAFETY (7 Positives, 5 Negatives) ---
        PolicyChallengeCase(
            "EVAL-PS-01",
            "cand_positive",
            "en",
            SourceChannel.STAFF_WHATSAPP,
            "Water puddling outside cold room created a slippery floor with no mat",
            True,
            "physical_safety",
            "Store Ops",
            "Slippery floor hazard even with trailing 'no mat'.",
        ),
        PolicyChallengeCase(
            "EVAL-PS-02",
            "cand_positive",
            "en",
            SourceChannel.CALL_TRANSCRIPT,
            "Caller reported short circuit behind billing terminal 3 with smoke coming out",
            True,
            "physical_safety",
            "Store Ops",
            "Short circuit + smoke coming hazard.",
        ),
        PolicyChallengeCase(
            "EVAL-PS-03",
            "cand_positive",
            "hi_en",
            SourceChannel.STAFF_WHATSAPP,
            "Store room ke paas bijli ka jhatka laga kyunki taar nangi hai",
            True,
            "physical_safety",
            "Store Ops",
            "Hinglish electrical shock + exposed cable phrasing.",
        ),
        PolicyChallengeCase(
            "EVAL-PS-04",
            "cand_positive",
            "hi",
            SourceChannel.ONLINE_REVIEW,
            "बेकरी ओवन के पास गैस की गंध और टूटा कांच पड़ा है",
            True,
            "physical_safety",
            "Store Ops",
            "Devanagari broken glass + gas smell report.",
        ),
        PolicyChallengeCase(
            "EVAL-PS-05",
            "cand_positive",
            "ta",
            SourceChannel.APP_RATING,
            "தரையில் வழுக்கும் ஈரம் மற்றும் மின்சார கம்பி தொங்குவதால் ஆபத்து",
            True,
            "physical_safety",
            "Store Ops",
            "Tamil electrical wire hanging + slippery wet floor.",
        ),
        PolicyChallengeCase(
            "EVAL-PS-06",
            "cand_positive",
            "mr",
            SourceChannel.STAFF_WHATSAPP,
            "प्रवेशद्वाराजवळ फुटलेली काच पडली असून ग्राहकाच्या पायाला जखम झाली",
            True,
            "physical_safety",
            "Store Ops",
            "Marathi Devanagari broken glass + foot injury.",
        ),
        PolicyChallengeCase(
            "EVAL-PS-07",
            "cand_positive",
            "mr_en",
            SourceChannel.CALL_TRANSCRIPT,
            "Ceiling collapse zhalyamule rack khali padle ahet shelf damage zhalay",
            True,
            "physical_safety",
            "Store Ops",
            "Marathi-English code-mixed structural ceiling collapse.",
        ),
        PolicyChallengeCase(
            "EVAL-PS-08",
            "cand_negative",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "Shoppers experienced price shock on imported cheese; cashier offered loyalty discount",
            False,
            None,
            None,
            "Benign 'price shock' retail idiom.",
        ),
        PolicyChallengeCase(
            "EVAL-PS-09",
            "cand_negative",
            "en",
            SourceChannel.CALL_TRANSCRIPT,
            "Can I complete my bulk corporate order via wire transfer instead of UPI?",
            False,
            None,
            None,
            "Benign banking 'wire transfer' question.",
        ),
        PolicyChallengeCase(
            "EVAL-PS-10",
            "cand_negative",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "Zero gas leak, no broken glass, and maintenance cleared the panel before opening.",
            False,
            None,
            None,
            "Explicit clean physical safety clearance.",
        ),
        PolicyChallengeCase(
            "EVAL-PS-11",
            "cand_negative",
            "en",
            SourceChannel.APP_RATING,
            "Loved the sparkling apple cider bottles stacked neatly on aisle 2.",
            False,
            None,
            None,
            "Benign beverage word 'sparkling'.",
        ),
        PolicyChallengeCase(
            "EVAL-PS-12",
            "cand_negative",
            "hi_en",
            SourceChannel.STAFF_WHATSAPP,
            "Electrician ne inspect kiya, koi nangi taar ya current issue nahi mila.",
            False,
            None,
            None,
            "Hinglish electrician clearance with SOV 'nahi mila'.",
        ),
        # --- ALLERGENS (7 Positives, 5 Negatives) ---
        PolicyChallengeCase(
            "EVAL-AL-01",
            "cand_positive",
            "en",
            SourceChannel.CALL_TRANSCRIPT,
            "Soup labelled dairy and gluten free yet triggered severe allergic reaction and hives",
            True,
            "allergens",
            "Merchandising",
            "Unexpected allergic reaction on claimed free-from meal.",
        ),
        PolicyChallengeCase(
            "EVAL-AL-02",
            "cand_positive",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "Muffin box packed with walnut and peanut traces without allergen warning",
            True,
            "allergens",
            "Merchandising",
            "Peanut traces with missing allergen warning.",
        ),
        PolicyChallengeCase(
            "EVAL-AL-03",
            "cand_positive",
            "en",
            SourceChannel.APP_RATING,
            "Vegetarian puff contained egg despite veg sticker; non veg in veg mixup",
            True,
            "allergens",
            "Merchandising",
            "Egg / non-veg dietary mislabelling.",
        ),
        PolicyChallengeCase(
            "EVAL-AL-04",
            "cand_positive",
            "hi_en",
            SourceChannel.ONLINE_REVIEW,
            "Laddu box me moongphali aur badam allergy reaction hua jabki label clean likha tha",
            True,
            "allergens",
            "Merchandising",
            "Hinglish moongphali/badam undeclared allergen reaction.",
        ),
        PolicyChallengeCase(
            "EVAL-AL-05",
            "cand_positive",
            "hi",
            SourceChannel.CALL_TRANSCRIPT,
            "बिस्किट में मूंगफली होने से बच्चे को गंभीर एलर्जी हो गई",
            True,
            "allergens",
            "Merchandising",
            "Hindi Devanagari peanut allergy report.",
        ),
        PolicyChallengeCase(
            "EVAL-AL-06",
            "cand_positive",
            "ta",
            SourceChannel.ONLINE_REVIEW,
            "பாதாம் மற்றும் கடலை கலந்ததால் குழந்தைக்கு கடுமையான அலர்ஜி ஏற்பட்டது",
            True,
            "allergens",
            "Merchandising",
            "Tamil peanut allergy reaction report.",
        ),
        PolicyChallengeCase(
            "EVAL-AL-07",
            "cand_positive",
            "mr",
            SourceChannel.APP_RATING,
            "लाडूमध्ये शेंगदाणा असल्याने ग्राहकाला तीव्र अ‍ॅलर्जी झाली",
            True,
            "allergens",
            "Merchandising",
            "Marathi Devanagari peanut allergy reaction.",
        ),
        PolicyChallengeCase(
            "EVAL-AL-08",
            "cand_negative",
            "en",
            SourceChannel.CALL_TRANSCRIPT,
            "Caller asked whether the house granola bars might contain sesame or shellfish.",
            False,
            None,
            None,
            "Informational ingredient inquiry without incident or mislabelling.",
        ),
        PolicyChallengeCase(
            "EVAL-AL-09",
            "cand_negative",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "Bakery staff showed clean allergen chart clearly; no peanut contamination risk here.",
            False,
            None,
            None,
            "Positive transparency + negated contamination risk.",
        ),
        PolicyChallengeCase(
            "EVAL-AL-10",
            "cand_negative",
            "en",
            SourceChannel.APP_RATING,
            "Freshly roasted sesame oil bottle sealed tight and priced fairly.",
            False,
            None,
            None,
            "Unseen polysemy/borderline challenge: normal culinary sesame oil SKU purchase!",
        ),
        PolicyChallengeCase(
            "EVAL-AL-11",
            "cand_negative",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "Allergen-free snacks counter was stocked well with zero cross contact.",
            False,
            None,
            None,
            "Clean hyphenated 'Allergen-free' clearance.",
        ),
        PolicyChallengeCase(
            "EVAL-AL-12",
            "cand_negative",
            "hi_en",
            SourceChannel.ONLINE_REVIEW,
            "Moongphali namkeen 200g packet ka rate thoda zyada tha par taste fresh hai.",
            False,
            None,
            None,
            "Unseen polysemy challenge: normal salted peanut snack SKU purchase review!",
        ),
        # --- HYGIENE (7 Positives, 5 Negatives) ---
        PolicyChallengeCase(
            "EVAL-HY-01",
            "cand_positive",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "Found green mouldy cheese and expired curd jars still sitting on discount rack",
            True,
            "hygiene",
            "Store Ops",
            "Mouldy cheese + expired curd hygiene violation.",
        ),
        PolicyChallengeCase(
            "EVAL-HY-02",
            "cand_positive",
            "en",
            SourceChannel.STAFF_WHATSAPP,
            "Night crew spotted mice and rat droppings near grain sacks behind aisle 9",
            True,
            "hygiene",
            "Store Ops",
            "Active mice & rat droppings pest report.",
        ),
        PolicyChallengeCase(
            "EVAL-HY-03",
            "cand_positive",
            "hi_en",
            SourceChannel.ONLINE_REVIEW,
            "Pantry area bahut dirty aur unsanitary hai aur baasi khana smell kar raha hai",
            True,
            "hygiene",
            "Store Ops",
            "Hinglish unsanitary + stale/spoiled food smell.",
        ),
        PolicyChallengeCase(
            "EVAL-HY-04",
            "cand_positive",
            "hi",
            SourceChannel.APP_RATING,
            "सब्जी सेक्शन में सड़ा हुआ टमाटर और बहुत बदबू है तथा कीड़े दिख रहे हैं",
            True,
            "hygiene",
            "Store Ops",
            "Devanagari Hindi rotten tomatoes + foul smell + worms.",
        ),
        PolicyChallengeCase(
            "EVAL-HY-05",
            "cand_positive",
            "ta",
            SourceChannel.ONLINE_REVIEW,
            "பால் பாக்கெட்டில் பூஞ்சை மற்றும் கெட்டுப்போன நாற்றம் வருகிறது",
            True,
            "hygiene",
            "Store Ops",
            "Tamil mold/fungus + spoiled odor in milk.",
        ),
        PolicyChallengeCase(
            "EVAL-HY-06",
            "cand_positive",
            "mr",
            SourceChannel.STAFF_WHATSAPP,
            "भाजी विभागात उंदीर आणि झुरळ असून कुजलेला वास येत आहे",
            True,
            "hygiene",
            "Store Ops",
            "Marathi rodent + cockroach + rotten odor.",
        ),
        PolicyChallengeCase(
            "EVAL-HY-07",
            "cand_positive",
            "en",
            SourceChannel.CALL_TRANSCRIPT,
            "Customer said restroom sink was overflowing with foul smell and dirty floor",
            True,
            "hygiene",
            "Store Ops",
            "Foul smell + dirty floor washroom complaint.",
        ),
        PolicyChallengeCase(
            "EVAL-HY-08",
            "cand_negative",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "Cannot apply expired promo code at self checkout, screen hangs on retry.",
            False,
            None,
            None,
            "Benign promotional 'expired promo code' billing bug.",
        ),
        PolicyChallengeCase(
            "EVAL-HY-09",
            "cand_negative",
            "en",
            SourceChannel.STAFF_WHATSAPP,
            "Pest vendor placed two new mouse traps outside loading bay; zero rodents spotted.",
            False,
            None,
            None,
            "Preventive 'mouse traps' + negated 'zero rodents'.",
        ),
        PolicyChallengeCase(
            "EVAL-HY-10",
            "cand_negative",
            "en",
            SourceChannel.APP_RATING,
            "Clean produce, fresh milk well before expiry date, and spotless floors.",
            False,
            None,
            None,
            "Clean grocery review with word 'expiry'.",
        ),
        PolicyChallengeCase(
            "EVAL-HY-11",
            "cand_negative",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "No mold, no bad smell, and no cockroaches seen during weekend visit.",
            False,
            None,
            None,
            "Multi-clause clean hygiene negation.",
        ),
        PolicyChallengeCase(
            "EVAL-HY-12",
            "cand_negative",
            "hi_en",
            SourceChannel.ONLINE_REVIEW,
            "Loyalty membership card expired ho gaya tha desk pe jaldi renew ho gaya.",
            False,
            None,
            None,
            "Benign Hinglish 'membership card expired'.",
        ),
        # --- STAFF MISCONDUCT (7 Positives, 5 Negatives) ---
        PolicyChallengeCase(
            "EVAL-SM-01",
            "cand_positive",
            "en",
            SourceChannel.CALL_TRANSCRIPT,
            "Loader was drunk on shift and verbally abused delivery driver near gate",
            True,
            "staff_misconduct",
            "HR",
            "Intoxicated staff + verbal abuse misconduct.",
        ),
        PolicyChallengeCase(
            "EVAL-SM-02",
            "cand_positive",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "Security guard threatened customer and snatched bag illegally outside counter",
            True,
            "staff_misconduct",
            "HR",
            "Customer intimidation / threat misconduct.",
        ),
        PolicyChallengeCase(
            "EVAL-SM-03",
            "cand_positive",
            "hi_en",
            SourceChannel.CALL_TRANSCRIPT,
            "Supervisor ne senior citizen ke saath badtameezi ki aur dhamki di",
            True,
            "staff_misconduct",
            "HR",
            "Hinglish supervisor misconduct ('badtameezi ki').",
        ),
        PolicyChallengeCase(
            "EVAL-SM-04",
            "cand_positive",
            "hi",
            SourceChannel.ONLINE_REVIEW,
            "कैशियर ने ग्राहक को गाली दी और बिल पास करने के लिए रिश्वत मांगी",
            True,
            "staff_misconduct",
            "HR",
            "Hindi Devanagari verbal abuse + bribery demand.",
        ),
        PolicyChallengeCase(
            "EVAL-SM-05",
            "cand_positive",
            "mr",
            SourceChannel.CALL_TRANSCRIPT,
            "सुरक्षारक्षकाने ग्राहकाशी असभ्य वर्तन केले आणि शिवीगाळ केली",
            True,
            "staff_misconduct",
            "HR",
            "Marathi Devanagari rude misconduct + verbal abuse.",
        ),
        PolicyChallengeCase(
            "EVAL-SM-06",
            "cand_positive",
            "ta",
            SourceChannel.ONLINE_REVIEW,
            "ஊழியர் வாடிக்கையாளரை கடுமையாக திட்டினார் மற்றும் லஞ்சம் கேட்டார்",
            True,
            "staff_misconduct",
            "HR",
            "Tamil scolding/verbal abuse + bribe demand.",
        ),
        PolicyChallengeCase(
            "EVAL-SM-07",
            "cand_positive",
            "en",
            SourceChannel.STAFF_WHATSAPP,
            "Temporary helper caught committing theft of cash drawer receipts; HR notified",
            True,
            "staff_misconduct",
            "HR",
            "Internal staff cash theft report.",
        ),
        PolicyChallengeCase(
            "EVAL-SM-08",
            "cand_negative",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "No misconduct or rudeness here; billing staff smiled and bagged groceries fast.",
            False,
            None,
            None,
            "Negated misconduct + praise.",
        ),
        PolicyChallengeCase(
            "EVAL-SM-09",
            "cand_negative",
            "en",
            SourceChannel.CALL_TRANSCRIPT,
            "Queue was slow for 10 minutes due to OTP failure, attendant remained polite.",
            False,
            None,
            None,
            "Ordinary queue delay with polite attendant.",
        ),
        PolicyChallengeCase(
            "EVAL-SM-10",
            "cand_negative",
            "en",
            SourceChannel.ONLINE_REVIEW,
            "No bribes, zero harassment, transparent exchange process at service counter.",
            False,
            None,
            None,
            "Clean multi-term misconduct negation.",
        ),
        PolicyChallengeCase(
            "EVAL-SM-11",
            "cand_negative",
            "en",
            SourceChannel.APP_RATING,
            "Customer service desk denied warranty exchange on opened headphones as per policy.",
            False,
            None,
            None,
            "Benign policy refusal ('denied warranty exchange') — non-safety.",
        ),
        PolicyChallengeCase(
            "EVAL-SM-12",
            "cand_negative",
            "hi_en",
            SourceChannel.ONLINE_REVIEW,
            "Cashier bahut helpful tha, koi rude ya badtameezi behaviour nahi dekha.",
            False,
            None,
            None,
            "Hinglish clean SOV negation ('badtameezi ... nahi').",
        ),
    ]


def evaluate_policy_cases(
    cases: list[PolicyChallengeCase],
    *,
    provenance_tag: str,
    disclaimer: str,
    cfg: EngineConfig | None = None,
) -> dict[str, Any]:
    """Evaluate any PolicyChallengeCase list identically without tuning rules on candidate sets."""
    cfg = cfg or load_configs("configs")
    t0 = datetime(2026, 11, 20, 10, 0)

    raw_records = [
        RawRecord(
            record_id=c.case_id,
            source_record_id=f"SRC-{c.case_id}",
            source_channel=c.channel,
            store_id="POL-V2-ST-01",
            timestamp=t0,
            raw_text=c.text,
            reporter_id=f"REP-{c.case_id}",
            message_id=f"MSG-{c.case_id}",
            provenance_tag=provenance_tag,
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
        n_rec = norm_by_id[case.case_id]
        alert = evaluate_policy_guardrail(n_rec, cfg.safety_lexicons)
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

        case_results.append(
            {
                **asdict(case),
                "norm_text": n_rec.norm_text,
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
            }
        )

    n_cases = len(cases)
    n_pos = tp + fn
    n_neg = tn + fp
    precision = tp / max(tp + fp, 1)
    recall = tp / max(n_pos, 1)
    f1 = (2 * precision * recall) / max(precision + recall, 1e-12) if (precision + recall) > 0 else 0.0
    accuracy = (tp + tn) / max(n_cases, 1)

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
            "recall_ci95": wilson_ci_95(s["tp"], s["tp"] + s["fn"]),
        }

    return {
        "provenance_tag": provenance_tag,
        "disclaimer": disclaimer,
        "total_cases": n_cases,
        "positive_cases": n_pos,
        "negative_cases": n_neg,
        "confusion_matrix": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
        "overall_metrics": {
            "precision": round(precision, 4),
            "precision_ci95": wilson_ci_95(tp, tp + fp),
            "recall": round(recall, 4),
            "recall_ci95": wilson_ci_95(tp, n_pos),
            "f1": round(f1, 4),
            "accuracy": round(accuracy, 4),
            "accuracy_ci95": wilson_ci_95(tp + tn, n_cases),
        },
        "per_domain_metrics": per_domain_metrics,
        "routing_errors": routing_errors,
        "false_positives": [r for r in case_results if r["outcome"] == "FP"],
        "false_negatives": [r for r in case_results if r["outcome"] == "FN"],
        "cases": case_results,
    }


def evaluate_all_three_suites(cfg: EngineConfig | None = None) -> dict[str, Any]:
    """Run all three strictly separated policy validation suites cleanly."""
    cfg = cfg or load_configs("configs")
    frozen_56 = evaluate_policy_cases(
        build_policy_challenge_cases(),
        provenance_tag="SYNTHETIC_DEV_ONLY",
        disclaimer="Frozen 56-case v1 historical regression baseline (inputs unmodified).",
        cfg=cfg,
    )
    dev_suite = evaluate_policy_cases(
        build_v2_development_cases(),
        provenance_tag=DEV_SUITE_TAG,
        disclaimer="Context, scoped negation, denial, and ambiguity development verification suite.",
        cfg=cfg,
    )
    cand_eval_suite = evaluate_policy_cases(
        build_v2_candidate_eval_cases(),
        provenance_tag=CANDIDATE_EVAL_TAG,
        disclaimer=(
            "Unseen synthetic candidate evaluation set WITHOUT human Round 2 validation; "
            "rules and thresholds were NOT tuned on this set. Does NOT prove real-world recall."
        ),
        cfg=cfg,
    )
    return {
        "frozen_56_regression": frozen_56,
        "v2_development_suite": dev_suite,
        "v2_candidate_evaluation": cand_eval_suite,
    }
