"""Phase 6 on-site drills: each change is made in a data or settings file only, and the system adapts.

Every drill copies the organiser data to a temporary folder, edits a CSV or a settings JSON there as a person
would on site, and checks that the classifier, detector, view-model and PDFs pick the change up with no code
edit. ``docs/r5/ONSITE_PLAYBOOK.md`` lists the file to edit for each drill and how long it took.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import fields
from pathlib import Path

import pandas as pd
import pytest

from feedback_engine.r5.detector import DetectorConfig, run_week
from feedback_engine.r5.detector.core import ModelCache
from feedback_engine.r5.experiment import prepare
from feedback_engine.r5.heads import R5Classifier
from feedback_engine.r5.io import load_bundle
from feedback_engine.r5.model_configs import SELECTED
from feedback_engine.r5.product.config import ProductConfig
from feedback_engine.r5.product.pdf import render_region_pdf
from feedback_engine.r5.product.view_model import build_week_view, escalation_rule
from feedback_engine.r5.settings import (
    DETECTOR_CONFIG_PATH,
    PRODUCT_CONFIG_PATH,
    SettingsError,
    detector_settings,
    load_settings,
    product_settings,
)
from feedback_engine.r5.submission import validate_flags, validate_predictions
from feedback_engine.r5.taxonomy import Taxonomy

REPO = Path(__file__).resolve().parents[3]
CSV = {"dtype": str, "keep_default_na": False}


def _copy_data(src: Path, dst: Path) -> Path:
    dst.mkdir(parents=True, exist_ok=True)
    for f in src.glob("*.csv"):
        shutil.copy2(f, dst / f.name)
    return dst


def _hidden_monday(bundle, i: int = 5) -> str:
    cal = bundle.calendar
    return cal.loc[cal["labelled_period"] == "test", "week_start"].dt.strftime("%Y-%m-%d").tolist()[i]


def _submitted():
    pred = pd.read_csv(REPO / "submission" / "R5_predictions.csv", **CSV)
    flags = pd.read_csv(REPO / "submission" / "R5_emerging_flags.csv", **CSV)
    return pred, flags


# ------------------------------------------------------------------ settings files equal the defaults
def test_committed_settings_files_equal_the_code_defaults():
    """Until someone edits them on site, the settings files change nothing (scores stay as submitted)."""
    assert detector_settings() == DetectorConfig()
    assert product_settings() == ProductConfig()
    for path, cls in ((DETECTOR_CONFIG_PATH, DetectorConfig), (PRODUCT_CONFIG_PATH, ProductConfig)):
        keys = {k for k in json.loads(path.read_text()) if not k.startswith("_")}
        assert keys == {f.name for f in fields(cls)}, f"{path.name} should list every setting"


def test_settings_typos_and_wrong_types_are_errors(tmp_path):
    bad = tmp_path / "d.json"
    bad.write_text(json.dumps({"max_flag_per_week": 2}))
    with pytest.raises(SettingsError, match="unknown setting"):
        load_settings(DetectorConfig, bad)
    bad.write_text(json.dumps({"max_flags_per_week": "2"}))
    with pytest.raises(SettingsError, match="must be int"):
        load_settings(DetectorConfig, bad)
    assert load_settings(DetectorConfig, tmp_path / "missing.json") == DetectorConfig()


# ------------------------------------------------------------------ drill 1: a new issue category
def test_drill_new_issue_category(r5_data_dir, tmp_path):
    """Add IT31 to issue_taxonomy.csv and give it labelled examples: it is predicted, routed and validated."""
    d = _copy_data(r5_data_dir, tmp_path / "data")
    tax = pd.read_csv(d / "issue_taxonomy.csv", **CSV)
    new = tax[tax["issue_type_id"] == "IT12"].copy()
    new["issue_type_id"] = "IT31"
    new["issue_type"] = "Trolley / basket shortage"
    new["owner_function"] = "Store Ops"
    new["policy_severity_floor"] = "high"
    pd.concat([tax, new]).to_csv(d / "issue_taxonomy.csv", index=False)
    # The organisers' new labels for it (simulated by relabelling one existing type's examples).
    lab = pd.read_csv(d / "feedback_labels_train.csv", **CSV)
    lab.loc[lab["issue_type_id"] == "IT12", "issue_type_id"] = "IT31"
    lab.to_csv(d / "feedback_labels_train.csv", index=False)

    b = load_bundle(d / "feedback.csv")
    t = Taxonomy.from_frame(b.taxonomy)
    assert "IT31" in t.ids and "IT31" in t.high_floor_ids
    fb, labelled = prepare(b)
    pred = R5Classifier(t, SELECTED).fit(labelled).predict(fb)
    out = pred[["feedback_id", "issue_type_id", "severity", "actionable"]]
    validate_predictions(out, b.feedback["feedback_id"], t.ids)
    it31 = out[out["issue_type_id"] == "IT31"]
    assert len(it31) > 0, "the new category is predicted"
    assert set(it31["severity"]) <= {"high", "critical"}, "its taxonomy floor is applied"

    week = _hidden_monday(b)
    res = run_week(b, week, cache=ModelCache())
    validate_flags(res.flags, b.calendar, b.stores, t.ids)
    view = build_week_view(b, out, res.flags, week, precision_statement="p")
    routed = pd.concat(view.team_queues.values())
    assert (routed.loc[routed["issue_type_id"] == "IT31", "issue_type"] == "Trolley / basket shortage").all()


# ------------------------------------------------------------------ drill 2: owner or severity floor
def test_drill_change_owner_and_severity_floor(r5_data_dir, tmp_path):
    d = _copy_data(r5_data_dir, tmp_path / "data")
    tax = pd.read_csv(d / "issue_taxonomy.csv", **CSV)
    tax.loc[tax["issue_type_id"] == "IT01", ["owner_function", "policy_severity_floor"]] = ["Digital", "high"]
    tax.to_csv(d / "issue_taxonomy.csv", index=False)
    b = load_bundle(d / "feedback.csv")
    t = Taxonomy.from_frame(b.taxonomy)
    assert t.owners["IT01"] == "Digital" and "IT01" in t.high_floor_ids

    pred, flags = _submitted()
    week = _hidden_monday(b)
    view = build_week_view(b, pred, flags, week, precision_statement="p")
    digital = view.team_queues.get("Digital", pd.DataFrame(columns=["issue_type_id"]))
    store_ops = view.team_queues.get("Store Ops", pd.DataFrame(columns=["issue_type_id"]))
    assert "IT01" in set(digital["issue_type_id"]), "IT01 is now routed to Digital"
    assert "IT01" not in set(store_ops["issue_type_id"])
    # The detector's safety handling reads the same floors.
    res = run_week(b, week, cfg=DetectorConfig(safety_boost=0.25), cache=ModelCache())
    assert len(res.flags) <= DetectorConfig().max_flags_per_week


# ------------------------------------------------------------------ drill 3: flag budget, evidence threshold
def test_drill_flag_budget_and_evidence_threshold(r5_data_dir, tmp_path):
    settings = tmp_path / "detector.json"
    settings.write_text(json.dumps({"max_flags_per_week": 1, "evidence_min_confidence": 0.7, "min_evidence": 3}))
    cfg = detector_settings(settings)
    assert (cfg.max_flags_per_week, cfg.evidence_min_confidence, cfg.min_evidence) == (1, 0.7, 3)
    b = load_bundle(r5_data_dir / "feedback.csv")
    cache = ModelCache()
    for i in (3, 6, 9):
        res = run_week(b, _hidden_monday(b, i), cfg=cfg, cache=cache)
        assert len(res.flags) <= 1
        for ids in res.flags["evidence_feedback_ids"]:
            assert len(ids.split(";")) >= 3


# ------------------------------------------------------------------ drill 4: a new channel
def test_drill_new_channel_value(r5_data_dir, tmp_path):
    d = _copy_data(r5_data_dir, tmp_path / "data")
    fb = pd.read_csv(d / "feedback.csv", **CSV)
    pick = fb.index[fb["channel"] == "in_app"][::7]
    fb.loc[pick, "channel"] = "whatsapp_business"
    fb.to_csv(d / "feedback.csv", index=False)
    b = load_bundle(d / "feedback.csv")
    week = _hidden_monday(b)
    res = run_week(b, week, cache=ModelCache())
    t = Taxonomy.from_frame(b.taxonomy)
    validate_flags(res.flags, b.calendar, b.stores, t.ids)
    pred, _ = _submitted()
    view = build_week_view(b, pred, res.flags, week, precision_statement="p")
    assert "whatsapp_business" in set(view.records["channel"])
    assert len(view.association.record_state) == len(view.records)


# ------------------------------------------------------------------ drill 5: a new store in a new region
def test_drill_new_store_and_region(r5_data_dir, tmp_path):
    d = _copy_data(r5_data_dir, tmp_path / "data")
    stores = pd.read_csv(d / "store_master.csv", **CSV)
    row = stores.iloc[[0]].copy()
    row["store_id"] = "ST-ZZ001"
    row["store_name"] = "Saffron Express Baner"
    row["region"] = "Pune Metro"
    row["avg_weekly_footfall"] = "4000"
    pd.concat([stores, row]).to_csv(d / "store_master.csv", index=False)
    b0 = load_bundle(d / "feedback.csv")
    week = _hidden_monday(b0)
    fb = pd.read_csv(d / "feedback.csv", **CSV)
    in_week = pd.to_datetime(fb["created_at"]).between(pd.Timestamp(week), pd.Timestamp(week) + pd.Timedelta(days=7))
    pick = fb.index[in_week & (fb["store_id"] != "")][:40]
    fb.loc[pick, "store_id"] = "ST-ZZ001"
    fb.to_csv(d / "feedback.csv", index=False)

    b = load_bundle(d / "feedback.csv")
    res = run_week(b, week, cache=ModelCache())
    pred, _ = _submitted()
    view = build_week_view(b, pred, res.flags, week, precision_statement="p")
    assert "Pune Metro" in view.regions
    assert render_region_pdf(view, "Pune Metro", tmp_path / "brief.pdf") == 1


# ------------------------------------------------------------------ drill 6: brief top-N and quotes
def test_drill_brief_top_n(r5_data_dir, tmp_path):
    settings = tmp_path / "product.json"
    settings.write_text(json.dumps({"top_n": 3, "quotes_per_issue": 1, "trend_up": 0.5}))
    cfg = product_settings(settings)
    b = load_bundle(r5_data_dir / "feedback.csv")
    pred, flags = _submitted()
    week = _hidden_monday(b)
    view = build_week_view(b, pred, flags, week, cfg=cfg, precision_statement="p")
    for region in view.regions.values():
        assert len(region.top_issues) <= 3
        assert all(len(i.quotes) <= 1 for i in region.top_issues)
    assert "top 3" in escalation_rule(view.config["top_n"])
    reg = sorted(view.regions)[0]
    assert render_region_pdf(view, reg, tmp_path / "brief.pdf") == 1
