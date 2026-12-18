"""Model credibility: six dimensions, each Measured, Estimated or Unknown, and no single credibility score."""

from __future__ import annotations

from pathlib import Path

from feedback_engine.r5.product.credibility import build_dimensions


def test_credibility_has_six_dimensions_and_no_single_score():
    dims = build_dimensions()
    assert [d.key for d in dims] == ["data", "evaluation", "safety", "emerging", "evidence", "human"]
    assert all(d.status in {"Measured", "Estimated", "Unknown"} for d in dims)
    hidden = [e for d in dims for e in d.evidence if "Hidden" in e.label]
    assert hidden and hidden[0].basis == "Unknown"
    assert not any("credibility" in e.label.lower() and "%" in e.value for d in dims for e in d.evidence)
    assert Path(__file__).exists()
