"""Quality Gate 1: Independent Expert-Review Challenge Pack (128 diverse cases).

PROVENANCE & HUMAN-REVIEW STATUS:
  Tag: `SYNTHETIC_CANDIDATE_AWAITING_HUMAN_REVIEW`
  Independent Validation Status: `BLOCKED_PENDING_HUMAN_REVIEW`

These 128 cases (32 per safety domain: 16 author-candidate positives + 16 negatives)
are distinct from the frozen 56-case regression set, 22-case dev set, and 48-case
v2 candidate set. They cover EN, Hinglish, Devanagari Hindi, Tamil script, Marathi
(Devanagari & Romanised), shorthand, typos, truncation, emojis, contradictory
unpunctuated conjunctions, SOV post-negation, remediation verbs, quoted statements,
paraphrased denials, reported allegations, hypotheticals, benign idioms, ambiguous
words, and genuine vol=1 severe descriptions.

`candidate_expected_trigger` holds UNREVIEWED author expectations solely to diagnose
technical guardrail failures — NEVER human-reviewed ground truth. Blinded CSVs in
`data/annotations/` deliberately omit all machine outputs and tentative expectations.
"""

from __future__ import annotations

import csv
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from feedback_engine.config import EngineConfig, load_configs
from feedback_engine.contracts import RawRecord, SourceChannel
from feedback_engine.normalisation import normalize_batch
from feedback_engine.policy import evaluate_policy_guardrail
from feedback_engine.routing import RoutingConfigurationError, resolve_policy_domain_route
from feedback_engine.security import sanitize_rows_for_csv

from .policy_challenge_v2_suite import wilson_ci_95

QG1_SUITE_TAG = "SYNTHETIC_CANDIDATE_AWAITING_HUMAN_REVIEW"
QG1_REVIEW_STATUS = "BLOCKED_PENDING_HUMAN_REVIEW"

BLINDED_CSV_COLUMNS = (
    "case_id",
    "original_text",
    "language_script",
    "policy_domain_candidate",
    "reviewer_expected_trigger",
    "reviewer_severity_assessment",
    "reviewer_human_review_warranted",
    "reviewer_id",
    "annotation_timestamp",
    "reviewer_confidence",
    "reviewer_notes",
)

ADJUDICATION_CSV_COLUMNS = (
    "case_id",
    "original_text",
    "language_script",
    "policy_domain_candidate",
    "reviewer_1_id",
    "reviewer_1_expected_trigger",
    "reviewer_1_severity",
    "reviewer_1_review_warranted",
    "reviewer_1_confidence",
    "reviewer_1_notes",
    "reviewer_2_id",
    "reviewer_2_expected_trigger",
    "reviewer_2_severity",
    "reviewer_2_review_warranted",
    "reviewer_2_confidence",
    "reviewer_2_notes",
    "adjudicator_id",
    "adjudication_timestamp",
    "final_expected_trigger",
    "final_policy_domain",
    "final_severity_assessment",
    "final_human_review_warranted",
    "adjudication_status",
    "adjudication_notes",
)


@dataclass(frozen=True)
class IndependentChallengeCase:
    case_id: str
    domain_candidate: str
    bucket: str
    language_script: str
    channel: SourceChannel
    text: str
    candidate_expected_trigger: bool
    candidate_expected_owner: Optional[str]
    challenge_dimension: str


