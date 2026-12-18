"""Persistent human review (SQLite locally; the shared PostgreSQL database when ``DATABASE_URL`` is set).

Two append-only tables:

* ``record_reviews``: one row per human decision on a record (confirm, reject, correct, resolve, note). The
  model's prediction is copied into every row next to the human values, so it is never overwritten; the latest
  row per record is its current state and every earlier row stays as history.
* ``link_reviews``: human verdicts on incident-association links (same incident, different, unclear). They give
  a human-measured link precision next to the AI-judged sample, and list disagreements with the model's label.

Locally the database lives in the git-ignored workspace (``<workspace>/review.sqlite``), never in an official
file; hosted, it is the PostgreSQL database named by ``DATABASE_URL`` (see :mod:`feedback_engine.r5.db`).
"""

from __future__ import annotations

import time
from contextlib import closing
from pathlib import Path

import pandas as pd

from ..db import Database, read_df
from ..lab.workspace import workspace_root

DECISIONS = ("confirmed", "rejected", "corrected", "resolved", "in_progress", "note")
LINK_VERDICTS = ("same incident", "different incidents", "unclear")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS record_reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dataset TEXT NOT NULL,
    feedback_id TEXT NOT NULL,
    queue TEXT NOT NULL,
    decision TEXT NOT NULL,
    model_issue_type_id TEXT, model_severity TEXT, model_actionable INTEGER,
    human_issue_type_id TEXT, human_severity TEXT, human_actionable INTEGER,
    note TEXT, reviewer TEXT, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_rr_fid ON record_reviews(dataset, feedback_id);
