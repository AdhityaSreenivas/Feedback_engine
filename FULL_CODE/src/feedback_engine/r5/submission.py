"""Validators for the three RT-05 submission files, mirroring the organiser evaluator's loaders.

Every rule in ``evaluate.py``'s ``read_csv`` / ``load_predictions`` / ``load_flags`` / ``check_evidence``
is reproduced (column names stripped, values stripped, ids upper-cased, severities lower-cased, the same
allowed values and duplicate rules, header-only flag files accepted, confidence numeric in [0, 1]).
Allowed issue types and week Mondays come from the supplied ``issue_taxonomy.csv`` and
``week_calendar.csv`` rather than literals, so the same code works on a disguised copy.

Stricter than the evaluator (on purpose, because these are our own outputs):

* predictions must have exactly one row for every feedback_id in ``feedback.csv`` and no others;
* a flag's store_id must exist in ``store_master.csv``;
* the detector command must be ``python FULL_CODE/<path>.py --feedback {feedback} --as-of {asof} --out {out}``.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from .attribution import locality_by_store, normalise_evidence_ids, official_belongs
from .io import R5Bundle
from .weeks import week_index_from_calendar

PRED_COLS = ["feedback_id", "issue_type_id", "severity", "actionable"]
FLAG_COLS = ["as_of_week_start", "store_id", "issue_type_id", "confidence", "evidence_feedback_ids"]
SEVERITIES = ["low", "medium", "high", "critical"]
ACTIONABLE_MAP = {"0": 0, "1": 1, "0.0": 0, "1.0": 1, "true": 1, "false": 0}
EVIDENCE_MIN = 2
REASON_KEYS = ("too_few_ids", "unknown_id", "other_store", "other_week", "other_issue_type_in_your_predictions")


class SubmissionError(ValueError):
    """A submission file breaks the organiser contract (the evaluator would refuse it) or our stricter rules."""


def _read(df_or_path, what: str) -> pd.DataFrame:
    if isinstance(df_or_path, pd.DataFrame):
        return df_or_path.copy().astype(str)
    path = Path(df_or_path)
    if not path.exists():
        raise SubmissionError(f"{what} file not found: {path}")
    if path.stat().st_size == 0:
        raise SubmissionError(f"{what} file {path} is completely empty; write at least the header row.")
    try:
        return pd.read_csv(path, dtype=str, keep_default_na=False)
    except Exception as e:
        raise SubmissionError(f"Could not read {what} {path} as CSV: {e}") from e


def _need_cols(df: pd.DataFrame, cols: list[str], what: str) -> pd.DataFrame:
    df.columns = [str(c).strip() for c in df.columns]
    missing = [c for c in cols if c not in df.columns]
    if missing:
        raise SubmissionError(f"{what} is missing column(s) {missing}; found {list(df.columns)}")
    out = df[cols].copy()
    for c in cols:
        out[c] = out[c].astype(str).str.strip()
    return out


def validate_predictions(
    df_or_path: pd.DataFrame | str | Path, feedback_ids: Iterable[str], issue_type_ids: Iterable[str]
) -> pd.DataFrame:
    """Return the normalised predictions frame or raise :class:`SubmissionError`."""
    df = _need_cols(_read(df_or_path, "Predictions"), PRED_COLS, "Predictions")
    if (df["feedback_id"] == "").any():
        raise SubmissionError(f"{int((df['feedback_id'] == '').sum())} row(s) have an empty feedback_id.")
    dup = df["feedback_id"][df["feedback_id"].duplicated()]
    if len(dup):
        raise SubmissionError(
            f"{dup.nunique()} feedback_id(s) appear more than once, e.g. {dup.unique()[:5].tolist()}."
        )
    allowed_types = {str(i).strip().upper() for i in issue_type_ids}
    df["issue_type_id"] = df["issue_type_id"].str.upper()
    bad = df[~df["issue_type_id"].isin(allowed_types)]
    if len(bad):
        raise SubmissionError(
            f"{len(bad)} row(s) have an invalid issue_type_id, e.g. {bad['issue_type_id'].unique()[:5].tolist()}."
        )
    df["severity"] = df["severity"].str.lower()
    bad = df[~df["severity"].isin(SEVERITIES)]
    if len(bad):
        raise SubmissionError(
            f"{len(bad)} row(s) have an invalid severity, e.g. {bad['severity'].unique()[:5].tolist()}."
        )
    a = df["actionable"].str.lower().map(ACTIONABLE_MAP)
    if a.isna().any():
        raise SubmissionError(f"{int(a.isna().sum())} row(s) have an invalid actionable value; use 0 or 1.")
    df["actionable"] = a.astype(int)

    # Stricter: exactly the feedback ids of feedback.csv.
    expected = set(feedback_ids)
    got = set(df["feedback_id"])
    missing, extra = expected - got, got - expected
    if missing or extra:
        raise SubmissionError(
            f"Predictions must have exactly one row per feedback_id in feedback.csv: "
            f"{len(missing)} missing (e.g. {sorted(missing)[:3]}), {len(extra)} unknown (e.g. {sorted(extra)[:3]})."
        )
    return df


def _calendar_mondays(calendar: pd.DataFrame) -> list[str]:
    return [pd.Timestamp(w).strftime("%Y-%m-%d") for w in calendar.sort_values("week_index")["week_start"]]


def validate_flags(
    df_or_path: pd.DataFrame | str | Path, calendar: pd.DataFrame, stores: pd.DataFrame, issue_type_ids: Iterable[str]
) -> pd.DataFrame:
    """Return the normalised flags frame (confidence as float) or raise :class:`SubmissionError`."""
    df = _read(df_or_path, "Emerging-flags")
    df.columns = [str(c).strip() for c in df.columns]
    if "evidence_feedback_ids" not in df.columns and all(c in df.columns for c in FLAG_COLS[:4]):
        raise SubmissionError(
            "Emerging-flags has no 'evidence_feedback_ids' column; every flag must cite its evidence."
        )
    df = _need_cols(df, FLAG_COLS, "Emerging-flags")
    if len(df) == 0:
        return df.assign(confidence=pd.Series(dtype=float))
    df["store_id"] = df["store_id"].str.upper()
    mondays = _calendar_mondays(calendar)
    bad = df[~df["as_of_week_start"].isin(mondays)]
    if len(bad):
        raise SubmissionError(
            f"{len(bad)} flag(s) have an invalid as_of_week_start, "
            f"e.g. {bad['as_of_week_start'].unique()[:3].tolist()}; "
            f"it must be a calendar Monday ({mondays[0]} ... {mondays[-1]})."
        )
    if (df["store_id"] == "").any():
        raise SubmissionError("Some flags have an empty store_id.")
    allowed_types = {str(i).strip().upper() for i in issue_type_ids}
    df["issue_type_id"] = df["issue_type_id"].str.upper()
    bad = df[~df["issue_type_id"].isin(allowed_types)]
    if len(bad):
        raise SubmissionError(
            f"{len(bad)} flag(s) have an invalid issue_type_id, e.g. {bad['issue_type_id'].unique()[:5].tolist()}."
        )
    conf = pd.to_numeric(df["confidence"], errors="coerce")
    if conf.isna().any() or (conf < 0).any() or (conf > 1).any():
        raise SubmissionError("confidence must be a number between 0 and 1 for every flag.")
    df["confidence"] = conf
    key = df[["as_of_week_start", "store_id", "issue_type_id"]].astype(str).agg("|".join, axis=1)
    if key.duplicated().any():
        raise SubmissionError(
            f"{int(key.duplicated().sum())} duplicate flag(s) (same week "
            f"+ store + issue type), e.g. {key[key.duplicated()].iloc[0]}."
        )

    # Stricter: the store must exist.
    known = set(stores["store_id"].astype(str).str.upper())
    unknown = sorted(set(df["store_id"]) - known)
    if unknown:
        raise SubmissionError(f"{len(unknown)} flagged store_id(s) not in store_master.csv, e.g. {unknown[:3]}.")
    return df


_CMD_RE = re.compile(
    r"python (?P<script>FULL_CODE/(?:[A-Za-z0-9_.\-]+/)*[A-Za-z0-9_\-]+\.py) "
    r"--feedback \{feedback\} --as-of \{asof\} --out \{out\}"
)
_SAMPLE_CMD_RE = re.compile(r"python (?P<script>\S+\.py) --feedback \{feedback\} --as-of \{asof\} --out \{out\}")


def validate_detector_cmd(text: str, *, require_full_code: bool = True) -> str:
    """Validate ``detector_cmd.txt`` content and return the script path.

    One non-empty line (a trailing newline is fine), placeholders written verbatim. With
    ``require_full_code`` (our submission) the script must live under ``FULL_CODE/``.
    """
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) != 1:
        raise SubmissionError(f"detector_cmd.txt must contain exactly one command line; found {len(lines)}.")
    line = lines[0].strip()
    rx = _CMD_RE if require_full_code else _SAMPLE_CMD_RE
    m = rx.fullmatch(line)
    if not m:
        shape = "python FULL_CODE/<script>.py" if require_full_code else "python <script>.py"
        raise SubmissionError(
            f"detector command must be exactly: {shape} --feedback "
            f"{{feedback}} --as-of {{asof}} --out {{out}}; got {line!r}"
        )
    if ".." in m.group("script").split("/"):
        raise SubmissionError("detector script path must not contain '..'")
    return m.group("script")


@dataclass(frozen=True)
class EvidenceReport:
    """Per-flag evidence check results, using the evaluator's exact rules."""

    valid: np.ndarray  # one bool per flag, in input order
    reasons: dict[str, int]  # same keys and counting as evaluate.check_evidence
    good_counts: np.ndarray  # number of cited ids passing all four checks, per flag


