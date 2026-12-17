from __future__ import annotations

import shutil
from pathlib import Path

import pandas as pd
import pytest

from feedback_engine.r5 import io as r5io
from feedback_engine.r5.io import BundleError, load_bundle
from feedback_engine.r5.weeks import (
    as_of_window,
    filter_as_of,
    week_index_from_calendar,
    week_monday,
)

from .conftest import R5_FILES


def _write_bundle(folder: Path, n_weeks: int = 3, first_monday: str = "2031-01-06") -> Path:
    """A tiny synthetic bundle (test-only literals are fine)."""
    folder.mkdir(parents=True, exist_ok=True)
    start = pd.Timestamp(first_monday)
    pd.DataFrame(
        {
            "feedback_id": ["FB-A", "FB-B", "FB-C"],
            "channel": ["in_app", "online_review", "staff_shift_note"],
            "created_at": [
                (start + pd.Timedelta(hours=9)).strftime("%Y-%m-%dT%H:%M:%S"),
                (start + pd.Timedelta(days=6, hours=23, minutes=59, seconds=59)).strftime("%Y-%m-%dT%H:%M:%S"),
                (start + pd.Timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%S"),
            ],
            "store_id": ["st-x1", "", "ST-X2"],
            "rating": ["5", "", ""],
            "text": ["ok", "Bad at Kothrud", "note"],
        }
    ).to_csv(folder / "feedback.csv", index=False)
    pd.DataFrame({"feedback_id": ["FB-A"], "issue_type_id": ["IT01"], "severity": ["low"], "actionable": ["1"]}).to_csv(
        folder / "feedback_labels_train.csv", index=False
    )
    pd.DataFrame(
        {
            "store_id": ["ST-X1", "ST-X2"],
            "store_name": ["Saffron Market Kothrud", "Saffron Express KK Nagar"],
            "city": ["a", "b"],
            "state": ["a", "b"],
            "region": ["West", "South"],
            "format": ["Saffron Market", "Saffron Express"],
            "size_sqft": ["1000", "2000"],
            "avg_weekly_footfall": ["100", "200"],
            "opened_date": ["2010-01-01", "2011-01-01"],
        }
    ).to_csv(folder / "store_master.csv", index=False)
    pd.DataFrame(
        {
            "issue_type_id": ["IT01", "NI01"],
            "issue_type": ["Queue", "Praise"],
            "description": ["d", "d"],
            "owner_function": ["Store Ops", "None (not actionable)"],
            "policy_severity_floor": ["low", "low"],
            "policy_reason": ["", ""],
            "is_actionable_category": ["1", "0"],
            "examples": ["", ""],
        }
    ).to_csv(folder / "issue_taxonomy.csv", index=False)
    weeks = [start + pd.Timedelta(weeks=i) for i in range(n_weeks)]
    pd.DataFrame(
        {
            "week_index": range(1, n_weeks + 1),
            "week_start": [w.strftime("%Y-%m-%d") for w in weeks],
            "week_end": [(w + pd.Timedelta(days=6)).strftime("%Y-%m-%d") for w in weeks],
            "labelled_period": ["train"] * n_weeks,
        }
    ).to_csv(folder / "week_calendar.csv", index=False)
    return folder / "feedback.csv"


def test_loads_synthetic_bundle_without_tz_or_na_coercion(tmp_path):
    b = load_bundle(_write_bundle(tmp_path / "pack"))
    assert b.data_dir == tmp_path / "pack"
    assert b.feedback["created_at"].dt.tz is None
    assert str(b.feedback["rating"].dtype) == "Int64"
    assert b.feedback["rating"].isna().sum() == 2
    assert b.feedback["store_id"].tolist() == ["ST-X1", "", "ST-X2"]  # blank kept, never NaN
    assert b.feedback.loc[0, "created_at"] == pd.Timestamp("2031-01-06 09:00:00")


@pytest.mark.parametrize("missing", R5_FILES[1:])
def test_missing_file_fails_closed(tmp_path, missing):
    fb = _write_bundle(tmp_path / "pack")
    (fb.parent / missing).unlink()
    with pytest.raises(BundleError, match=missing):
        load_bundle(fb)


def test_labels_optional_only_when_asked(tmp_path):
    fb = _write_bundle(tmp_path / "pack")
    (fb.parent / "feedback_labels_train.csv").unlink()
    assert load_bundle(fb, require_labels=False).labels is None


def test_duplicate_feedback_id_and_bad_timestamp_rejected(tmp_path):
    fb = _write_bundle(tmp_path / "pack")
    df = pd.read_csv(fb, dtype=str, keep_default_na=False)
    pd.concat([df, df.head(1)]).to_csv(fb, index=False)
    with pytest.raises(BundleError, match="duplicate"):
        load_bundle(fb)
    df.loc[0, "created_at"] = "2031-01-06 09:00:00+05:30"
    df.to_csv(fb, index=False)
    with pytest.raises(BundleError, match="created_at"):
        load_bundle(fb)


def test_missing_column_rejected(tmp_path):
    fb = _write_bundle(tmp_path / "pack")
    pd.read_csv(fb, dtype=str).drop(columns=["text"]).to_csv(fb, index=False)
    with pytest.raises(BundleError, match="text"):
        load_bundle(fb)


def test_reads_only_from_the_feedback_folder(tmp_path, monkeypatch):
    real = _write_bundle(tmp_path / "renamed_parent_xyz")
    decoy = _write_bundle(tmp_path / "decoy", first_monday="2040-01-02")
    # A different feedback.csv next to the decoy bundle must never be read.
    pd.read_csv(decoy, dtype=str).head(1).to_csv(decoy, index=False)

    seen: list[Path] = []
    original = pd.read_csv

    def recording_read_csv(path, *args, **kwargs):
        seen.append(Path(path).resolve())
        return original(path, *args, **kwargs)

    monkeypatch.setattr(pd, "read_csv", recording_read_csv)
    b = load_bundle(real)
    assert len(seen) == 5
    assert all(p.parent == real.parent.resolve() for p in seen), seen
    assert len(b.feedback) == 3


def test_accepts_truncated_feedback_file(tmp_path):
    fb = _write_bundle(tmp_path / "pack")
    pd.read_csv(fb, dtype=str, keep_default_na=False).head(1).to_csv(fb, index=False)
    assert len(load_bundle(fb).feedback) == 1


def test_as_of_cutoff_edges():
    df = pd.DataFrame(
        {
            "created_at": pd.to_datetime(
                ["2031-01-05 23:59:59", "2031-01-06 00:00:00", "2031-01-12 23:59:59", "2031-01-13 00:00:00"]
            )
        }
    )
    # A mid-week as-of (Thursday) normalises to its Monday.
    assert as_of_window("2031-01-09") == (pd.Timestamp("2031-01-06"), pd.Timestamp("2031-01-13"))
    kept = filter_as_of(df, "2031-01-09")
    assert kept["created_at"].tolist() == list(df["created_at"].iloc[:3])  # Sunday 23:59:59 in, Monday 00:00 out
    assert week_monday("2031-01-12T23:59:59") == pd.Timestamp("2031-01-06")
    assert week_monday(pd.Timestamp("2031-01-06")) == pd.Timestamp("2031-01-06")


@pytest.mark.parametrize("shift_weeks", [0, 5, 52, -3])
def test_week_index_derived_from_shifted_calendar(tmp_path, shift_weeks):
    first = pd.Timestamp("2031-01-06") + pd.Timedelta(weeks=shift_weeks)
    b = load_bundle(_write_bundle(tmp_path / "pack", first_monday=first.strftime("%Y-%m-%d")))
    idx = week_index_from_calendar(b.feedback["created_at"], b.calendar)
    assert idx.tolist() == [1, 1, 2]
    outside = week_index_from_calendar(pd.Series([first - pd.Timedelta(days=1)]), b.calendar)
    assert outside.isna().all()


def test_real_bundle_loads(r5_data_dir):
    b = load_bundle(r5_data_dir / "feedback.csv")
    assert b.feedback["feedback_id"].is_unique
    assert b.feedback["created_at"].dt.tz is None
    idx = week_index_from_calendar(b.feedback["created_at"], b.calendar)
    assert idx.notna().all()
    assert set(idx.unique()) == set(b.calendar["week_index"])
    assert b.labels is not None and b.labels["feedback_id"].isin(b.feedback["feedback_id"]).all()


def test_runtime_module_never_reads_emerging_incidents():
    src = Path(r5io.__file__).read_text(encoding="utf-8")
    assert "emerging_incidents" not in src
