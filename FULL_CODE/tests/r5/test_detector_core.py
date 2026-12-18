"""Detector core: causality, budget, evidence and repeat rules on the real data."""

from __future__ import annotations

import pandas as pd
import pytest

from feedback_engine.r5.detector import DetectorConfig, run_week
from feedback_engine.r5.detector.core import ModelCache, _select
from feedback_engine.r5.io import load_bundle
from feedback_engine.r5.submission import validate_flags
from feedback_engine.r5.taxonomy import Taxonomy
from feedback_engine.r5.weeks import as_of_window


@pytest.fixture(scope="module")
def bundle(r5_data_dir):
    return load_bundle(r5_data_dir / "feedback.csv")


@pytest.fixture(scope="module")
def hidden_mondays(bundle):
    cal = bundle.calendar
    return cal.loc[cal["labelled_period"] == "test", "week_start"].dt.strftime("%Y-%m-%d").tolist()


@pytest.fixture(scope="module")
def cache():
    return ModelCache()


def test_truncated_file_gives_identical_flags(bundle, hidden_mondays, cache, tmp_path, r5_data_dir):
    as_of = hidden_mondays[2]
    full = run_week(bundle, as_of, cache=cache).flags
    _, cutoff = as_of_window(as_of)
    folder = tmp_path / "cut"
    folder.mkdir()
    raw = pd.read_csv(r5_data_dir / "feedback.csv", dtype=str, keep_default_na=False)
    raw[pd.to_datetime(raw["created_at"]) < cutoff].to_csv(folder / "feedback.csv", index=False)
    for f in ("feedback_labels_train.csv", "store_master.csv", "issue_taxonomy.csv", "week_calendar.csv"):
        (folder / f).write_bytes((r5_data_dir / f).read_bytes())
    cut = run_week(load_bundle(folder / "feedback.csv"), as_of).flags
    pd.testing.assert_frame_equal(full, cut)


def test_future_rows_cannot_change_a_week(bundle, hidden_mondays, cache):
    """Adding garbage rows after the as-of Sunday changes nothing."""
    as_of = hidden_mondays[3]
    base = run_week(bundle, as_of, cache=cache).flags
    _, cutoff = as_of_window(as_of)
    fb = bundle.feedback
    store = bundle.stores["store_id"].iloc[0]
    extra = pd.DataFrame(
        {
            "feedback_id": [f"FB-FUTURE{i:03d}" for i in range(50)],
            "channel": "in_app",
            "created_at": cutoff + pd.Timedelta(hours=1),
            "store_id": store,
            "rating": pd.array([1] * 50, dtype="Int64"),
            "text": "freezer broken again, rotten smell, dairy spoiled",
        }
    )
    b2 = type(bundle)(**{**bundle.__dict__, "feedback": pd.concat([fb, extra], ignore_index=True)})
    pd.testing.assert_frame_equal(base, run_week(b2, as_of, cache=cache).flags)


def test_weekly_flags_respect_budget_and_evidence(bundle, hidden_mondays, cache):
    tax = Taxonomy.from_frame(bundle.taxonomy)
    for as_of in hidden_mondays[:4]:
        res = run_week(bundle, as_of, cache=cache)
        f = res.flags
        assert len(f) <= DetectorConfig().max_flags_per_week
        validate_flags(f, bundle.calendar, bundle.stores, tax.ids)
        assert (f["as_of_week_start"] == as_of).all()
        assert (f["evidence_feedback_ids"].str.split(";").map(len) >= 2).all()
        assert res.n_training_labels == len(bundle.labels)  # hidden weeks train on every public label


def test_budget_is_configurable(bundle, hidden_mondays, cache):
    f = run_week(bundle, hidden_mondays[0], DetectorConfig(max_flags_per_week=1), cache=cache).flags
    assert len(f) <= 1


def test_repeat_suppression_rule():
    cfg = DetectorConfig()
    scored = pd.DataFrame(
        {"store": ["S1", "S2"], "store_name": ["A", "B"], "type": ["T", "T"], "n_conf": [3, 3], "score": [9.0, 5.0]}
    )
    open_state = {("S1", "T"): (10, 3)}
    # S1/T flagged last week with 3 records: an unchanged repeat is suppressed.
    assert _select(scored, open_state, 11, cfg)["store"].tolist() == ["S2"]
    # Materially stronger evidence (>= 1.5x and +2) is allowed to flag again.
    stronger = scored.assign(n_conf=[5, 3])
    assert _select(stronger, open_state, 11, cfg)["store"].tolist() == ["S1", "S2"]
    # Outside the open window the pair is free again.
    assert _select(scored, open_state, 10 + cfg.open_weeks + 1, cfg)["store"].tolist() == ["S1", "S2"]
    # A candidate below the minimum score is never flagged, however few other flags there are.
    weak = scored.assign(score=[9.0, cfg.min_score - 0.5])
    assert _select(weak, {}, 11, cfg)["store"].tolist() == ["S1"]


def test_walk_forward_training_in_public_replay(bundle):
    cal = bundle.calendar
    first_monday = cal["week_start"].min().strftime("%Y-%m-%d")
    res = run_week(bundle, first_monday)
    assert 0 < res.n_training_labels < len(bundle.labels)
    assert res.flags.empty  # no prior weeks -> no baseline -> no flags


def test_default_config_is_the_bench_selected_and_held_out_confirmed_one():
    import json

    from .conftest import FULL_CODE_ROOT

    phase3 = FULL_CODE_ROOT / "experiments" / "r5" / "phase3"
    tuned = json.loads((phase3 / "tuning_v2.json").read_text())
    heldout = json.loads((phase3 / "heldout_v2.json").read_text())
    assert heldout["adopt"] and heldout["selected_on_tuning"] == tuned["selected"]
    audit = FULL_CODE_ROOT / "experiments" / "r5" / "audit"
    confirm = json.loads((audit / "min_score_confirm.json").read_text())
    assert confirm["adopt"] and confirm["candidate"] == "min_score_4"
    assert DetectorConfig().to_dict() == {**tuned["selected_config"], "min_score": 4.0}