def check_flag_evidence(flags: pd.DataFrame, predictions: pd.DataFrame, bundle: R5Bundle) -> EvidenceReport:
    """Apply the evaluator's evidence rule (checks a-d) to validated flags.

    ``predictions`` supplies the issue type per feedback_id (check d), as in a local evaluator run.
    Record weeks come from the supplied calendar; flag weeks from the calendar index of their Monday.
    """
    fb = bundle.feedback
    record_week = dict(
        zip(fb["feedback_id"], week_index_from_calendar(fb["created_at"], bundle.calendar), strict=False)
    )
    record_store = dict(zip(fb["feedback_id"], fb["store_id"], strict=False))
    record_text = dict(zip(fb["feedback_id"], fb["text"], strict=False))
    localities = locality_by_store(bundle.stores)
    week_of_monday = dict(
        zip(_calendar_mondays(bundle.calendar), bundle.calendar.sort_values("week_index")["week_index"], strict=False)
    )
    pred_type = dict(zip(predictions["feedback_id"], predictions["issue_type_id"], strict=False))

    reasons = {k: 0 for k in REASON_KEYS}
    valid = np.zeros(len(flags), dtype=bool)
    good_counts = np.zeros(len(flags), dtype=int)
    for i, r in enumerate(flags.itertuples(index=False)):
        ids = normalise_evidence_ids(r.evidence_feedback_ids)
        w = week_of_monday[r.as_of_week_start]
        good = 0
        for fid in ids:
            if fid not in record_store:
                reasons["unknown_id"] += 1
            elif not official_belongs(record_store[fid], record_text[fid], r.store_id, localities):
                reasons["other_store"] += 1
            elif record_week[fid] is pd.NA or record_week[fid] != w:
                reasons["other_week"] += 1
            elif pred_type.get(fid) != r.issue_type_id:
                reasons["other_issue_type_in_your_predictions"] += 1
            else:
                good += 1
        good_counts[i] = good
        if good >= EVIDENCE_MIN:
            valid[i] = True
        elif len(ids) < EVIDENCE_MIN:
            reasons["too_few_ids"] += 1
    return EvidenceReport(valid=valid, reasons=reasons, good_counts=good_counts)
