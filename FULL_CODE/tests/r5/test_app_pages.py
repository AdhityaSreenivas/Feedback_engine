"""Dashboard: every page renders without an exception; overview numbers agree with the weekly brief."""

from __future__ import annotations

import pytest

from feedback_engine.r5.product.app import page_defs

from .conftest import FULL_CODE_ROOT

FAST_PAGES = [d.key for d in page_defs() if d.key != "emerging"]


def _script():
    import os

    import streamlit as st

    from feedback_engine.r5.product.app import render_page

    st.session_state.setdefault("week", os.environ["R5_TEST_WEEK"])
    render_page(os.environ["R5_TEST_PAGE"])


@pytest.fixture()
def app_env(tmp_path, monkeypatch, r5_data_dir):
    monkeypatch.setenv("R5_WORKSPACE_DIR", str(tmp_path / "ws"))
    monkeypatch.setenv("R5_DATA_DIR", str(r5_data_dir))
    import pandas as pd

    from feedback_engine.r5.io import load_bundle

    cal = load_bundle(r5_data_dir / "feedback.csv").calendar
    monkeypatch.setenv("R5_TEST_WEEK", pd.Timestamp(cal["week_start"].iloc[len(cal) // 2]).strftime("%Y-%m-%d"))


@pytest.mark.parametrize("page", FAST_PAGES)
def test_page_renders_without_exception(app_env, monkeypatch, page):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("R5_TEST_PAGE", page)
    at = AppTest.from_function(_script, default_timeout=300)
    at.run()
    assert not at.exception, [e.value for e in at.exception]


def test_emerging_page_renders_with_detector_explanations(app_env, monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("R5_TEST_PAGE", "emerging")
    at = AppTest.from_function(_script, default_timeout=300)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("candidate" in m.value for m in at.markdown)


def test_overview_frame_reconciles_with_the_weekly_brief(r5_data_dir):
    import pandas as pd

    from feedback_engine.r5.io import load_bundle
    from feedback_engine.r5.product.overview import Filters, apply_filters, kpis, period_records
    from feedback_engine.r5.product.view_model import build_week_view

    root = FULL_CODE_ROOT.parent
    b = load_bundle(r5_data_dir / "feedback.csv")
    pred = pd.read_csv(root / "submission" / "R5_predictions.csv", dtype=str)
    flags = pd.read_csv(root / "submission" / "R5_emerging_flags.csv", dtype=str, keep_default_na=False)
    week = pd.Timestamp(b.calendar["week_start"].iloc[-2])
    view = build_week_view(b, pred, flags, week)
    recs = period_records(b, pred)
    for region, rv in view.regions.items():
        f = Filters(week, week + pd.Timedelta(days=6), regions=[region])
        k = kpis(apply_filters(recs, f), 0)
        assert (k["records"], k["actionable"], k["p1"]) == (rv.n_records, rv.n_actionable, len(rv.p1)), region
