"""Test Suites 5, 6 & 7: Safety guardrail, adversarial negation/quotes, and policy override."""

from datetime import datetime
from feedback_engine.config import load_configs
from feedback_engine.contracts import Disposition, RawRecord, SeverityLevel, SourceChannel, VerificationStatus
from feedback_engine.normalisation import normalize_record
from feedback_engine.policy import evaluate_policy_guardrail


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
        assert expected_cat in alert.matched_categories, f"Missing {expected_cat} in {alert.matched_categories} for {txt!r}"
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