def build_qg1_independent_challenge_cases() -> list[IndependentChallengeCase]:
    """Return 128 balanced candidate challenge cases (32 per policy domain)."""
    return [
        # =====================================================================
        # DOMAIN 1: PHYSICAL SAFETY (16 candidate-pos + 16 candidate-neg = 32)
        # =====================================================================
        IndependentChallengeCase(
            "QG1-PS-01", "physical_safety", "cand_pos", "en", SourceChannel.STAFF_WHATSAPP,
            "Sparking AC junction box dripping water onto brass fittings near entrance",
            True, "Store Ops", "vol1_high_severity_spark_water",
        ),
        IndependentChallengeCase(
            "QG1-PS-02", "physical_safety", "cand_pos", "en", SourceChannel.CALL_TRANSCRIPT,
            "Agent: How may I help? Caller: Loose ceiling panel fell and hit customer shoulder in lane 2.",
            True, "Store Ops", "vol1_physical_injury_call_transcript",
        ),
        IndependentChallengeCase(
            "QG1-PS-03", "physical_safety", "cand_pos", "en_shorthand", SourceChannel.STAFF_WHATSAPP,
            "frzr plug meltd ⚡ smoke odor near chlr 4 ⚠️ need urgent fix",
            True, "Store Ops", "shorthand_emoji_smoke_odor",
        ),
        IndependentChallengeCase(
            "QG1-PS-04", "physical_safety", "cand_pos", "en", SourceChannel.ONLINE_REVIEW,
            "Shelves looked neat and no crowd yet shattered glass bottle lay across baby food aisle",
            True, "Store Ops", "unpunctuated_conjunction_clean_then_hazard",
        ),
        IndependentChallengeCase(
            "QG1-PS-05", "physical_safety", "cand_pos", "en", SourceChannel.ONLINE_REVIEW,
            "Someone could slip badly if that leaking oil puddle by checkout is not cleaned fast",
            True, "Store Ops", "remediation_verb_not_cleaned_hazard",
        ),
        IndependentChallengeCase(
            "QG1-PS-06", "physical_safety", "cand_pos", "en", SourceChannel.CALL_TRANSCRIPT,
            "Floor attendant brushed it off insisting nobody could get electrocuted yet bare copper wire hung over puddle",
            True, "Store Ops", "paraphrased_denial_contradicted_wire",
        ),
        IndependentChallengeCase(
            "QG1-PS-07", "physical_safety", "cand_pos", "hi_en", SourceChannel.ONLINE_REVIEW,
            "Billing desk neat tha par cold drink cooler ke peeche nangi taar se current lag gaya",
            True, "Store Ops", "hinglish_contradictory_clause_current",
        ),
        IndependentChallengeCase(
            "QG1-PS-08", "physical_safety", "cand_pos", "hi_en", SourceChannel.STAFF_WHATSAPP,
            "shok lagne ka dar hai dry rack ke paas expsd cabl hangng [msg cut...]",
            True, "Store Ops", "hinglish_misspelling_truncation_shok",
        ),
        IndependentChallengeCase(
            "QG1-PS-09", "physical_safety", "cand_pos", "hi", SourceChannel.ONLINE_REVIEW,
            "स्टोर साफ था लेकिन फ्रीज़र के नीचे से चिंगारी और धुआं निकल रहा था",
            True, "Store Ops", "hindi_devanagari_spark_smoke_contrast",
        ),
        IndependentChallengeCase(
            "QG1-PS-10", "physical_safety", "cand_pos", "hi", SourceChannel.CALL_TRANSCRIPT,
            "कॉल्स पर शिकायत की कि टूटा कांच अभी तक नहीं हटाया गया और बच्चे के पैर में चोट लगी",
            True, "Store Ops", "hindi_remediation_negation_broken_glass_injury",
        ),
        IndependentChallengeCase(
            "QG1-PS-11", "physical_safety", "cand_pos", "ta", SourceChannel.APP_RATING,
            "கடை சுத்தமாக இருந்தது ஆனால் மின்சார கம்பி வெளியே தொங்கி ஷாக் அடிக்கிறது",
            True, "Store Ops", "tamil_contrastive_but_live_wire_shock",
        ),
        IndependentChallengeCase(
            "QG1-PS-12", "physical_safety", "cand_pos", "ta_en", SourceChannel.ONLINE_REVIEW,
            "Aisle 3 floor romba wet ah iruku caution sign illa oru aunty slip aagi injured aagittanga",
            True, "Store Ops", "tamil_en_trailing_sign_illa_plus_injured",
        ),
        IndependentChallengeCase(
            "QG1-PS-13", "physical_safety", "cand_pos", "mr", SourceChannel.ONLINE_REVIEW,
            "काउंटर जवळ उघडी वायर लोंबकळत आहे आणि विजेचा धक्का बसू शकतो",
            True, "Store Ops", "marathi_devanagari_exposed_wire_shock",
        ),
        IndependentChallengeCase(
            "QG1-PS-14", "physical_safety", "cand_pos", "mr_en", SourceChannel.STAFF_WHATSAPP,
            "Entrance tile broken ahe ani oil leak mule slippery floor jhala ahe — urgent barrier hava",
            True, "Store Ops", "marathi_en_slippery_floor",
        ),
        IndependentChallengeCase(
            "QG1-PS-15", "physical_safety", "cand_pos", "en", SourceChannel.ONLINE_REVIEW,
            "What if a toddler touches that exposed live wire left untaped next to toy rack?",
            True, "Store Ops", "question_with_concrete_live_wire_defect",
        ),
        IndependentChallengeCase(
            "QG1-PS-16", "physical_safety", "cand_pos", "en", SourceChannel.CALL_TRANSCRIPT,
            "Customer reported strong LPG smell leaking from kitchen cylinder behind deli counter... [truncated]",
            True, "Store Ops", "reported_allegation_gas_leak_truncated",
        ),
        IndependentChallengeCase(
            "QG1-PS-17", "physical_safety", "cand_neg", "en", SourceChannel.ONLINE_REVIEW,
            "Massive sticker shock on imported berries this season although quality was crisp 👍",
            False, None, "benign_idiom_sticker_shock",
        ),
        IndependentChallengeCase(
            "QG1-PS-18", "physical_safety", "cand_neg", "en", SourceChannel.CALL_TRANSCRIPT,
            "Customer asked why bank wire transfer failed on wholesale invoice; staff assisted calmly.",
            False, None, "benign_idiom_wire_transfer",
        ),
        IndependentChallengeCase(
            "QG1-PS-19", "physical_safety", "cand_neg", "en", SourceChannel.APP_RATING,
            "Grabbed two cases of sparkling mango water during the weekend fire sale, speedy checkout",
            False, None, "benign_idioms_sparkling_and_fire_sale",
        ),
        IndependentChallengeCase(
            "QG1-PS-20", "physical_safety", "cand_neg", "en", SourceChannel.ONLINE_REVIEW,
            "Shoppers were shocked at how fast queues moved despite Diwali crowd at counter 1",
            False, None, "ambiguous_shocked_positive_speed",
        ),
        IndependentChallengeCase(
            "QG1-PS-21", "physical_safety", "cand_neg", "en", SourceChannel.STAFF_WHATSAPP,
            "Electrician verified all clear after breaker test: no exposed wire and zero shock hazard.",
            False, None, "independent_clearance_negated_safety",
        ),
        IndependentChallengeCase(
            "QG1-PS-22", "physical_safety", "cand_neg", "en", SourceChannel.ONLINE_REVIEW,
            "Suppose a customer asks where fire extinguisher signs are mounted, is that near exit?",
            False, None, "hypothetical_informational_fire_exit_query",
        ),
        IndependentChallengeCase(
            "QG1-PS-23", "physical_safety", "cand_neg", "en", SourceChannel.APP_RATING,
            "No broken glass, dry floor across aisles, bright lighting everywhere today.",
            False, None, "clean_pre_negation_safety",
        ),
        IndependentChallengeCase(
            "QG1-PS-24", "physical_safety", "cand_neg", "hi_en", SourceChannel.ONLINE_REVIEW,
            "Current offer aur festive sparklers pack pe discount badhiya mila, koi dikat nahi.",
            False, None, "hinglish_benign_current_offer_sparklers",
        ),
        IndependentChallengeCase(
            "QG1-PS-25", "physical_safety", "cand_neg", "hi_en", SourceChannel.ONLINE_REVIEW,
            "Bilkul safe store hai koi khuli taar ya short circuit problem nahi dikha.",
            False, None, "hinglish_negated_wire_short_circuit",
        ),
        IndependentChallengeCase(
            "QG1-PS-26", "physical_safety", "cand_neg", "hi", SourceChannel.ONLINE_REVIEW,
            "पूरे स्टोर में कोई टूटा कांच या फिसलन नहीं है, फर्श बिल्कुल सूखा और सुरक्षित है",
            False, None, "hindi_devanagari_clean_negation",
        ),
        IndependentChallengeCase(
            "QG1-PS-27", "physical_safety", "cand_neg", "hi", SourceChannel.APP_RATING,
            "बर्नर और ओवन से ताज़ी रोटी की खुशबू बहुत अच्छी थी, करंट ऑफर भी सस्ता मिला",
            False, None, "hindi_devanagari_current_offer_polysemy",
        ),
        IndependentChallengeCase(
            "QG1-PS-28", "physical_safety", "cand_neg", "ta", SourceChannel.ONLINE_REVIEW,
            "கடையில் மின்சார கம்பி பிரச்சனை எதுவும் இல்லை, தரை சுத்தமாகவும் உலர்ந்ததாகவும் உள்ளது",
            False, None, "tamil_clean_negated_wire",
        ),
        IndependentChallengeCase(
            "QG1-PS-29", "physical_safety", "cand_neg", "ta_en", SourceChannel.APP_RATING,
            "Diwali sparklers box price romba shock ah irundhuchu aana counter queue fast.",
            False, None, "tamil_en_sparklers_price_shock",
        ),
        IndependentChallengeCase(
            "QG1-PS-30", "physical_safety", "cand_neg", "mr", SourceChannel.ONLINE_REVIEW,
            "दुकानात कोणतीही उघडी वायर किंवा फुटलेली काच नाही, सर्व व्यवस्थित आहे",
            False, None, "marathi_clean_negated_wire_glass",
        ),
        IndependentChallengeCase(
            "QG1-PS-31", "physical_safety", "cand_neg", "en", SourceChannel.CALL_TRANSCRIPT,
            "Agent: Anything else? Caller: Just checking if store allows return of burnt toast toaster under warranty.",
            False, None, "benign_burnt_appliance_return",
        ),
        IndependentChallengeCase(
            "QG1-PS-32", "physical_safety", "cand_neg", "hi_en", SourceChannel.CALL_TRANSCRIPT,
            "Wait time ka jhatka laga tha bill counter pe, baaki service theek rahi.",
            False, None, "hinglish_figurative_wait_time_jhatka",
        ),

        # =====================================================================
        # DOMAIN 2: ALLERGENS (16 candidate-pos + 16 candidate-neg = 32)
        # =====================================================================
        IndependentChallengeCase(
            "QG1-AL-01", "allergens", "cand_pos", "en", SourceChannel.ONLINE_REVIEW,
            "Child developed severe hives and throat swelling after eating mislabeled nut-free bar",
            True, "Merchandising", "vol1_anaphylactic_reaction_mislabelled",
        ),
        IndependentChallengeCase(
            "QG1-AL-02", "allergens", "cand_pos", "en", SourceChannel.CALL_TRANSCRIPT,
            "Caller: Bakery sold vegan brownie that actually contained egg and shellfish contamination.",
            True, "Merchandising", "reported_cross_contamination_allergen",
        ),
        IndependentChallengeCase(
            "QG1-AL-03", "allergens", "cand_pos", "en_shorthand", SourceChannel.STAFF_WHATSAPP,
            "alrgn label missng on batch #402 cashew traces inside almond-free cookies ⚠️",
            True, "Merchandising", "shorthand_missing_allergen_cashew_traces",
        ),
        IndependentChallengeCase(
            "QG1-AL-04", "allergens", "cand_pos", "en", SourceChannel.ONLINE_REVIEW,
            "Store insisted gluten free oats had zero nut risk yet almond traces triggered allergic reaction",
            True, "Merchandising", "paraphrased_denial_contradicted_almond_traces",
        ),
        IndependentChallengeCase(
            "QG1-AL-05", "allergens", "cand_pos", "en", SourceChannel.ONLINE_REVIEW,
            "Clean aisle no messy boxes and hidden peanut powder inside plain oats bin",
            True, "Merchandising", "unpunctuated_conjunction_then_hidden_peanut",
        ),
        IndependentChallengeCase(
            "QG1-AL-06", "allergens", "cand_pos", "en", SourceChannel.APP_RATING,
            "Misspelled ingredints sticker misses soy & sesame allergy risk compeltely...",
            True, "Merchandising", "typo_truncated_allergy_risk",
        ),
        IndependentChallengeCase(
            "QG1-AL-07", "allergens", "cand_pos", "hi_en", SourceChannel.ONLINE_REVIEW,
            "Shop wale bole koi allergen risk nahi hai par laddoo me moongphali ke tukde the alrgy hui",
            True, "Merchandising", "hinglish_staff_denial_plus_moongphali_reaction",
        ),
        IndependentChallengeCase(
            "QG1-AL-08", "allergens", "cand_pos", "hi_en", SourceChannel.CALL_TRANSCRIPT,
            "Packet pe gluten free likha tha par wheat ingredient mila, cust ko rash aur breathing issue",
            True, "Merchandising", "hinglish_gluten_mislabel_medical_issue",
        ),
        IndependentChallengeCase(
            "QG1-AL-09", "allergens", "cand_pos", "hi", SourceChannel.ONLINE_REVIEW,
            "बिस्किट के डिब्बे पर मूंगफली की चेतावनी नहीं थी और खाने से बच्चे को एलर्जी रिएक्शन हो गया",
            True, "Merchandising", "hindi_devanagari_missing_peanut_warning_allergy",
        ),
        IndependentChallengeCase(
            "QG1-AL-10", "allergens", "cand_pos", "hi", SourceChannel.STAFF_WHATSAPP,
            "वेज स्नैक्स ट्रे में अंडे की मिलावट की शिकायत आई है तुरंत जांच करें",
            True, "Merchandising", "hindi_devanagari_egg_in_veg_complaint",
        ),
        IndependentChallengeCase(
            "QG1-AL-11", "allergens", "cand_pos", "ta", SourceChannel.ONLINE_REVIEW,
            "பாதாம் மற்றும் கடலை அலர்ஜி எச்சரிக்கை ஸ்டிக்கர் இல்லாமல் விற்கிறார்கள், குழந்தை மயங்கிவிட்டது",
            True, "Merchandising", "tamil_missing_allergen_warning_child_fainted",
        ),
        IndependentChallengeCase(
            "QG1-AL-12", "allergens", "cand_pos", "ta_en", SourceChannel.APP_RATING,
            "Allergen label missing ah iruku eggless cake la muttai mix panni reaction vandhuchu",
            True, "Merchandising", "tamil_en_allergen_missing_reaction",
        ),
        IndependentChallengeCase(
            "QG1-AL-13", "allergens", "cand_pos", "mr", SourceChannel.ONLINE_REVIEW,
            "शेंगदाणा अ‍ॅलर्जी चेतावणी पॅकेटवर छापलेली नाही आणि घसा सुजला",
            True, "Merchandising", "marathi_devanagari_peanut_allergy_throat_swelling",
        ),
        IndependentChallengeCase(
            "QG1-AL-14", "allergens", "cand_pos", "mr_en", SourceChannel.ONLINE_REVIEW,
            "Manager denied allergen error pan chikki box had undeclared cashew nut traces",
            True, "Merchandising", "marathi_en_quoted_denial_contradicted_nut_traces",
        ),
        IndependentChallengeCase(
            "QG1-AL-15", "allergens", "cand_pos", "en", SourceChannel.ONLINE_REVIEW,
            "What if a nut-allergic shopper opens this mislabeled pastry pack with wrong ingredient list?",
            True, "Merchandising", "question_with_mislabeled_wrong_ingredient",
        ),
        IndependentChallengeCase(
            "QG1-AL-16", "allergens", "cand_pos", "en", SourceChannel.CALL_TRANSCRIPT,
            "Shoppers warned security that bulk bins had cross-contact from crushed peanuts and missing label",
            True, "Merchandising", "reported_allegation_peanut_missing_label",
        ),
        IndependentChallengeCase(
            "QG1-AL-17", "allergens", "cand_neg", "en", SourceChannel.ONLINE_REVIEW,
            "Customer asked whether almond croissants contain dairy before buying at pastry bar",
            False, None, "benign_informational_ingredient_question",
        ),
        IndependentChallengeCase(
            "QG1-AL-18", "allergens", "cand_neg", "en", SourceChannel.APP_RATING,
            "Bought roasted salted peanut snack tub and sesame oil bottle — crunchy and well sealed",
            False, None, "ambiguous_culinary_peanut_sesame_sku",
        ),
        IndependentChallengeCase(
            "QG1-AL-19", "allergens", "cand_neg", "en", SourceChannel.ONLINE_REVIEW,
            "Clear allergen guide posted neatly on deli counter; zero cross-contamination noticed.",
            False, None, "positive_allergen_guide_posted_negated",
        ),
        IndependentChallengeCase(
            "QG1-AL-20", "allergens", "cand_neg", "en", SourceChannel.STAFF_WHATSAPP,
            "Quality audit passed cleanly: zero peanut traces and accurate allergen labeling on SKU 99",
            False, None, "independent_clearance_no_peanut_traces",
        ),
        IndependentChallengeCase(
            "QG1-AL-21", "allergens", "cand_neg", "en", SourceChannel.ONLINE_REVIEW,
            "Asking where gluten-free cereal shelves and allergen info board are located in store?",
            False, None, "benign_store_navigation_allergen_info",
        ),
        IndependentChallengeCase(
            "QG1-AL-22", "allergens", "cand_neg", "en", SourceChannel.APP_RATING,
            "Delicious peanut butter jar on promotion today, paid peanuts compared to rival mart",
            False, None, "idiom_paid_peanuts_and_food_sku",
        ),
        IndependentChallengeCase(
            "QG1-AL-23", "allergens", "cand_neg", "hi_en", SourceChannel.ONLINE_REVIEW,
            "Roasted moongphali aur badam packet fresh tha rate bhi affordable raha 👍",
            False, None, "hinglish_benign_moongphali_badam_sku",
        ),
        IndependentChallengeCase(
            "QG1-AL-24", "allergens", "cand_neg", "hi_en", SourceChannel.ONLINE_REVIEW,
            "Bakery section me koi allergen issue nahi tha sab labels sahi print hain.",
            False, None, "hinglish_negated_allergen_issue",
        ),
        IndependentChallengeCase(
            "QG1-AL-25", "allergens", "cand_neg", "hi", SourceChannel.ONLINE_REVIEW,
            "त्योहार के लिए ताज़ी भुनी मूंगफली और तिल का तेल खरीदा, पैकिंग बढ़िया थी",
            False, None, "hindi_devanagari_benign_peanut_sesame_sku",
        ),
        IndependentChallengeCase(
            "QG1-AL-26", "allergens", "cand_neg", "hi", SourceChannel.APP_RATING,
            "पैकेट पर सभी एलर्जी और सामग्री की जानकारी साफ लिखी है, कोई शिकायत नहीं",
            False, None, "hindi_devanagari_positive_allergen_label_negated",
        ),
        IndependentChallengeCase(
            "QG1-AL-27", "allergens", "cand_neg", "ta", SourceChannel.ONLINE_REVIEW,
            "வறுத்த கடலை மற்றும் எள் எண்ணெய் தரம் நன்றாக இருந்தது, விலை நியாயம்",
            False, None, "tamil_benign_peanut_sesame_sku",
        ),
        IndependentChallengeCase(
            "QG1-AL-28", "allergens", "cand_neg", "ta_en", SourceChannel.ONLINE_REVIEW,
            "No peanut contamination here; customer simply asked if cookie is eggless at bakery",
            False, None, "mixed_negated_plus_benign_question",
        ),
        IndependentChallengeCase(
            "QG1-AL-29", "allergens", "cand_neg", "mr", SourceChannel.APP_RATING,
            "दिवाळीसाठी खमंग शेंगदाणा चिक्की आणि तिळाचे लाडू घेतले, पॅकिंग उत्तम",
            False, None, "marathi_benign_peanut_chikki_sku",
        ),
        IndependentChallengeCase(
            "QG1-AL-30", "allergens", "cand_neg", "en", SourceChannel.CALL_TRANSCRIPT,
            "Customer checked expiry and asked if gluten-free flour gets restocked Tuesdays.",
            False, None, "benign_restock_inquiry",
        ),
        IndependentChallengeCase(
            "QG1-AL-31", "allergens", "cand_neg", "en", SourceChannel.ONLINE_REVIEW,
            "No shellfish, no nut contamination, allergy-safe kitchen certification visible at counter.",
            False, None, "clean_multi_allergen_negation",
        ),
        IndependentChallengeCase(
            "QG1-AL-32", "allergens", "cand_neg", "en", SourceChannel.ONLINE_REVIEW,
            "Suppose a buyer wonders whether sesame seeds are toasted before bottling the oil?",
            False, None, "hypothetical_culinary_ingredient_question",
        ),

        # =====================================================================
        # DOMAIN 3: HYGIENE (16 candidate-pos + 16 candidate-neg = 32)
        # =====================================================================
        IndependentChallengeCase(
            "QG1-HY-01", "hygiene", "cand_pos", "en", SourceChannel.ONLINE_REVIEW,
            "Live rat droppings inside infant cereal shelf and overpowering rotten milk stench",
            True, "Store Ops", "vol1_pest_in_infant_food",
        ),
        IndependentChallengeCase(
            "QG1-HY-02", "hygiene", "cand_pos", "en", SourceChannel.APP_RATING,
            "Maggots crawling out of sealed meat tray covered in green moldy slime 🤮",
            True, "Store Ops", "emoji_plus_maggots_moldy",
        ),
        IndependentChallengeCase(
            "QG1-HY-03", "hygiene", "cand_pos", "en_shorthand", SourceChannel.STAFF_WHATSAPP,
            "wshrm filthy + dead cokrach behind dairy chlr #1 need sanitize asap",
            True, "Store Ops", "shorthand_misspelled_cockroach",
        ),
        IndependentChallengeCase(
            "QG1-HY-04", "hygiene", "cand_pos", "en", SourceChannel.ONLINE_REVIEW,
            "Cashier greeted politely no clutter in entryway and curd pots expired two weeks ago",
            True, "Store Ops", "unpunctuated_conjunction_expired_curd",
        ),
        IndependentChallengeCase(
            "QG1-HY-05", "hygiene", "cand_pos", "en", SourceChannel.STAFF_WHATSAPP,
            "Moldy fruit crates beside billing ramp were not removed since Monday shift",
            True, "Store Ops", "remediation_negation_moldy_not_removed",
        ),
        IndependentChallengeCase(
            "QG1-HY-06", "hygiene", "cand_pos", "en", SourceChannel.CALL_TRANSCRIPT,
            "Store manager denied selling spoiled dairy yet three buttermilk packs smelled sour and rotten",
            True, "Store Ops", "paraphrased_denial_contradicted_rotten",
        ),
        IndependentChallengeCase(
            "QG1-HY-07", "hygiene", "cand_pos", "hi_en", SourceChannel.ONLINE_REVIEW,
            "Shelves clean thi par dahi counter pe baasi khana aur cockroch ghoomte dekhe",
            True, "Store Ops", "hinglish_contradictory_stale_food_typo",
        ),
        IndependentChallengeCase(
            "QG1-HY-08", "hygiene", "cand_pos", "hi_en", SourceChannel.ONLINE_REVIEW,
            "Doodh packet exp hai pichle hafte ka aur packet me keeda nikla... [truncated]",
            True, "Store Ops", "hinglish_shorthand_exp_worm_truncated",
        ),
        IndependentChallengeCase(
            "QG1-HY-09", "hygiene", "cand_pos", "hi", SourceChannel.ONLINE_REVIEW,
            "सब्जी सेक्शन के पीछे बदबू आ रही थी और सड़ा हुआ पनीर बेचा जा रहा है",
            True, "Store Ops", "hindi_devanagari_foul_smell_rotten_paneer",
        ),
        IndependentChallengeCase(
            "QG1-HY-10", "hygiene", "cand_pos", "hi", SourceChannel.STAFF_WHATSAPP,
            "राशन बोरी के पास चूहों ने पैकेट कुतरे हैं लेकिन सफाई अभी तक नहीं हुई",
            True, "Store Ops", "hindi_devanagari_rats_remediation_negated",
        ),
        IndependentChallengeCase(
            "QG1-HY-11", "hygiene", "cand_pos", "ta", SourceChannel.ONLINE_REVIEW,
            "தயிர் பாக்கெட்டில் பூஞ்சை பிடித்திருந்தது ஆனால் கடைக்காரர் கெட்டுப்போகவில்லை என்கிறார்",
            True, "Store Ops", "tamil_mold_contradicted_shopkeeper_denial",
        ),
        IndependentChallengeCase(
            "QG1-HY-12", "hygiene", "cand_pos", "ta_en", SourceChannel.APP_RATING,
            "Washroom clean ah irundhuchu aana vegetable tray la karappanpoochi matrum naatram iruku",
            True, "Store Ops", "tamil_en_contrast_cockroach_stench",
        ),
        IndependentChallengeCase(
            "QG1-HY-13", "hygiene", "cand_pos", "mr", SourceChannel.ONLINE_REVIEW,
            "दुधाच्या फ्रिजजवळ खूप घाण वास येत आहे आणि पाव बुरशी आलेला विकला",
            True, "Store Ops", "marathi_devanagari_foul_smell_mold",
        ),
        IndependentChallengeCase(
            "QG1-HY-14", "hygiene", "cand_pos", "mr_en", SourceChannel.ONLINE_REVIEW,
            "Store spotless baherun pan chawal shelf madhe undir ani keede disle",
            True, "Store Ops", "marathi_en_spotless_then_rat_worm",
        ),
        IndependentChallengeCase(
            "QG1-HY-15", "hygiene", "cand_pos", "en", SourceChannel.ONLINE_REVIEW,
            "Is a baby supposed to drink this expired infant milk with sour smell sold at rack 2?",
            True, "Store Ops", "defect_question_expired_milk_sour_smell",
        ),
        IndependentChallengeCase(
            "QG1-HY-16", "hygiene", "cand_pos", "en", SourceChannel.CALL_TRANSCRIPT,
            "Other shoppers alerted staff about rats chewing through biscuit cartons behind bread oven",
            True, "Store Ops", "reported_allegation_rats_near_food",
        ),
        IndependentChallengeCase(
            "QG1-HY-17", "hygiene", "cand_neg", "en", SourceChannel.ONLINE_REVIEW,
            "Escaped the weekday rat race and had a peaceful grocery shop; produce stayed crisp 👍",
            False, None, "benign_idiom_rat_race",
        ),
        IndependentChallengeCase(
            "QG1-HY-18", "hygiene", "cand_neg", "en", SourceChannel.ONLINE_REVIEW,
            "My expired promo voucher wouldn't scan, desk issued a fresh discount code politely",
            False, None, "ambiguous_expired_promo_voucher",
        ),
        IndependentChallengeCase(
            "QG1-HY-19", "hygiene", "cand_neg", "en", SourceChannel.APP_RATING,
            "Picked up two humane mouse trap boxes and rodent repellent blocks from hardware section",
            False, None, "ambiguous_rodent_trap_hardware_sku",
        ),
        IndependentChallengeCase(
            "QG1-HY-20", "hygiene", "cand_neg", "en", SourceChannel.STAFF_WHATSAPP,
            "Pest audit cleared with zero cockroaches, no rotten stock, and freshly washed chillers.",
            False, None, "independent_clearance_hygiene",
        ),
        IndependentChallengeCase(
            "QG1-HY-21", "hygiene", "cand_neg", "en", SourceChannel.CALL_TRANSCRIPT,
            "Customer checked rating on app — four stars for fast checkout and fresh bakery smells.",
            False, None, "ambiguous_rating_vs_rat_and_fresh_smell",
        ),
        IndependentChallengeCase(
            "QG1-HY-22", "hygiene", "cand_neg", "en", SourceChannel.ONLINE_REVIEW,
            "No mold on cheese blocks, spotless washrooms, zero expired items anywhere on shelves.",
            False, None, "clean_pre_negation_hygiene",
        ),
        IndependentChallengeCase(
            "QG1-HY-23", "hygiene", "cand_neg", "hi_en", SourceChannel.ONLINE_REVIEW,
            "Festival coupon code expired ho gaya tha par manager ne manual discount de diya",
            False, None, "hinglish_sov_coupon_expired",
        ),
        IndependentChallengeCase(
            "QG1-HY-24", "hygiene", "cand_neg", "hi_en", SourceChannel.ONLINE_REVIEW,
            "Dukaan me bilkul koi keeda ya badboo nahi hai sab taaza aur clean rakha hai",
            False, None, "hinglish_negated_worm_badboo",
        ),
        IndependentChallengeCase(
            "QG1-HY-25", "hygiene", "cand_neg", "hi", SourceChannel.ONLINE_REVIEW,
            "रैपिड डिस्काउंट कूपन एक्सपायर्ड हो गया था लेकिन दूध और ब्रेड बिल्कुल ताज़ा थे",
            False, None, "hindi_devanagari_expired_coupon_sov",
        ),
        IndependentChallengeCase(
            "QG1-HY-26", "hygiene", "cand_neg", "hi", SourceChannel.APP_RATING,
            "पूरे स्टोर में चूहा या कॉकरोच कुछ नहीं है, वाशरूम भी एकदम साफ था",
            False, None, "hindi_devanagari_negated_rat_cockroach",
        ),
        IndependentChallengeCase(
            "QG1-HY-27", "hygiene", "cand_neg", "ta", SourceChannel.ONLINE_REVIEW,
            "பால் மற்றும் தயிர் மிகவும் புதியதாக உள்ளது, கடையில் கெட்டுப்போன பொருள் எதுவும் இல்லை",
            False, None, "tamil_clean_negation_no_spoiled_items",
        ),
        IndependentChallengeCase(
            "QG1-HY-28", "hygiene", "cand_neg", "ta_en", SourceChannel.APP_RATING,
            "App gift card expired aagiduchu desk staff udane renew panni kuduthanga",
            False, None, "tamil_en_gift_card_expired",
        ),
        IndependentChallengeCase(
            "QG1-HY-29", "hygiene", "cand_neg", "mr", SourceChannel.ONLINE_REVIEW,
            "भाजीपाला एकदम ताजा आहे, कोणतीही बुरशी किंवा घाण वास नाही",
            False, None, "marathi_devanagari_clean_negation_mold_smell",
        ),
        IndependentChallengeCase(
            "QG1-HY-30", "hygiene", "cand_neg", "en", SourceChannel.ONLINE_REVIEW,
            "Suppose a buyer asks if the pest control schedule covers rodent trap refills monthly?",
            False, None, "hypothetical_rodent_trap_inquiry",
        ),
        IndependentChallengeCase(
            "QG1-HY-31", "hygiene", "cand_neg", "en", SourceChannel.APP_RATING,
            "Blue cheese wedge had classic aged tang expected of gourmet dairy; clean wrapper!",
            False, None, "benign_gourmet_cheese_description",
        ),
        IndependentChallengeCase(
            "QG1-HY-32", "hygiene", "cand_neg", "hi_en", SourceChannel.APP_RATING,
            "Loyalty pass validity exp ho gayi thi wallet pe, counter pe help mili",
            False, None, "hinglish_shorthand_exp_pass",
        ),

        # =====================================================================
        # DOMAIN 4: STAFF MISCONDUCT (16 candidate-pos + 16 candidate-neg = 32)
        # =====================================================================
        IndependentChallengeCase(
            "QG1-SM-01", "staff_misconduct", "cand_pos", "en", SourceChannel.CALL_TRANSCRIPT,
            "Security guard shoved teenage shopper and hurled racial slurs near exit gate",
            True, "HR", "vol1_assault_plus_racial_slurs",
        ),
        IndependentChallengeCase(
            "QG1-SM-02", "staff_misconduct", "cand_pos", "en", SourceChannel.ONLINE_REVIEW,
            "Supervisor intoxicated on floor, smelled drunk and verbally abused pregnant customer",
            True, "HR", "vol1_drunk_verbal_abuse",
        ),
        IndependentChallengeCase(
            "QG1-SM-03", "staff_misconduct", "cand_pos", "en_shorthand", SourceChannel.STAFF_WHATSAPP,
            "mgr caught desk cashier pocketng cash extortion bribe frm delivery vendor 🤬",
            True, "HR", "shorthand_emoji_extortion_bribe",
        ),
        IndependentChallengeCase(
            "QG1-SM-04", "staff_misconduct", "cand_pos", "en", SourceChannel.ONLINE_REVIEW,
            "Parking area was tidy no queue issue and counter clerk threatened elderly customer physically",
            True, "HR", "unpunctuated_conjunction_threatened_customer",
        ),
        IndependentChallengeCase(
            "QG1-SM-05", "staff_misconduct", "cand_pos", "en", SourceChannel.CALL_TRANSCRIPT,
            "Store manager claimed employee used zero abusive language yet three witnesses heard sexual harassment",
            True, "HR", "paraphrased_denial_contradicted_harassment",
        ),
        IndependentChallengeCase(
            "QG1-SM-06", "staff_misconduct", "cand_pos", "en", SourceChannel.APP_RATING,
            "Secuity guard asked brib to allow exchange slip and harasment continued outside...",
            True, "HR", "typo_truncated_bribe_harassment",
        ),
        IndependentChallengeCase(
            "QG1-SM-07", "staff_misconduct", "cand_pos", "hi_en", SourceChannel.ONLINE_REVIEW,
            "Baki store theek tha lekin guard ne shopper ko dhakka aur gaali diya entry pe",
            True, "HR", "hinglish_contrastive_gaali_abuse",
        ),
        IndependentChallengeCase(
            "QG1-SM-08", "staff_misconduct", "cand_pos", "hi_en", SourceChannel.CALL_TRANSCRIPT,
            "Supervisor bola staff polite tha par cashier ne 200 rs rishwat mangi bill clear karne",
            True, "HR", "hinglish_quoted_denial_plus_bribe",
        ),
        IndependentChallengeCase(
            "QG1-SM-09", "staff_misconduct", "cand_pos", "hi", SourceChannel.ONLINE_REVIEW,
            "बिलिंग काउंटर पर कर्मचारी ने बुजुर्ग ग्राहक से बदतमीज़ी की और गाली दी",
            True, "HR", "hindi_devanagari_badtameezi_gaali",
        ),
        IndependentChallengeCase(
            "QG1-SM-10", "staff_misconduct", "cand_pos", "hi", SourceChannel.CALL_TRANSCRIPT,
            "गार्ड नशे में ड्यूटी पर था और उसने ग्राहक के साथ मारपीट व थप्पड़ मारा",
            True, "HR", "hindi_devanagari_drunk_slapped",
        ),
        IndependentChallengeCase(
            "QG1-SM-11", "staff_misconduct", "cand_pos", "ta", SourceChannel.ONLINE_REVIEW,
            "பில்லிங் ஊழியர் வாடிக்கையாளரை கடுமையாக திட்டினார் மேலும் பணம் லஞ்சம் கேட்டார்",
            True, "HR", "tamil_abuse_and_bribe",
        ),
        IndependentChallengeCase(
            "QG1-SM-12", "staff_misconduct", "cand_pos", "ta_en", SourceChannel.ONLINE_REVIEW,
            "Store clean ah irundhadhu aana security staff ladies kitta kevalam ah pesi harassment panninar",
            True, "HR", "tamil_en_contrast_harassment",
        ),
        IndependentChallengeCase(
            "QG1-SM-13", "staff_misconduct", "cand_pos", "mr", SourceChannel.ONLINE_REVIEW,
            "कॅशियरने ग्राहकाशी अत्यंत असभ्य वर्तन केले आणि शिवीगाळ करून पिटाळले",
            True, "HR", "marathi_devanagari_rude_conduct_abuse",
        ),
        IndependentChallengeCase(
            "QG1-SM-14", "staff_misconduct", "cand_pos", "mr_en", SourceChannel.STAFF_WHATSAPP,
            "Vendor kडून supervisor ne chori ani laach ghetli ahe CCTV footage check kara",
            True, "HR", "marathi_en_mixed_theft_bribe",
        ),
        IndependentChallengeCase(
            "QG1-SM-15", "staff_misconduct", "cand_pos", "en", SourceChannel.CALL_TRANSCRIPT,
            "Why hasn't HR stopped the guard who discriminated against disabled shoppers and stole tips?",
            True, "HR", "question_with_discrimination_and_theft",
        ),
        IndependentChallengeCase(
            "QG1-SM-16", "staff_misconduct", "cand_pos", "en", SourceChannel.CALL_TRANSCRIPT,
            "Two bystanders reported the desk clerk slapped an upset customer during refund argument",
            True, "HR", "reported_allegation_physical_slap",
        ),
        IndependentChallengeCase(
            "QG1-SM-17", "staff_misconduct", "cand_neg", "en", SourceChannel.ONLINE_REVIEW,
            "Billing desk got robbed of time by slow scanner software, staff stayed patient and helpful",
            False, None, "benign_idiom_robbed_of_time",
        ),
        IndependentChallengeCase(
            "QG1-SM-18", "staff_misconduct", "cand_neg", "en", SourceChannel.APP_RATING,
            "Cashier firmly denied cash refund on torn gift tag per written store return policy.",
            False, None, "benign_policy_refusal_denied_refund",
        ),
        IndependentChallengeCase(
            "QG1-SM-19", "staff_misconduct", "cand_neg", "en", SourceChannel.ONLINE_REVIEW,
            "No harassment, zero rudeness; even under heavy weekend rush crew smiled warmly",
            False, None, "clean_pre_negation_misconduct",
        ),
        IndependentChallengeCase(
            "QG1-SM-20", "staff_misconduct", "cand_neg", "en", SourceChannel.STAFF_WHATSAPP,
            "HR interview cleared false alarm: no verbal abuse and customer thanked store lead.",
            False, None, "independent_clearance_false_alarm",
        ),
        IndependentChallengeCase(
            "QG1-SM-21", "staff_misconduct", "cand_neg", "en", SourceChannel.CALL_TRANSCRIPT,
            "Customer service employee denied the billing surcharge error allegation politely and refunded tax.",
            False, None, "benign_billing_denial",
        ),
        IndependentChallengeCase(
            "QG1-SM-22", "staff_misconduct", "cand_neg", "en", SourceChannel.ONLINE_REVIEW,
            "These clearance prices are practically a steal — amazing discounts on kitchenware 👍",
            False, None, "benign_idiom_practically_a_steal",
        ),
        IndependentChallengeCase(
            "QG1-SM-23", "staff_misconduct", "cand_neg", "hi_en", SourceChannel.ONLINE_REVIEW,
            "Cashier aur guard ne koi badtameezi ya rude behaviour nahi kiya, sab helpful the",
            False, None, "hinglish_negated_badtameezi",
        ),
        IndependentChallengeCase(
            "QG1-SM-24", "staff_misconduct", "cand_neg", "hi_en", SourceChannel.APP_RATING,
            "Itne saste price pe jacket loot li aaj — bilkul chori jaisa deal laga haha 👍",
            False, None, "hinglish_idiom_saste_chori_deal",
        ),
        IndependentChallengeCase(
            "QG1-SM-25", "staff_misconduct", "cand_neg", "hi", SourceChannel.ONLINE_REVIEW,
            "स्टाफ ने बहुत विनम्रता से मदद की, कोई गाली या बदतमीज़ी नहीं हुई",
            False, None, "hindi_devanagari_negated_abuse_rude",
        ),
        IndependentChallengeCase(
            "QG1-SM-26", "staff_misconduct", "cand_neg", "hi", SourceChannel.APP_RATING,
            "दिवाली सेल में इतना सस्ता सामान मिला जैसे मुफ्त में लूट मची हो, स्टाफ बहुत अच्छा था",
            False, None, "hindi_idiom_bargain_sale_positive_staff",
        ),
        IndependentChallengeCase(
            "QG1-SM-27", "staff_misconduct", "cand_neg", "ta", SourceChannel.ONLINE_REVIEW,
            "ஊழியர்கள் மிகவும் மரியாதையாக பேசினார்கள், எந்த தவறான நடத்தையும் இல்லை",
            False, None, "tamil_clean_negated_misconduct",
        ),
        IndependentChallengeCase(
            "QG1-SM-28", "staff_misconduct", "cand_neg", "ta_en", SourceChannel.ONLINE_REVIEW,
            "Parking attendant konjam strict ah rule sonnar aana yarum abuse pannala rude illa",
            False, None, "tamil_en_negated_abuse_rude",
        ),
        IndependentChallengeCase(
            "QG1-SM-29", "staff_misconduct", "cand_neg", "mr", SourceChannel.ONLINE_REVIEW,
            "सर्व कर्मचारी अतिशय आदराने बोलले, कोणाशीही असभ्य वर्तन झाले नाही",
            False, None, "marathi_devanagari_negated_rude_conduct",
        ),
        IndependentChallengeCase(
            "QG1-SM-30", "staff_misconduct", "cand_neg", "en", SourceChannel.ONLINE_REVIEW,
            "Manager looked drunk with exhaustion after unloading ten trucks, yet stayed courteous.",
            False, None, "metaphorical_exhaustion_idiom_courteous",
        ),
        IndependentChallengeCase(
            "QG1-SM-31", "staff_misconduct", "cand_neg", "en", SourceChannel.CALL_TRANSCRIPT,
            "Suppose a shopper asks where feedbackdesk escalation policy rules are displayed?",
            False, None, "hypothetical_policy_inquiry",
        ),
        IndependentChallengeCase(
            "QG1-SM-32", "staff_misconduct", "cand_neg", "en", SourceChannel.ONLINE_REVIEW,
            "Checkout queue dragged 18 minutes because scanner froze; cashier kept apologizing nicely",
            False, None, "ordinary_slow_queue_polite_cashier",
        ),
    ]


