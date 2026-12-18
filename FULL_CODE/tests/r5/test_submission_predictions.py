"""The committed submission/R5_predictions.csv: valid, and reproducible from the selected configuration."""

from __future__ import annotations

import hashlib
import json

import pandas as pd
import pytest

from feedback_engine.r5.evalref import load_reference_evaluator
from feedback_engine.r5.experiment import prepare
from feedback_engine.r5.heads import HeadConfig, R5Classifier
from feedback_engine.r5.io import load_bundle
from feedback_engine.r5.submission import validate_predictions
from feedback_engine.r5.taxonomy import Taxonomy

from .conftest import FULL_CODE_ROOT

PRED = FULL_CODE_ROOT.parent / "submission" / "R5_predictions.csv"
SUMMARY = FULL_CODE_ROOT / "experiments" / "r5" / "phase2" / "dev_summary.json"


@pytest.fixture(scope="module")
def committed():
    if not PRED.is_file():
        pytest.skip("submission/R5_predictions.csv not generated yet")
    return PRED


def test_evaluator_loader_accepts_committed_predictions(committed):
    df = load_reference_evaluator().load_predictions(committed)
    assert df["feedback_id"].is_unique


def test_committed_predictions_cover_every_feedback_row(committed, r5_data_dir):
    b = load_bundle(r5_data_dir / "feedback.csv")
    df = validate_predictions(committed, b.feedback["feedback_id"], Taxonomy.from_frame(b.taxonomy).ids)
    assert len(df) == len(b.feedback)


def test_committed_predictions_reproduce_byte_for_byte(committed, r5_data_dir, tmp_path):
    b = load_bundle(r5_data_dir / "feedback.csv")
    cfg = HeadConfig(**json.loads(SUMMARY.read_text())["selected_config"])
    fb, lab = prepare(b)
    pred = R5Classifier(Taxonomy.from_frame(b.taxonomy), cfg).fit(lab).predict(fb)
    out = tmp_path / "R5_predictions.csv"
    pred[["feedback_id", "issue_type_id", "severity", "actionable"]].to_csv(out, index=False)

    def digest(p):
        return hashlib.sha256(p.read_bytes()).hexdigest()

    assert digest(out) == digest(committed)


def test_identical_texts_carry_one_issue_type(committed, r5_data_dir):
    """Organiser guarantee: identical texts always carry the same issue type (raw and normalised text)."""
    from feedback_engine.r5.features import normalise_text

    fb = load_bundle(r5_data_dir / "feedback.csv").feedback[["feedback_id", "text"]]
    m = fb.merge(pd.read_csv(committed, dtype=str), on="feedback_id")
    assert (m.groupby("text")["issue_type_id"].nunique() == 1).all()
    assert (m.groupby(m["text"].map(normalise_text))["issue_type_id"].nunique() == 1).all()