CREATE TABLE IF NOT EXISTS link_reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dataset TEXT NOT NULL,
    feedback_id_a TEXT NOT NULL, feedback_id_b TEXT NOT NULL,
    model_label TEXT NOT NULL,
    verdict TEXT NOT NULL,
    note TEXT, reviewer TEXT, created_at TEXT NOT NULL
);
"""


def default_db_path() -> Path:
    """``<workspace root>/review.sqlite``."""
    return workspace_root() / "review.sqlite"


class ReviewStore:
    """Append-only store of human decisions; model predictions are kept alongside, never replaced."""

    def __init__(self, path: Path | None = None) -> None:
        # An explicit path is a SQLite file; otherwise DATABASE_URL (shared PostgreSQL) or the workspace file.
        self.db = Database.resolve(path, default_db_path)
        self.path = self.db.sqlite_path
        with closing(self._conn()) as c, c:
            self.db.migration_lock(c, 5_100_002)
            c.executescript(_SCHEMA)

    def _conn(self):
        return self.db.connect()

    # ---------------------------------------------------------------- records
    def record_decision(
        self,
        feedback_id: str,
        decision: str,
        model: dict,
        *,
        queue: str,
        human: dict | None = None,
        note: str = "",
        reviewer: str = "",
        dataset: str = "official",
    ) -> int:
        """Append one decision. ``model`` holds the prediction (issue_type_id, severity, actionable)."""
        if decision not in DECISIONS:
            raise ValueError(f"decision must be one of {DECISIONS}")
        human = human or {}
        with closing(self._conn()) as c, c:
            cur = c.execute(
                "INSERT INTO record_reviews (dataset, feedback_id, queue, decision, model_issue_type_id,"
                " model_severity, model_actionable, human_issue_type_id, human_severity, human_actionable, note,"
                " reviewer, created_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    dataset,
                    feedback_id,
                    queue,
                    decision,
                    model.get("issue_type_id"),
                    model.get("severity"),
                    None if model.get("actionable") is None else int(model["actionable"]),
                    human.get("issue_type_id"),
                    human.get("severity"),
                    None if human.get("actionable") is None else int(human["actionable"]),
                    note,
                    reviewer,
                    time.strftime("%Y-%m-%d %H:%M:%S"),
                ),
            )
            return int(cur.lastrowid)

    def record_history(self, dataset: str = "official", feedback_id: str | None = None) -> pd.DataFrame:
        """All decisions (optionally for one record), oldest first."""
        q = "SELECT * FROM record_reviews WHERE dataset = ?"
        args: list = [dataset]
        if feedback_id:
            q += " AND feedback_id = ?"
            args.append(feedback_id)
        with closing(self._conn()) as c:
            return read_df(c, q + " ORDER BY id", tuple(args))

    def latest(self, dataset: str = "official") -> pd.DataFrame:
        """The current (latest) decision per record."""
        h = self.record_history(dataset)
        if h.empty:
            return h
        return h.sort_values("id").groupby("feedback_id", as_index=False).tail(1).reset_index(drop=True)

    def record_summary(self, dataset: str = "official") -> dict:
        """Counts of current decisions and how often humans agreed with the model's prediction."""
        cur = self.latest(dataset)
        if cur.empty:
            return {"reviewed": 0}
        corrected = cur[cur["decision"] == "corrected"]
        return {
            "reviewed": len(cur),
            "by_decision": cur["decision"].value_counts().to_dict(),
            "confirmed_share": round(float((cur["decision"] == "confirmed").mean()), 4),
            "issue_changed": int(
                (
                    corrected["human_issue_type_id"].fillna(corrected["model_issue_type_id"])
                    != corrected["model_issue_type_id"]
                ).sum()
            ),
            "severity_changed": int(
                (corrected["human_severity"].fillna(corrected["model_severity"]) != corrected["model_severity"]).sum()
            ),
        }

    # ---------------------------------------------------------------- links
    def link_decision(
        self,
        a: str,
        b: str,
        model_label: str,
        verdict: str,
        *,
        note: str = "",
        reviewer: str = "",
        dataset: str = "official",
    ) -> int:
        """Append a human verdict on the link between records ``a`` and ``b`` (order-independent)."""
        if verdict not in LINK_VERDICTS:
            raise ValueError(f"verdict must be one of {LINK_VERDICTS}")
        a, b = sorted((a, b))
        with closing(self._conn()) as c, c:
            cur = c.execute(
                "INSERT INTO link_reviews (dataset, feedback_id_a, feedback_id_b, model_label, verdict, note, reviewer,"
                " created_at) VALUES (?,?,?,?,?,?,?,?)",
                (dataset, a, b, model_label, verdict, note, reviewer, time.strftime("%Y-%m-%d %H:%M:%S")),
            )
            return int(cur.lastrowid)

    def link_reviews(self, dataset: str = "official") -> pd.DataFrame:
        """Latest verdict per link."""
        with closing(self._conn()) as c:
            h = read_df(c, "SELECT * FROM link_reviews WHERE dataset = ? ORDER BY id", (dataset,))
        if h.empty:
            return h
        return h.groupby(["feedback_id_a", "feedback_id_b"], as_index=False).tail(1).reset_index(drop=True)

    def link_summary(self, dataset: str = "official") -> pd.DataFrame:
        """Per model label: links reviewed, judged same / different / unclear, and human-measured precision."""
        cur = self.link_reviews(dataset)
        if cur.empty:
            return pd.DataFrame(columns=["model_label", "reviewed", "same", "different", "unclear", "precision"])
        rows = []
        for label, g in cur.groupby("model_label"):
            same = int((g["verdict"] == "same incident").sum())
            diff = int((g["verdict"] == "different incidents").sum())
            rows.append(
                {
                    "model_label": label,
                    "reviewed": len(g),
                    "same": same,
                    "different": diff,
                    "unclear": len(g) - same - diff,
                    "precision": round(same / (same + diff), 4) if same + diff else None,
                }
            )
        return pd.DataFrame(rows)

    def link_disagreements(self, dataset: str = "official") -> pd.DataFrame:
        """Links the model called probable that a person judged different incidents (and the reverse for unlinked)."""
        cur = self.link_reviews(dataset)
        if cur.empty:
            return cur
        return cur[
            ((cur["model_label"] == "probable") & (cur["verdict"] == "different incidents"))
            | ((cur["model_label"] == "unlinked") & (cur["verdict"] == "same incident"))
        ].reset_index(drop=True)