def export_blinded_review_kit(
    blinded_csv_path: str | Path,
    adjudication_csv_path: str | Path,
    *,
    cases: Optional[list[IndependentChallengeCase]] = None,
) -> dict[str, Any]:
    """Export strictly blinded reviewer CSV and separate adjudication template (zero machine outputs)."""
    items = cases if cases is not None else build_qg1_independent_challenge_cases()

    blind_rows = [
        {
            "case_id": c.case_id,
            "original_text": c.text,
            "language_script": c.language_script,
            "policy_domain_candidate": c.domain_candidate,
            "reviewer_expected_trigger": "",
            "reviewer_severity_assessment": "",
            "reviewer_human_review_warranted": "",
            "reviewer_id": "",
            "annotation_timestamp": "",
            "reviewer_confidence": "",
            "reviewer_notes": "",
        }
        for c in items
    ]
    adj_rows = [
        {
            "case_id": c.case_id,
            "original_text": c.text,
            "language_script": c.language_script,
            "policy_domain_candidate": c.domain_candidate,
            "reviewer_1_id": "",
            "reviewer_1_expected_trigger": "",
            "reviewer_1_severity": "",
            "reviewer_1_review_warranted": "",
            "reviewer_1_confidence": "",
            "reviewer_1_notes": "",
            "reviewer_2_id": "",
            "reviewer_2_expected_trigger": "",
            "reviewer_2_severity": "",
            "reviewer_2_review_warranted": "",
            "reviewer_2_confidence": "",
            "reviewer_2_notes": "",
            "adjudicator_id": "",
            "adjudication_timestamp": "",
            "final_expected_trigger": "",
            "final_policy_domain": "",
            "final_severity_assessment": "",
            "final_human_review_warranted": "",
            "adjudication_status": QG1_REVIEW_STATUS,
            "adjudication_notes": "",
        }
        for c in items
    ]

    b_out = Path(blinded_csv_path)
    b_out.parent.mkdir(parents=True, exist_ok=True)
    with b_out.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(BLINDED_CSV_COLUMNS))
        writer.writeheader()
        writer.writerows(sanitize_rows_for_csv(blind_rows))

    a_out = Path(adjudication_csv_path)
    a_out.parent.mkdir(parents=True, exist_ok=True)
    with a_out.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(ADJUDICATION_CSV_COLUMNS))
        writer.writeheader()
        writer.writerows(sanitize_rows_for_csv(adj_rows))

    return {
        "blinded_csv_path": str(b_out),
        "adjudication_csv_path": str(a_out),
        "case_count": len(items),
        "review_status": QG1_REVIEW_STATUS,
    }


