import pytest

from feedback_engine.classify import classify, make_title, mask, names_differ, tokens

CASES = [
    # text, rating, kind, category, priority
    ("Exposed wire near the billing counter", None, "problem", "safety_hazard", 1),
    ("There is a gas leak in the kitchen", None, "problem", "safety_hazard", 1),
    ("Lift is stuck with people inside", None, "problem", "safety_hazard", 1),
    ("I got food poisoning after eating here", None, "problem", "food_product_safety", 1),
    ("Someone hacked my account and used my points", None, "problem", "security_privacy", 1),
    ("The manager harassed a customer", None, "problem", "staff_conduct", 1),
    ("Found a cockroach in the bread", None, "problem", "cleanliness", 2),
    ("The milk was expired", None, "problem", "food_product_safety", 2),
    ("Freezer not working since morning", None, "problem", "equipment_failure", 2),
    ("Charged twice and still no refund", None, "problem", "payment_billing", 2),
    ("App keeps crashing when I open it", None, "problem", "app_website", 3),
    ("Rude cashier", None, "problem", "staff_service", 3),
    ("Bahut der wait karna pada", None, "problem", "service_wait", 3),
    ("दूध खराब था", None, "problem", "product_quality", 3),
    ("What time do you open on Sunday?", None, "question", "other", 3),
    ("Please add a vegan option", None, "request", "other", 4),
    ("Lovely staff, thank you", 5, "praise", "staff_service", 4),
    ("Team lunch moved to 3 pm", None, "unclear", "other", 4),
    ("", 1, "problem", "other", 3),
]


@pytest.mark.parametrize(("text", "rating", "kind", "category", "priority"), CASES)
def test_common_messages(text, rating, kind, category, priority):
    result = classify(text, rating)
    assert (result.kind, result.category, result.priority) == (kind, category, priority), result


@pytest.mark.parametrize(
    "text",
    ["There was no smell of gas", "The price was a sticker shock", "My coupon expired", "Peanut butter is out of stock",
     "No problem with billing, thanks", "Fired up the new app, love it"],
)  # fmt: skip
def test_harmless_wording_is_not_urgent(text):
    assert classify(text).priority > 1


def test_wording_alone_cannot_make_an_everyday_issue_urgent():
    result = classify("Urgent! Rude staff, third time, I will go to consumer court, never coming back", 1)
    assert result.priority == 2
    assert "Already reported before" in result.reasons


def test_title_is_the_sentence_with_the_problem():
    text = "Hello team. I visited on Friday. The card machine is not working and my number is 98765 43210. Disgusting."
    assert make_title(text) == "The card machine is not working and my number is [number]"
    assert make_title("Charged twice. This is my third complaint and still no refund.") == "Charged twice"
    assert len(make_title("problem " * 60)) <= 91
    assert mask("mail a.b@c.co") == "mail [email]"


def test_numbered_things_are_told_apart():
    assert names_differ(tokens("Freezer 2 is warm"), tokens("freezer 4 is warm"))
    assert not names_differ(tokens("Freezer 2 is warm"), tokens("The freezer is warm"))
    assert not names_differ(tokens("waited for 20 minutes"), tokens("waited for 40 minutes"))
