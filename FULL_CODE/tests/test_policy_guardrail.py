"""Test Suites 5, 6 & 7: Safety guardrail, adversarial negation/quotes, and policy override."""

from datetime import datetime

from feedback_engine.config import load_configs
from feedback_engine.contracts import Disposition, RawRecord, SeverityLevel, SourceChannel, VerificationStatus
from feedback_engine.normalisation import normalize_record
from feedback_engine.policy import evaluate_policy_batch, evaluate_policy_guardrail


def _eval(text: str, channel: SourceChannel = SourceChannel.ONLINE_REVIEW):
    cfg = load_configs("configs")
    rec = RawRecord(
        record_id="REC-P1",
        source_channel=channel,
        store_id="S-01",
        timestamp=datetime(2026, 11, 12, 9, 0),
        raw_text=text,
    )
    norm = normalize_record(rec)
    return evaluate_policy_guardrail(norm, cfg.safety_lexicons)


def test_adversarial_policy_recall_and_negation_traps():
    # Genuine hazards that MUST trigger even with negation/contrast/quotes/typos/transliteration
    must_trigger = [
        ("No injury, but there is an exposed wire near counter", "physical_safety"),
        ("The shop claims there is no allergen risk, but the label contains peanuts", "allergens"),
        ("Not dirty, but there are rats near the storage area", "hygiene"),
        ("Staff said no cockroach was inside, saw one near curd", "hygiene"),
        ("What if someone with peanut allergy eats this mislabeled pack?", "allergens"),
        ("Cockrach found in dairy shelf and badtamizi by cashier", "hygiene"),
        ("doodh me keeda nikla aur staff ne gaali di", "staff_misconduct"),
        ("paal la karappanpoochi iruku staff thittinar", "hygiene"),
        ("annat burshi lagli ani staff ne asabhya vartan kele", "hygiene"),
    ]
    for txt, expected_cat in must_trigger:
        alert = _eval(txt)
        assert alert.policy_flag is True, f"Missed policy hazard on: {txt!r}"
        assert expected_cat in alert.matched_categories, (
            f"Missing {expected_cat} in {alert.matched_categories} for {txt!r}"
        )
        assert alert.final_severity == SeverityLevel.HIGH
        assert alert.disposition == Disposition.HIGH_SAFETY_REVIEW
        assert alert.verification_status == VerificationStatus.UNVERIFIED
        assert alert.requires_human_review is True
        assert len(alert.matched_spans) >= 1


def test_clean_single_clause_negation_does_not_false_trigger():
    clean_negated = [
        "No hygiene issues at all, store floor is spotless.",
        "Zero allergen problem, labels are super clear.",
        "Billing counter had no misconduct, polite staff.",
    ]
    for txt in clean_negated:
        alert = _eval(txt)
        assert alert.policy_flag is False, f"False policy alert on negated clean text: {txt!r}"
        assert alert.negation_suppressed is True


def test_guardrail_v2_clause_context_and_section4_examples():
    # 1. Mixed clean + negated clause before contrastive hazard
    a1 = _eval("The floor was clean, no spills, but an exposed wire sparked near the freezer.")
    assert a1.policy_flag is True
    assert "physical_safety" in a1.matched_categories
    assert a1.verification_status == VerificationStatus.UNVERIFIED

    # 2. Staff denial contradicted by affirmed allergen evidence
    a2 = _eval("Staff claimed there was no allergen risk, but peanuts were found in the biscuit packet.")
    assert a2.policy_flag is True
    assert "allergens" in a2.matched_categories
    assert a2.is_quoted_or_denial is True

    # 3. Semicolon split with reversed phrasing "wire exposed"
    a3 = _eval("Customer said the cooler was safe; technician found the wire exposed.")
    assert a3.policy_flag is True
    assert "physical_safety" in a3.matched_categories

    # 4. Partial clause negation before positive live-wire clause
    a4 = _eval("There was no shock, but the exposed live wire is still hanging.")
    assert a4.policy_flag is True
    assert "physical_safety" in a4.matched_categories
    assert a4.negation_suppressed is True

    # 5. Benign generic denial must NOT fire a safety alert
    a5 = _eval("The employee denied the allegation.")
    assert a5.policy_flag is False

    # 6. Informational ingredient question without mislabelling/reaction must NOT fire
    a6 = _eval("The customer asked whether the product might contain peanuts.")
    assert a6.policy_flag is False
    assert a6.is_hypothetical is True

    # 7. Preventive rodent trap + negated rodent infestation must NOT fire
    a7 = _eval("The store had a rodent trap installed, but no rodent infestation was observed.")
    assert a7.policy_flag is False