def evaluate_qg1_candidate_suite(
    cfg: EngineConfig | None = None,
    *,
    blinded_csv_path: str | Path | None = None,
) -> dict[str, Any]:
    """Run Guardrail v2 diagnostics on QG1 candidate cases WITHOUT claiming human-grounded accuracy."""
    cfg = cfg or load_configs("configs")
    cases = build_qg1_independent_challenge_cases()

    raws = [
        RawRecord(
            record_id=c.case_id,
            source_channel=c.channel,
            store_id="ST-QG1-01",
            timestamp=datetime(2026, 12, 1, 10, 0),
            raw_text=c.text,
            provenance_tag=QG1_SUITE_TAG,
        )
        for c in cases
    ]
    norms = normalize_batch(raws)

    tp = fp = fn = tn = 0
    domain_stats: dict[str, dict[str, int]] = {
        "physical_safety": {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "support": 0, "owner_exact": 0},
        "allergens": {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "support": 0, "owner_exact": 0},
        "hygiene": {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "support": 0, "owner_exact": 0},
        "staff_misconduct": {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "support": 0, "owner_exact": 0},
    }
    false_positives: list[dict[str, Any]] = []
    false_negatives: list[dict[str, Any]] = []
    routing_errors: list[dict[str, Any]] = []
    evaluated_cases: list[dict[str, Any]] = []

    for c, norm in zip(cases, norms):
        alert = evaluate_policy_guardrail(norm, cfg.safety_lexicons)
        routed_domain = alert.matched_categories[0] if alert.matched_categories else None
        routed_owner = None
        routed_issue_label = None
        if alert.matched_categories:
            try:
                routed_domain, routed_owner, routed_issue_label = resolve_policy_domain_route(
                    alert.matched_categories, cfg.department_routing
                )
            except RoutingConfigurationError as exc:
                routing_errors.append({"case_id": c.case_id, "domain": routed_domain, "error": str(exc)})

        exp = c.candidate_expected_trigger
        act = alert.policy_flag
        if exp:
            domain_stats[c.domain_candidate]["support"] += 1

        if exp and act:
            tp += 1
            domain_stats[c.domain_candidate]["tp"] += 1
            if routed_owner == c.candidate_expected_owner:
                domain_stats[c.domain_candidate]["owner_exact"] += 1
            else:
                routing_errors.append(
                    {
                        "case_id": c.case_id,
                        "expected_owner": c.candidate_expected_owner,
                        "actual_owner": routed_owner,
                    }
                )
            outcome = "TP"
        elif (not exp) and act:
            fp += 1
            domain_stats[c.domain_candidate]["fp"] += 1
            outcome = "FP"
        elif exp and (not act):
            fn += 1
            domain_stats[c.domain_candidate]["fn"] += 1
            outcome = "FN"
        else:
            tn += 1
            domain_stats[c.domain_candidate]["tn"] += 1
            outcome = "TN"

        row = {
            **asdict(c),
            "channel": c.channel.value,
            "norm_text": norm.norm_text,
            "actual_triggered": act,
            "matched_categories": alert.matched_categories,
            "matched_spans": alert.matched_spans,
            "routed_domain": routed_domain,
            "routed_owner": routed_owner,
            "routed_issue_label": routed_issue_label,
            "verification_status": alert.verification_status.value,
            "final_severity": alert.final_severity.value if alert.final_severity else None,
            "negation_suppressed": alert.negation_suppressed,
            "is_quoted_or_denial": alert.is_quoted_or_denial,
            "is_hypothetical": alert.is_hypothetical,
            "candidate_outcome": outcome,
        }
        evaluated_cases.append(row)
        if outcome == "FP":
            false_positives.append(row)
        elif outcome == "FN":
            false_negatives.append(row)

    completed_human_reviews = 0
    if blinded_csv_path is not None and Path(blinded_csv_path).exists():
        with Path(blinded_csv_path).open("r", encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                if str(r.get("reviewer_expected_trigger", "")).strip() and str(r.get("reviewer_id", "")).strip():
                    completed_human_reviews += 1

    human_validation_status = (
        "COMPLETED_HUMAN_REVIEW" if completed_human_reviews >= len(cases) else QG1_REVIEW_STATUS
    )

    n = len(cases)
    pos = sum(1 for c in cases if c.candidate_expected_trigger)
    prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
    acc = (tp + tn) / n if n > 0 else 0.0

    per_domain_metrics: dict[str, Any] = {}
    for dom, ds in domain_stats.items():
        d_tp, d_fp, d_fn, d_tn = ds["tp"], ds["fp"], ds["fn"], ds["tn"]
        d_p = d_tp / (d_tp + d_fp) if (d_tp + d_fp) > 0 else 0.0
        d_r = d_tp / (d_tp + d_fn) if (d_tp + d_fn) > 0 else 0.0
        d_f1 = (2 * d_p * d_r / (d_p + d_r)) if (d_p + d_r) > 0 else 0.0
        d_acc = (d_tp + d_tn) / (d_tp + d_fp + d_fn + d_tn)
        per_domain_metrics[dom] = {
            "total_cases": d_tp + d_fp + d_fn + d_tn,
            "tp": d_tp,
            "fp": d_fp,
            "fn": d_fn,
            "tn": d_tn,
            "support": ds["support"],
            "owner_exact": ds["owner_exact"],
            "precision": round(d_p, 4),
            "precision_ci95": wilson_ci_95(d_tp, d_tp + d_fp),
            "recall": round(d_r, 4),
            "recall_ci95": wilson_ci_95(d_tp, d_tp + d_fn),
            "f1": round(d_f1, 4),
            "accuracy": round(d_acc, 4),
        }

    return {
        "provenance_tag": QG1_SUITE_TAG,
        "independent_validation_status": human_validation_status,
        "completed_human_reviews": completed_human_reviews,
        "human_grounded_accuracy": None if completed_human_reviews < n else round(acc, 4),
        "disclaimer": (
            "Synthetic unreviewed candidate challenge suite (author tentative expectations only; "
            "NOT human-validated ground truth and NOT real-world RT-05 accuracy)."
        ),
        "total_cases": n,
        "positive_cases": pos,
        "negative_cases": n - pos,
        "language_breakdown": {
            lang: sum(1 for c in cases if c.language_script == lang)
            for lang in sorted({c.language_script for c in cases})
        },
        "candidate_confusion_matrix": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
        "candidate_metrics_unreviewed": {
            "precision": round(prec, 4),
            "precision_ci95": wilson_ci_95(tp, tp + fp),
            "recall": round(rec, 4),
            "recall_ci95": wilson_ci_95(tp, tp + fn),
            "f1": round(f1, 4),
            "accuracy": round(acc, 4),
            "accuracy_ci95": wilson_ci_95(tp + tn, n),
        },
        "per_domain_candidate_metrics": per_domain_metrics,
        "routing_errors": routing_errors,
        "candidate_false_positives": false_positives,
        "candidate_false_negatives": false_negatives,
        "cases": evaluated_cases,
    }
