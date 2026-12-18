"""Load the organiser data bundle from the folder that contains ``--feedback``.

Contract (organiser README, detector checklist item 7): every data file is read from the folder that
contains the feedback file, and from nowhere else. The feedback file itself is read from the exact
path given, so a truncated copy (rows up to an as-of Sunday) is accepted.

Timestamps are naive IST wall-clock values and are never time-zone converted.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

CREATED_AT_FORMAT = "%Y-%m-%dT%H:%M:%S"
CALENDAR_DATE_FORMAT = "%Y-%m-%d"

LABELS_FILE = "feedback_labels_train.csv"
STORES_FILE = "store_master.csv"
TAXONOMY_FILE = "issue_taxonomy.csv"
CALENDAR_FILE = "week_calendar.csv"

FEEDBACK_COLUMNS = ("feedback_id", "channel", "created_at", "store_id", "rating", "text")
LABEL_COLUMNS = ("feedback_id", "issue_type_id", "severity", "actionable")
STORE_COLUMNS = (
    "store_id",
    "store_name",
    "city",
    "state",
    "region",
    "format",
    "size_sqft",
    "avg_weekly_footfall",
    "opened_date",
)
TAXONOMY_COLUMNS = (
    "issue_type_id",
    "issue_type",
    "description",
    "owner_function",
    "policy_severity_floor",
    "policy_reason",
    "is_actionable_category",
    "examples",
)
CALENDAR_COLUMNS = ("week_index", "week_start", "week_end", "labelled_period")


class BundleError(ValueError):
    """Raised when the organiser bundle is missing a file or does not match the expected schema."""


@dataclass(frozen=True)
class R5Bundle:
    """The five organiser files, read from the folder that holds feedback.csv, with parsed timestamps."""

    feedback: pd.DataFrame
    labels: pd.DataFrame | None
    stores: pd.DataFrame
    taxonomy: pd.DataFrame
    calendar: pd.DataFrame
    data_dir: Path


def _read(path: Path, required: tuple[str, ...]) -> pd.DataFrame:
    if not path.is_file():
        raise BundleError(f"Required data file not found: {path}. All files must sit beside the --feedback file.")
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise BundleError(f"{path.name}: missing required column(s) {missing}; found {list(df.columns)}")
    return df


def _parse_timestamps(values: pd.Series, fmt: str, what: str) -> pd.Series:
    parsed = pd.to_datetime(values, format=fmt, errors="coerce")
    bad = parsed.isna()
    if bad.any():
        examples = values[bad].head(3).tolist()
        raise BundleError(f"{what}: {int(bad.sum())} value(s) do not match {fmt!r}, e.g. {examples}")
    return parsed


def _load_feedback(path: Path) -> pd.DataFrame:
    fb = _read(path, FEEDBACK_COLUMNS)
    dup = fb["feedback_id"].duplicated()
    if dup.any():
        raise BundleError(
            f"{path.name}: {int(dup.sum())} duplicate feedback_id "
            f"value(s), e.g. {fb.loc[dup, 'feedback_id'].head(3).tolist()}"
        )
    fb["created_at"] = _parse_timestamps(fb["created_at"], CREATED_AT_FORMAT, f"{path.name} created_at")
    rating = fb["rating"].str.strip()
    numeric = pd.to_numeric(rating.where(rating != ""), errors="coerce")
    if (numeric.isna() & (rating != "")).any():
        raise BundleError(f"{path.name}: non-numeric rating value(s)")
    fb["rating"] = numeric.astype("Int64")
    # Upper-cased only, never stripped: this mirrors evaluate.py exactly (a whitespace-only id is non-empty there).
    fb["store_id"] = fb["store_id"].str.upper()
    return fb


def _load_calendar(path: Path) -> pd.DataFrame:
    cal = _read(path, CALENDAR_COLUMNS)
    cal["week_index"] = pd.to_numeric(cal["week_index"], errors="raise").astype(int)
    cal["week_start"] = _parse_timestamps(cal["week_start"], CALENDAR_DATE_FORMAT, f"{path.name} week_start")
    cal["week_end"] = _parse_timestamps(cal["week_end"], CALENDAR_DATE_FORMAT, f"{path.name} week_end")
    if (cal["week_start"].dt.day_of_week != 0).any():
        raise BundleError(f"{path.name}: every week_start must be a Monday")
    return cal.sort_values("week_index").reset_index(drop=True)


def load_bundle(feedback_path: str | Path, *, require_labels: bool = True) -> R5Bundle:
    """Read feedback from ``feedback_path`` and the other four files only from its parent folder."""
    feedback_path = Path(feedback_path)
    data_dir = feedback_path.parent

    feedback = _load_feedback(feedback_path)

    labels_path = data_dir / LABELS_FILE
    labels: pd.DataFrame | None
    if labels_path.is_file() or require_labels:
        labels = _read(labels_path, LABEL_COLUMNS)
        if labels["feedback_id"].duplicated().any():
            raise BundleError(f"{LABELS_FILE}: duplicate feedback_id values")
    else:
        labels = None

    stores = _read(data_dir / STORES_FILE, STORE_COLUMNS)
    stores["store_id"] = stores["store_id"].str.upper()  # as evaluate.py: upper-cased, not stripped
    if stores["store_id"].duplicated().any():
        raise BundleError(f"{STORES_FILE}: duplicate store_id values")
    for col in ("size_sqft", "avg_weekly_footfall"):
        stores[col] = pd.to_numeric(stores[col], errors="raise")

    taxonomy = _read(data_dir / TAXONOMY_FILE, TAXONOMY_COLUMNS)
    calendar = _load_calendar(data_dir / CALENDAR_FILE)

    return R5Bundle(
        feedback=feedback,
        labels=labels,
        stores=stores,
        taxonomy=taxonomy,
        calendar=calendar,
        data_dir=data_dir,
    )
