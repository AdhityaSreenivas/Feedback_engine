"""Custom Dataset Lab: validation report, isolated workspaces, leak-free time split, predict-only honesty."""

from __future__ import annotations

import pandas as pd
import pytest

from feedback_engine.r5.lab import runner
from feedback_engine.r5.lab.config import LabConfig
from feedback_engine.r5.lab.demo_bundle import build_public_slice, build_synthetic_bundle
from feedback_engine.r5.lab.validate import FAIL, PASS, validate_bundle
from feedback_engine.r5.lab.workspace import create_workspace, delete_workspace, list_workspaces, stage_uploads


@pytest.fixture()
def synthetic_ws(tmp_path, r5_data_dir):
    ws = create_workspace("synthetic", root=tmp_path)
    build_synthetic_bundle(r5_data_dir, ws, weeks=6, per_week=80)
    stage_uploads(ws)
    return ws


def test_workspaces_live_under_their_root_and_delete_is_confined(tmp_path, synthetic_ws):
    assert tmp_path in synthetic_ws.path.parents
    assert [w.id for w in list_workspaces(tmp_path)] == [synthetic_ws.id]
    other = create_workspace("x", root=tmp_path / "elsewhere")
    with pytest.raises(ValueError, match="Refusing"):
        delete_workspace(other, root=tmp_path / "not-a-parent")
    delete_workspace(other, root=tmp_path / "elsewhere")
    assert not other.path.exists()


def test_validation_passes_a_good_bundle_and_never_changes_files(synthetic_ws):
    before = {p.name: p.read_bytes() for p in synthetic_ws.data_dir.glob("*.csv")}
    rep = validate_bundle(synthetic_ws.data_dir)
    assert rep.can_predict and rep.can_train
    assert FAIL not in set(rep.frame()["status"])
    assert {p.name: p.read_bytes() for p in synthetic_ws.data_dir.glob("*.csv")} == before
    assert "| Area | Check | Status | Detail |" in rep.to_markdown()


def test_validation_reports_failures(synthetic_ws):
    d = synthetic_ws.data_dir
    fb = pd.read_csv(d / "feedback.csv", dtype=str, keep_default_na=False)
    fb.loc[0, "created_at"] = "18/12/2026"
    fb.loc[1, "feedback_id"] = fb.loc[2, "feedback_id"]
    fb.loc[3, "channel"] = "whatsapp"
    fb.to_csv(d / "feedback.csv", index=False)
    (d / "store_master.csv").unlink()
    rep = validate_bundle(d)
    f = rep.frame().set_index(["area", "check"])["status"]
    assert f[("feedback.csv", "created_at format")] == FAIL
    assert f[("feedback.csv", "Unique feedback_id")] == FAIL
    assert f[("feedback.csv", "Known channels")] != PASS
    assert f[("bundle", "store_master.csv present")] == FAIL
    assert not rep.can_predict and not rep.can_train


def test_time_split_trains_only_on_earlier_weeks(synthetic_ws, monkeypatch):
    seen = {}
    real_fit = runner.R5Classifier.fit

    def spy(self, train, unlabelled=None):
        seen["train"] = train.copy()
        return real_fit(self, train, unlabelled)

    monkeypatch.setattr(runner.R5Classifier, "fit", spy)
    m = runner.run_train_evaluate(synthetic_ws, LabConfig(test_week_share=0.34))
    tr, te = m["split"]["train_weeks"], m["split"]["test_weeks"]
    assert max(tr) < min(te)
    assert set(seen["train"]["week"].astype(int)) <= set(tr)
    pred = pd.read_csv(next(synthetic_ws.runs_dir.glob("*")) / "predictions.csv", dtype=str)
    assert not set(pred["feedback_id"]) & set(seen["train"]["feedback_id"])
    assert pd.Timestamp(m["split"]["train_last_record"]) < pd.Timestamp(m["split"]["test_first_record"])
    for k in ("official", "safety", "severity_confusion", "issue_per_class", "caveat"):
        assert k in m


def test_predict_only_never_scores_rows_seen_in_official_training(tmp_path, r5_data_dir):
    ws = create_workspace("slice", root=tmp_path)
    build_public_slice(r5_data_dir, ws)
    stage_uploads(ws)
    official = runner.train_official(r5_data_dir)
    m = runner.run_predict_only(ws, official)
    assert m["evaluation"]["status"] == "unverifiable"
    assert m["summary"]["classification_score"] is None
    assert "in-sample" in m["evaluation"]["reason"]