def test_guardrail_v2_scoped_negation_multilingual_and_ambiguous_disambiguation():
    # Trailing "and no caution sign" / "not repaired" / Tamil "warning illa" must NOT mute hazards
    for txt, dom in [
        ("Broken glass bottles scattered in aisle 4 with slippery wet floor and no caution sign", "physical_safety"),
        (
            "Someone could get electric shock if that exposed wire by freezer 2 is not repaired immediately",
            "physical_safety",
        ),
        ("Biscuit la allergen warning illa peanut iruku baby ku allergic reaction vandhuchu", "allergens"),
        # Indic matra-safe Devanagari & Tamil scripts
        ("दुकान में चूहों और कॉकरोच की वजह से एक्सपायर्ड और सड़ा हुआ दूध बिक रहा है", "hygiene"),
        ("फ्रीज़र के पास खुली बिजली की तार से करंट और शॉक का खतरा है", "physical_safety"),
        ("பால் பிரிட்ஜ் அருகில் கரப்பான் பூச்சி மற்றும் கெட்டுப்போன உணவு நாற்றம் உள்ளது", "hygiene"),
        ("தரையில் உடைந்த கண்ணாடி சிதறியுள்ளது மின்சார கம்பி திறந்துள்ளது ஷாக் அடிக்கிறது", "physical_safety"),
        ("स्टोअरमध्ये उंदीर आणि झुरळ फिरत आहेत तसेच एक्सपायर्ड माल विकला जात आहे", "hygiene"),
    ]:
        alert = _eval(txt)
        assert alert.policy_flag is True, f"Expected trigger on {txt!r}"
        assert dom in alert.matched_categories
        assert alert.disposition == Disposition.HIGH_SAFETY_REVIEW
        assert alert.verification_status == VerificationStatus.UNVERIFIED
        assert alert.requires_human_review is True

    # Benign ambiguous unigrams & clearances stay suppressed cleanly
    for benign in [
        "Sticker shock on organic olive oil prices today, billing receipt matched shelf tag",
        "What if my wire transfer refund takes five business days? Helpdesk explained politely",
        "Bought rodent trap glue pads from the hardware aisle — checkout counter was quick",
        "Customer service called back promptly regarding expired coupon promo code on my bill",
        "Diwali lighting aur sparklers decoration bahar entrance pe bahut sundar lag raha tha",
        "Health inspector confirmed no allergen contamination in the bakery preparation counter.",
        "दुकान में कोई चूहा या कॉकरोच नहीं है, सब साफ सुथरा है।",
        "கடையில் கரப்பான் பூச்சி இல்லை, மிகவும் சுத்தமாக உள்ளது.",
    ]:
        alert = _eval(benign)
        assert alert.policy_flag is False, f"Unexpected false positive on {benign!r}: {alert.matched_spans}"

    # Recall safety guarantee: benign idiom in same text as real hazard MUST still trigger hazard
    mixed = _eval("Sticker shock on olive oil prices aside, the aisle had broken glass everywhere.")
    assert mixed.policy_flag is True
    assert "physical_safety" in mixed.matched_categories


