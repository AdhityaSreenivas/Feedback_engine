"""Shared, cached data for every dashboard page: bundle, submission files, view-models, period records."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, replace
from pathlib import Path

import pandas as pd

from ...io import R5Bundle, load_bundle
from ...settings import product_settings
from ..overview import period_records
from ..view_model import WeekView, build_week_view, precision_statement_from

REPO = Path(__file__).resolve().parents[6]
FULL_CODE = REPO / "FULL_CODE"
EXP = FULL_CODE / "experiments" / "r5"


def read_json(rel: str) -> dict:
    """A committed experiment JSON (relative to ``experiments/r5``); empty dict if missing."""
    p = EXP / rel
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def data_dir() -> Path:
    """Folder of the official organiser CSVs (``R5_DATA_DIR`` or ``<repo>/data``)."""
    return Path(os.environ.get("R5_DATA_DIR", REPO / "data"))


@dataclass
class AppContext:
    """Everything the pages read."""

    bundle: R5Bundle
    predictions: pd.DataFrame
    flags: pd.DataFrame
    weeks: list[str]
    precision: str

    def view(self, week: str) -> WeekView:
        return _view(week)

    def records(self) -> pd.DataFrame:
        return _records()

    @property
    def ex1_week(self) -> str | None:
        """The submitted flag week of the one public incident (from the scored public run), if any."""
        inc = read_json("phase3/score_public.json").get("incidents", [])
        return inc[0].get("your_first_matching_flag") if inc else None


def _st():
    import streamlit as st

    return st


def load_context() -> AppContext:
    """Load (once per process) the organiser data and the submission files."""
    st = _st()

    @st.cache_resource(show_spinner="Loading the organiser data")
    def _bundle(path: str) -> R5Bundle:
        return load_bundle(Path(path) / "feedback.csv")

    @st.cache_resource(show_spinner=False)
    def _submission() -> tuple[pd.DataFrame, pd.DataFrame]:
        pred = pd.read_csv(REPO / "submission" / "R5_predictions.csv", dtype=str)
        flags = pd.read_csv(REPO / "submission" / "R5_emerging_flags.csv", dtype=str, keep_default_na=False)
        return pred, flags

    b = _bundle(str(data_dir()))
    pred, flags = _submission()
    weeks = b.calendar.sort_values("week_index")["week_start"].dt.strftime("%Y-%m-%d").tolist()
    ctx = AppContext(b, pred, flags, weeks, precision_statement_from(read_json("phase2/locked_fold.json")))
    st.session_state["_ctx"] = ctx
    return ctx


def _ctx() -> AppContext:
    return _st().session_state["_ctx"]


def wider_p1() -> bool:
    """Whether the optional wider P1 rule is on: the sidebar toggle, else ``product.json`` (off by default)."""
    st = _st()
    return bool(st.session_state.get("p1_wide", product_settings().p1_escalate_all_high))


def _view(week: str) -> WeekView:
    st = _st()

    @st.cache_resource(show_spinner="Building the weekly view", max_entries=8)
    def _build(w: str, wide: bool) -> WeekView:
        c = _ctx()
        cfg = replace(product_settings(), p1_escalate_all_high=wide)
        return build_week_view(c.bundle, c.predictions, c.flags, w, cfg=cfg, precision_statement=c.precision)

    return _build(week, wider_p1())


def _records() -> pd.DataFrame:
    st = _st()

    @st.cache_resource(show_spinner="Preparing all records")
    def _build(wide: bool) -> pd.DataFrame:
        c = _ctx()
        return period_records(c.bundle, c.predictions, wide)

    return _build(wider_p1())
