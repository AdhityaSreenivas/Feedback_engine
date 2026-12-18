"""The optional wider P1 rule: off by default (nothing changes), and when on it adds every predicted
high-severity record to P1 in the dashboard view only."""

from __future__ import annotations

import json
from dataclasses import replace

import pandas as pd
import pytest

from feedback_engine.r5.io import load_bundle
from feedback_engine.r5.product.config import ProductConfig
from feedback_engine.r5.product.overview import period_records
from feedback_engine.r5.product.view_model import build_week_view, escalation_rule
from feedback_engine.r5.settings import product_settings

from .conftest import FULL_CODE_ROOT

ROOT = FULL_CODE_ROOT.parent


@pytest.fixture(scope="module")
def inputs(r5_data_dir):
    b = load_bundle(r5_data_dir / "feedback.csv")
    pred = pd.read_csv(ROOT / "submission" / "R5_predictions.csv", dtype=str)
    flags = pd.read_csv(ROOT / "submission" / "R5_emerging_flags.csv", dtype=str, keep_default_na=False)
    week = pd.Timestamp(b.calendar["week_start"].iloc[len(b.calendar) // 2]).strftime("%Y-%m-%d")
    return b, pred, flags, week


def test_setting_is_off_by_default_in_code_and_in_product_json():
    assert ProductConfig().p1_escalate_all_high is False
    assert json.loads((FULL_CODE_ROOT / "configs" / "r5" / "product.json").read_text())["p1_escalate_all_high"] is False
    assert product_settings().p1_escalate_all_high is False


def test_default_view_equals_the_explicit_off_view(inputs):
    b, pred, flags, week = inputs
    default = build_week_view(b, pred, flags, week)
    off = build_week_view(b, pred, flags, week, cfg=replace(ProductConfig(), p1_escalate_all_high=False))
    assert list(default.safety_queue["feedback_id"]) == list(off.safety_queue["feedback_id"])
    assert escalation_rule(5) == escalation_rule(5, False)


def test_wider_rule_adds_exactly_the_predicted_high_severity_records(inputs):
    b, pred, flags, week = inputs
    off = build_week_view(b, pred, flags, week)
    on = build_week_view(b, pred, flags, week, cfg=replace(ProductConfig(), p1_escalate_all_high=True))
    ids_off, ids_on = set(off.safety_queue["feedback_id"]), set(on.safety_queue["feedback_id"])
    assert ids_off <= ids_on
    rec = on.records.set_index("feedback_id")
    this_week = rec[rec["this_week"]]
    expected = ids_off | set(this_week.index[this_week["severity"].isin(["high", "critical"])])
    assert ids_on == expected
    assert len(ids_on) > len(ids_off)
    assert "wider rule" in escalation_rule(5, True)
    # predictions themselves are untouched
    assert (rec["severity"] == pred.set_index("feedback_id").loc[rec.index, "severity"]).all()


def test_overview_records_follow_the_same_switch(inputs):
    b, pred, _, _ = inputs
    off, on = period_records(b, pred), period_records(b, pred, wider_p1=True)
    assert (on["p1"] == (off["p1"] | off["high_or_critical"])).all()
    assert on["p1"].sum() > off["p1"].sum()