def test_guardrail_v2_preserves_routing_ml_independence_and_volume_one_invariant():
    from feedback_engine.contracts import (
        AnomalySignal,
        DeduplicationResult,
        DedupStatus,
        PredictionOutput,
        StoreMasterRecord,
    )
    from feedback_engine.routing import build_escalations

    cfg = load_configs("configs")
    t0 = datetime(2026, 11, 20, 10, 0)
    stores = {"ST-V2": StoreMasterRecord(store_id="ST-V2", region="West", store_size=5000.0)}

    # Volume-1 safety message mispredicted by ML as Pricing_Promotion_Error (LOW)
    r_saf = RawRecord(
        record_id="REC-V2-SAF",
        source_channel=SourceChannel.ONLINE_REVIEW,
        store_id="ST-V2",
        timestamp=t0,
        raw_text="Broken glass near dairy shelf and no caution sign",
    )
    # Ordinary single non-safety negative review (must NOT escalate statistically)
    r_ord = RawRecord(
        record_id="REC-V2-ORD",
        source_channel=SourceChannel.APP_RATING,
        store_id="ST-V2",
        timestamp=t0,
        raw_text="Sticker shock on prices and slow queue today",
    )
    norms = [normalize_record(r_saf), normalize_record(r_ord)]
    pols = [evaluate_policy_guardrail(n, cfg.safety_lexicons) for n in norms]
    assert pols[0].policy_flag is True
    assert pols[1].policy_flag is False

    preds = [
        PredictionOutput(
            record_id="REC-V2-SAF",
            pred_issue="Pricing_Promotion_Error",
            issue_confidence=0.81,
            pred_severity=SeverityLevel.LOW,
            severity_confidence=0.62,
            actionability_prob=0.91,
            pred_actionable=True,
            model_version="v2-test",
        ),
        PredictionOutput(
            record_id="REC-V2-ORD",
            pred_issue="Pricing_Promotion_Error",
            issue_confidence=0.88,
            pred_severity=SeverityLevel.MEDIUM,
            severity_confidence=0.77,
            actionability_prob=0.85,
            pred_actionable=True,
            model_version="v2-test",
        ),
    ]
    dedups = [
        DeduplicationResult(
            record_id=r.record_id,
            canonical_record_id=r.record_id,
            dedup_group_id=f"DG-{r.record_id}",
            source_record_ids=[r.record_id],
            dedup_status=DedupStatus.UNIQUE,
            eligible_for_counting=True,
            reason="Unique",
        )
        for r in (r_saf, r_ord)
    ]
    # Statistical signal deliberately sub-threshold (by_adjusted_q = 0.45) to verify stat suppression cannot override policy vol=1
    anoms = [
        AnomalySignal(
            store_id="ST-V2",
            region="West",
            issue_type="Pricing_Promotion_Error",
            horizon_start=t0,
            horizon_end=t0,
            observed_horizon_count=2,
            independent_report_count=2,
            distinct_channels=2,
            expected_rate_daily=1.5,
            exposure_weight=1.0,
            cold_start_status=False,
            baseline_source="posterior",
            negbin_r=2.0,
            negbin_p=0.5,
            burst_p_value=0.35,
            burst_horizon_p_value=0.40,
            cusum_max_stat=0.5,
            cusum_p_value=0.45,
            combined_p_value=0.45,
            by_adjusted_q=0.45,
        )
    ]

    escs = build_escalations([r_saf, r_ord], stores, pols, preds, dedups, anoms, cfg.department_routing, cfg.stats)
    saf_esc = next(e for e in escs if e.policy_flag)
    ord_esc = next(e for e in escs if not e.policy_flag)

    assert saf_esc.disposition == Disposition.HIGH_SAFETY_REVIEW
    assert saf_esc.verification_status == VerificationStatus.UNVERIFIED
    assert saf_esc.requires_human_review is True
    assert saf_esc.owning_function == "Store Ops"
    assert saf_esc.pred_issue == "Pricing_Promotion_Error"
    assert saf_esc.pred_severity == SeverityLevel.LOW
    assert saf_esc.final_severity == SeverityLevel.HIGH

    assert ord_esc.disposition == Disposition.WATCHLIST
    assert ord_esc.owning_function == "Merchandising"


def test_evaluate_policy_batch_matches_single_record_semantics_and_config_mutations():
    """Verify batch rule compilation, prefilters, and fuzzy memoization preserve exact single-record behavior."""
    import copy

    cfg = load_configs("configs")
    t0 = datetime(2026, 11, 12, 9, 0)
    samples = [
        "No injury, but there is an exposed wire near freezer",
        "Freezer cooling unit is weak and delayed",
        "cockrach in milk crate and sticker shock on counter",
        "staff claimed there was no allergen issue, contains peanuts",
        "Inspector confirmed no hazard found and wire transfer approved",
        "कॉकरोच दिखा और बदबू आ रही थी, लेकिन स्टाफ ने गाली नहीं दी",
        "கடலை அலர்ஜி இல்லை ஆனால் உடைந்த கண்ணாடி உள்ளது",
        "severe anaphylaxs reaction after eating unmarked sweet",
    ]
    norms = [
        normalize_record(
            RawRecord(
                record_id=f"PAR-{idx}",
                source_channel=SourceChannel.ONLINE_REVIEW,
                store_id="ST-PAR",
                timestamp=t0,
                raw_text=txt,
            )
        )
        for idx, txt in enumerate(samples)
    ]
    batch_out = evaluate_policy_batch(norms, cfg.safety_lexicons)
    single_out = [evaluate_policy_guardrail(n, cfg.safety_lexicons) for n in norms]
    assert batch_out == single_out

    # Custom config mutation must produce a separate cache key and never leak stale memoized results
    custom_cfg = copy.deepcopy(cfg.safety_lexicons)
    custom_cfg["fuzzy_matching"]["similarity_threshold"] = 99
    strict_batch = evaluate_policy_batch(norms, custom_cfg)
    strict_single = [evaluate_policy_guardrail(n, custom_cfg) for n in norms]
    assert strict_batch == strict_single
    # Tightening fuzzy threshold to 99 drops pure typo-based match ("anaphylaxs"~anaphylaxis) while keeping exact hits
    assert strict_batch[-1].policy_flag is False
    assert batch_out[-1].policy_flag is True
