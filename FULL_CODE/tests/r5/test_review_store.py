"""Persistent human review: append-only history, predictions preserved, link precision."""

from __future__ import annotations

import pytest

from feedback_engine.r5.product.review_store import ReviewStore

MODEL = {"issue_type_id": "A", "severity": "high", "actionable": 1}


def test_decisions_persist_and_never_overwrite_the_prediction(tmp_path):
    db = tmp_path / "r.sqlite"
    s = ReviewStore(db)
    s.record_decision("F1", "confirmed", MODEL, queue="safety", reviewer="lead")
    s.record_decision(
        "F1", "corrected", MODEL, queue="safety", human={"issue_type_id": "B", "severity": "critical", "actionable": 1}
    )
    s.record_decision("F2", "rejected", MODEL, queue="team")
    s2 = ReviewStore(db)  # a new process sees the same data
    hist = s2.record_history(feedback_id="F1")
    assert list(hist["decision"]) == ["confirmed", "corrected"]
    assert set(hist["model_issue_type_id"]) == {"A"} and set(hist["model_severity"]) == {"high"}
    latest = s2.latest().set_index("feedback_id")
    assert latest.loc["F1", "decision"] == "corrected" and latest.loc["F1", "human_issue_type_id"] == "B"
    summ = s2.record_summary()
    assert summ["reviewed"] == 2 and summ["issue_changed"] == 1 and summ["severity_changed"] == 1
    with pytest.raises(ValueError):
        s2.record_decision("F3", "maybe", MODEL, queue="x")


def test_link_reviews_give_human_precision_and_disagreements(tmp_path):
    s = ReviewStore(tmp_path / "r.sqlite")
    s.link_decision("B", "A", "probable", "same incident")
    s.link_decision("C", "D", "probable", "different incidents")
    s.link_decision("C", "D", "probable", "same incident")  # changed mind: latest verdict counts
    s.link_decision("E", "F", "probable", "different incidents")
    s.link_decision("G", "H", "possible", "unclear")
    summ = s.link_summary().set_index("model_label")
    assert summ.loc["probable", "reviewed"] == 3
    assert summ.loc["probable", "precision"] == pytest.approx(2 / 3, abs=1e-4)
    assert (
        summ.loc["possible", "precision"] is None
        or summ.loc["possible", "precision"] != summ.loc["possible", "precision"]
    )
    dis = s.link_disagreements()
    assert list(zip(dis["feedback_id_a"], dis["feedback_id_b"], strict=False)) == [("E", "F")]
