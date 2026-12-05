"""RT-05 multi-annotator validation, adjudication, and weak-supervision hooks."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Optional
from sklearn.metrics import cohen_kappa_score

SENTIMENT_ONLY_TERMS = {"positive", "negative", "neutral", "pos", "neg", "neu", "mixed"}


@dataclass
class AnnotationRecord:
    record_id: str
    source_channel: str
    store_id: str
    raw_text: str
    resolved_issue: Optional[str]
    resolved_severity: Optional[str]
    resolved_actionable: Optional[int]
    needs_adjudication: bool
    provenance_tag: str


def validate_not_sentiment_label(label: str, field_name: str) -> None:
    """Reject sentiment polarity labels masquerading as RT-05 operational labels."""
    if label.strip().lower() in SENTIMENT_ONLY_TERMS:
        raise ValueError(
            f"Invalid {field_name}={label!r}: sentiment polarity labels must never be used "
            "as RT-05 operational issue_type, severity, or actionability labels."
        )


def load_and_adjudicate_annotations(
    csv_path: str | Path,
    valid_issues: set[str],
    valid_severities: set[str] | None = None,
) -> tuple[list[AnnotationRecord], dict[str, float]]:
    """Load dual-annotated CSV, resolve adjudications, and compute inter-annotator agreement."""
    sev_set = valid_severities or {"LOW", "MEDIUM", "HIGH"}
    rows: list[AnnotationRecord] = []
    a1_issues, a2_issues = [], []

    with Path(csv_path).open("r", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            a1_i = (row.get("annotator_1_issue") or "").strip()
            a2_i = (row.get("annotator_2_issue") or "").strip()
            adj_i = (row.get("adjudicator_issue") or "").strip()

            a1_s = (row.get("annotator_1_severity") or "").strip().upper()
            a2_s = (row.get("annotator_2_severity") or "").strip().upper()
            adj_s = (row.get("adjudicator_severity") or "").strip().upper()

            a1_a = (row.get("annotator_1_actionable") or "").strip()
            a2_a = (row.get("annotator_2_actionable") or "").strip()
            adj_a = (row.get("adjudicator_actionable") or "").strip()

            for lbl in [a1_i, a2_i, adj_i]:
                if lbl:
                    validate_not_sentiment_label(lbl, "issue_type")
                    if lbl not in valid_issues:
                        raise ValueError(f"Unknown taxonomy issue_type: {lbl!r}")

            for sv in [a1_s, a2_s, adj_s]:
                if sv and sv not in sev_set:
                    raise ValueError(f"Invalid severity {sv!r}; expected one of {sorted(sev_set)}")

            disagree = (a1_i != a2_i) or (a1_s != a2_s) or (a1_a != a2_a)
            needs_adj = disagree and not (adj_i and adj_s and adj_a != "")

            if adj_i and adj_s and adj_a != "":
                res_i, res_s, res_a = adj_i, adj_s, int(adj_a)
            elif not disagree and a1_i and a1_s and a1_a != "":
                res_i, res_s, res_a = a1_i, a1_s, int(a1_a)
            else:
                res_i, res_s, res_a = None, None, None

            if a1_i and a2_i:
                a1_issues.append(a1_i)
                a2_issues.append(a2_i)

            rows.append(
                AnnotationRecord(
                    record_id=row["record_id"],
                    source_channel=row["source_channel"],
                    store_id=row["store_id"],
                    raw_text=row["raw_text"],
                    resolved_issue=res_i,
                    resolved_severity=res_s,
                    resolved_actionable=res_a,
                    needs_adjudication=needs_adj,
                    provenance_tag=row.get("provenance_tag", "HUMAN_ANNOTATED"),
                )
            )

    agreement = 0.0
    kappa = 0.0
    if a1_issues:
        agreement = sum(x == y for x, y in zip(a1_issues, a2_issues)) / len(a1_issues)
        kappa = float(cohen_kappa_score(a1_issues, a2_issues)) if len(set(a1_issues + a2_issues)) > 1 else 1.0

    summary = {
        "total_rows": float(len(rows)),
        "resolved_rows": float(sum(r.resolved_issue is not None for r in rows)),
        "needs_adjudication": float(sum(r.needs_adjudication for r in rows)),
        "raw_issue_agreement": agreement,
        "cohen_kappa_issue": kappa,
    }
    return rows, summary


class WeakRuleRegistry:
    """Extensible interface for future taxonomy weak-supervision rules (Level 3 / Snorkel-ready)."""

    def __init__(self) -> None:
        self._rules: list[tuple[str, Callable[[str], Optional[str]]]] = []

    def register(self, name: str, fn: Callable[[str], Optional[str]]) -> None:
        self._rules.append((name, fn))

    def apply(self, texts: Iterable[str]) -> list[dict[str, Optional[str]]]:
        outputs: list[dict[str, Optional[str]]] = []
        for txt in texts:
            votes = {name: fn(txt) for name, fn in self._rules}
            outputs.append(votes)
        return outputs
