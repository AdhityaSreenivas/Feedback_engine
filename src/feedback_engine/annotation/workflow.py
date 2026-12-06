"""RT-05 multi-annotator validation, export/import, adjudication, and weak-supervision hooks."""

from __future__ import annotations

from collections import Counter
import csv
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Optional, Sequence

import polars as pl
from sklearn.metrics import cohen_kappa_score, confusion_matrix

from feedback_engine.contracts import DeduplicationResult, RawRecord
from feedback_engine.logging_utils import get_logger
from feedback_engine.security import sanitize_rows_for_csv

logger = get_logger(__name__)

SENTIMENT_ONLY_TERMS = {"positive", "negative", "neutral", "pos", "neg", "neu", "mixed"}

ANNOTATION_COLUMNS = [
    "record_id",
    "source_channel",
    "store_id",
    "timestamp",
    "raw_text",
    "annotator_1_id",
    "annotator_1_timestamp",
    "annotator_1_issue",
    "annotator_1_severity",
    "annotator_1_actionable",
    "annotator_1_policy_sensitive",
    "annotator_2_id",
    "annotator_2_timestamp",
    "annotator_2_issue",
    "annotator_2_severity",
    "annotator_2_actionable",
    "annotator_2_policy_sensitive",
    "annotation_version",
    "adjudicator_id",
    "adjudication_timestamp",
    "adjudication_status",
    "adjudicator_issue",
    "adjudicator_severity",
    "adjudicator_actionable",
    "adjudicator_policy_sensitive",
    "adjudication_notes",
    "needs_adjudication",
    "provenance_tag",
]

IAA_INTERPRETATION_NOTE = (
    "Inter-annotator agreement (Cohen's kappa / raw agreement) measures consistency between annotators only "
    "and MUST NOT be treated as proof of label correctness against true operational outcomes."
)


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
    timestamp: Optional[str] = None
    annotator_1_id: Optional[str] = None
    annotator_1_timestamp: Optional[str] = None
    annotator_1_policy_sensitive: Optional[bool] = None
    annotator_2_id: Optional[str] = None
    annotator_2_timestamp: Optional[str] = None
    annotator_2_policy_sensitive: Optional[bool] = None
    annotation_version: str = "rt05-ann-v1"
    adjudicator_id: Optional[str] = None
    adjudication_timestamp: Optional[str] = None
    adjudication_status: str = "PENDING_ADJUDICATION"
    resolved_policy_sensitive: Optional[bool] = None
    adjudication_notes: Optional[str] = None
    disagreement_fields: list[str] = field(default_factory=list)


def validate_not_sentiment_label(label: str, field_name: str) -> None:
    """Reject sentiment polarity labels masquerading as RT-05 operational labels."""
    if label.strip().lower() in SENTIMENT_ONLY_TERMS:
        raise ValueError(
            f"Invalid {field_name}={label!r}: sentiment polarity labels must never be used "
            "as RT-05 operational issue_type, severity, or actionability labels."
        )


def _parse_optional_bool_flag(raw_val: Any, field_name: str) -> Optional[bool]:
    if raw_val is None:
        return None
    txt = str(raw_val).strip().lower()
    if not txt:
        return None
    if txt in {"1", "true", "yes", "y"}:
        return True
    if txt in {"0", "false", "no", "n"}:
        return False
    raise ValueError(f"Invalid boolean value {raw_val!r} for {field_name}; expected true/false/0/1.")


def _parse_optional_actionable(raw_val: Any, field_name: str) -> Optional[int]:
    if raw_val is None:
        return None
    txt = str(raw_val).strip()
    if not txt:
        return None
    if txt in {"0", "1"}:
        return int(txt)
    raise ValueError(f"Invalid {field_name}={raw_val!r}; expected 0 or 1.")


def _read_annotation_rows(path: Path) -> tuple[list[dict[str, Any]], set[str]]:
    if not path.exists():
        raise FileNotFoundError(f"Annotation file not found: {path}")
    suffix = path.suffix.lower()
    if suffix == ".parquet":
        df = pl.read_parquet(path)
        return df.to_dicts(), set(df.columns)
    if suffix == ".csv":
        with path.open("r", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            cols = set(reader.fieldnames or [])
            return list(reader), cols
    raise ValueError(f"Unsupported annotation file format {suffix!r}; expected .csv or .parquet.")


def _safe_cohen_kappa(y1: list[Any], y2: list[Any]) -> Optional[float]:
    if not y1:
        return None
    uniq = set(y1) | set(y2)
    if len(uniq) <= 1:
        return 1.0
    return float(cohen_kappa_score(y1, y2))


def write_annotation_template(output_path: str | Path, *, overwrite: bool = False) -> Path:
    """Create a blank dual-annotation CSV template compatible with the annotation handbook."""
    out = Path(output_path)
    if out.exists() and not overwrite:
        raise FileExistsError(f"Refusing to overwrite existing annotation template/file: {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerow(ANNOTATION_COLUMNS)
    return out


def export_records_for_annotation(
    raw_records: Sequence[RawRecord],
    output_path: str | Path,
    *,
    dedup_results: Optional[Sequence[DeduplicationResult]] = None,
    eligible_only: bool = True,
    annotation_version: str = "rt05-ann-v1",
) -> Path:
    """Export eligible records to CSV/Parquet for annotation without overwriting prior files or exposing PII."""
    out = Path(output_path)
    if out.exists():
        raise FileExistsError(
            f"Refusing to overwrite existing annotation export batch at: {out}. "
            "Use a new filename/batch version to preserve provenance."
        )

    eligible_ids: Optional[set[str]] = None
    if eligible_only and dedup_results is not None:
        eligible_ids = {d.record_id for d in dedup_results if d.eligible_for_counting}

    rows: list[dict[str, Any]] = []
    for r in raw_records:
        if eligible_ids is not None and r.record_id not in eligible_ids:
            continue
        row = {col: "" for col in ANNOTATION_COLUMNS}
        row["record_id"] = r.record_id
        row["source_channel"] = r.source_channel.value
        row["store_id"] = r.store_id
        row["timestamp"] = r.timestamp.isoformat()
        row["raw_text"] = r.raw_text
        row["annotation_version"] = annotation_version
        row["adjudication_status"] = "UNANNOTATED"
        row["needs_adjudication"] = "false"
        row["provenance_tag"] = r.provenance_tag
        rows.append(row)

    out.parent.mkdir(parents=True, exist_ok=True)
    suffix = out.suffix.lower()
    if suffix == ".csv":
        with out.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=ANNOTATION_COLUMNS)
            writer.writeheader()
            writer.writerows(sanitize_rows_for_csv(rows))
    elif suffix == ".parquet":
        df = pl.DataFrame(rows) if rows else pl.DataFrame({col: pl.Series([], dtype=pl.String) for col in ANNOTATION_COLUMNS})
        df.write_parquet(out)
    else:
        raise ValueError(f"Unsupported export format {suffix!r}; expected .csv or .parquet.")

    logger.info("Exported %d records for annotation to %s (PII excluded).", len(rows), out)
    return out


def load_annotation_batch_with_report(
    annotation_path: str | Path,
    valid_issues: set[str],
    valid_severities: set[str] | None = None,
    *,
    reject_duplicates: bool = True,
) -> tuple[list[AnnotationRecord], dict[str, float], dict[str, Any]]:
    """Import CSV/Parquet annotations, validate taxonomy, compute IAA metrics, and preserve disagreements."""
    path = Path(annotation_path)
    raw_rows, cols = _read_annotation_rows(path)
    required_min = {
        "record_id",
        "source_channel",
        "store_id",
        "raw_text",
        "annotator_1_issue",
        "annotator_1_severity",
        "annotator_1_actionable",
        "annotator_2_issue",
        "annotator_2_severity",
        "annotator_2_actionable",
    }
    missing_cols = sorted(required_min - cols)
    if missing_cols:
        raise ValueError(f"Annotation file {path} missing required columns: {missing_cols}")

    sev_set = valid_severities or {"LOW", "MEDIUM", "HIGH"}
    rows: list[AnnotationRecord] = []
    seen_ids: set[str] = set()
    duplicate_ids: list[str] = []

    a1_issues, a2_issues = [], []
    a1_sevs, a2_sevs = [], []
    a1_acts, a2_acts = [], []
    missing_annotator_rows = 0
    adjudicated_count = 0

    for row in raw_rows:
        rid = str(row.get("record_id") or "").strip()
        if not rid:
            raise ValueError("Annotation row contains blank record_id.")
        if rid in seen_ids:
            duplicate_ids.append(rid)
            if reject_duplicates:
                raise ValueError(f"Duplicate annotation submission detected for record_id={rid!r}.")
            continue
        seen_ids.add(rid)

        a1_i = str(row.get("annotator_1_issue") or "").strip()
        a2_i = str(row.get("annotator_2_issue") or "").strip()
        adj_i = str(row.get("adjudicator_issue") or "").strip()

        a1_s = str(row.get("annotator_1_severity") or "").strip().upper()
        a2_s = str(row.get("annotator_2_severity") or "").strip().upper()
        adj_s = str(row.get("adjudicator_severity") or "").strip().upper()

        a1_a_int = _parse_optional_actionable(row.get("annotator_1_actionable"), "annotator_1_actionable")
        a2_a_int = _parse_optional_actionable(row.get("annotator_2_actionable"), "annotator_2_actionable")
        adj_a_int = _parse_optional_actionable(row.get("adjudicator_actionable"), "adjudicator_actionable")

        a1_pol = _parse_optional_bool_flag(row.get("annotator_1_policy_sensitive"), "annotator_1_policy_sensitive")
        a2_pol = _parse_optional_bool_flag(row.get("annotator_2_policy_sensitive"), "annotator_2_policy_sensitive")
        adj_pol = _parse_optional_bool_flag(row.get("adjudicator_policy_sensitive"), "adjudicator_policy_sensitive")

        for lbl in [a1_i, a2_i, adj_i]:
            if lbl:
                validate_not_sentiment_label(lbl, "issue_type")
                if lbl not in valid_issues:
                    raise ValueError(f"Unknown taxonomy issue_type: {lbl!r}")

        for sv in [a1_s, a2_s, adj_s]:
            if sv and sv not in sev_set:
                raise ValueError(f"Invalid severity {sv!r}; expected one of {sorted(sev_set)}")

        a1_complete = bool(a1_i and a1_s and a1_a_int is not None)
        a2_complete = bool(a2_i and a2_s and a2_a_int is not None)
        adj_complete = bool(adj_i and adj_s and adj_a_int is not None)

        disagree_fields: list[str] = []
        if a1_i != a2_i:
            disagree_fields.append("issue_type")
        if a1_s != a2_s:
            disagree_fields.append("severity")
        if a1_a_int != a2_a_int:
            disagree_fields.append("actionable")
        if a1_pol is not None and a2_pol is not None and a1_pol != a2_pol:
            disagree_fields.append("policy_sensitive")

        if not (a1_complete and a2_complete) and not adj_complete:
            missing_annotator_rows += 1

        disagree = bool(disagree_fields)
        needs_adj = (disagree or not (a1_complete and a2_complete)) and not adj_complete

        if adj_complete:
            res_i, res_s, res_a = adj_i, adj_s, int(adj_a_int)
            res_pol = adj_pol if adj_pol is not None else a1_pol
            adj_status = "ADJUDICATED"
            adjudicated_count += 1
        elif a1_complete and a2_complete and not disagree:
            res_i, res_s, res_a = a1_i, a1_s, int(a1_a_int)
            res_pol = a1_pol if a1_pol is not None else a2_pol
            adj_status = "AGREED"
        else:
            res_i, res_s, res_a = None, None, None
            res_pol = None
            adj_status = "PENDING_ADJUDICATION" if disagree else "INCOMPLETE"

        if a1_i and a2_i:
            a1_issues.append(a1_i)
            a2_issues.append(a2_i)
        if a1_s and a2_s:
            a1_sevs.append(a1_s)
            a2_sevs.append(a2_s)
        if a1_a_int is not None and a2_a_int is not None:
            a1_acts.append(a1_a_int)
            a2_acts.append(a2_a_int)

        ptag = str(row.get("provenance_tag") or "").strip() or "HUMAN_ANNOTATED"
        ts_val = str(row.get("timestamp") or "").strip() or None
        rows.append(
            AnnotationRecord(
                record_id=rid,
                source_channel=str(row["source_channel"]),
                store_id=str(row["store_id"]),
                raw_text=str(row["raw_text"]),
                resolved_issue=res_i,
                resolved_severity=res_s,
                resolved_actionable=res_a,
                needs_adjudication=needs_adj,
                provenance_tag=ptag,
                timestamp=ts_val,
                annotator_1_id=str(row.get("annotator_1_id") or "").strip() or None,
                annotator_1_timestamp=str(row.get("annotator_1_timestamp") or "").strip() or None,
                annotator_1_policy_sensitive=a1_pol,
                annotator_2_id=str(row.get("annotator_2_id") or "").strip() or None,
                annotator_2_timestamp=str(row.get("annotator_2_timestamp") or "").strip() or None,
                annotator_2_policy_sensitive=a2_pol,
                annotation_version=str(row.get("annotation_version") or "rt05-ann-v1").strip() or "rt05-ann-v1",
                adjudicator_id=str(row.get("adjudicator_id") or "").strip() or None,
                adjudication_timestamp=str(row.get("adjudication_timestamp") or "").strip() or None,
                adjudication_status=adj_status,
                resolved_policy_sensitive=res_pol,
                adjudication_notes=str(row.get("adjudication_notes") or "").strip() or None,
                disagreement_fields=disagree_fields,
            )
        )

    issue_agree = sum(x == y for x, y in zip(a1_issues, a2_issues)) / len(a1_issues) if a1_issues else 0.0
    sev_agree = sum(x == y for x, y in zip(a1_sevs, a2_sevs)) / len(a1_sevs) if a1_sevs else 0.0
    act_agree = sum(x == y for x, y in zip(a1_acts, a2_acts)) / len(a1_acts) if a1_acts else 0.0

    kappa_issue = _safe_cohen_kappa(a1_issues, a2_issues)
    kappa_sev = _safe_cohen_kappa(a1_sevs, a2_sevs)
    kappa_act = _safe_cohen_kappa(a1_acts, a2_acts)

    # Per-label agreement on issue categories
    per_label: dict[str, Any] = {}
    for lbl in sorted(set(a1_issues) | set(a2_issues)):
        n1 = sum(1 for x in a1_issues if x == lbl)
        n2 = sum(1 for x in a2_issues if x == lbl)
        both = sum(1 for x, y in zip(a1_issues, a2_issues) if x == lbl and y == lbl)
        union_n = sum(1 for x, y in zip(a1_issues, a2_issues) if x == lbl or y == lbl)
        per_label[lbl] = {
            "annotator_1_count": n1,
            "annotator_2_count": n2,
            "agreed_count": both,
            "jaccard_agreement": round(both / union_n, 4) if union_n > 0 else 0.0,
        }

    cm_issue_labels = sorted(set(a1_issues) | set(a2_issues))
    cm_issue = (
        confusion_matrix(a1_issues, a2_issues, labels=cm_issue_labels).tolist()
        if cm_issue_labels
        else []
    )
    cm_sev_labels = sorted(sev_set)
    cm_sev = confusion_matrix(a1_sevs, a2_sevs, labels=cm_sev_labels).tolist() if a1_sevs else []

    resolved_rows = [r for r in rows if r.resolved_issue is not None]
    resolved_iss_dist = Counter(r.resolved_issue for r in resolved_rows if r.resolved_issue)
    resolved_sev_dist = Counter(r.resolved_severity for r in resolved_rows if r.resolved_severity)
    resolved_act_dist = Counter(r.resolved_actionable for r in resolved_rows if r.resolved_actionable is not None)
    missing_tax_classes = sorted(valid_issues - set(resolved_iss_dist.keys()))

    unresolved_disagreements = sum(1 for r in rows if r.adjudication_status == "PENDING_ADJUDICATION")
    n_total = len(rows)

    summary = {
        "total_rows": float(n_total),
        "resolved_rows": float(len(resolved_rows)),
        "needs_adjudication": float(sum(1 for r in rows if r.needs_adjudication)),
        "raw_issue_agreement": float(issue_agree),
        "cohen_kappa_issue": float(kappa_issue if kappa_issue is not None else 0.0),
    }

    report = {
        "total_rows": n_total,
        "resolved_rows": len(resolved_rows),
        "unresolved_disagreement_count": unresolved_disagreements,
        "missing_or_incomplete_count": missing_annotator_rows,
        "adjudicated_count": adjudicated_count,
        "adjudication_rate": round(adjudicated_count / n_total, 4) if n_total > 0 else 0.0,
        "duplicate_record_ids": duplicate_ids,
        "inter_annotator_agreement": {
            "paired_issue_count": len(a1_issues),
            "raw_issue_agreement": round(float(issue_agree), 4),
            "cohen_kappa_issue": round(float(kappa_issue), 4) if kappa_issue is not None else None,
            "raw_severity_agreement": round(float(sev_agree), 4),
            "cohen_kappa_severity": round(float(kappa_sev), 4) if kappa_sev is not None else None,
            "raw_actionable_agreement": round(float(act_agree), 4),
            "cohen_kappa_actionable": round(float(kappa_act), 4) if kappa_act is not None else None,
            "per_label_issue_agreement": per_label,
            "confusion_matrix_issue": {"labels": cm_issue_labels, "matrix": cm_issue},
            "confusion_matrix_severity": {"labels": cm_sev_labels, "matrix": cm_sev},
            "iaa_interpretation_note": IAA_INTERPRETATION_NOTE,
        },
        "class_balance": {
            "resolved_issue_counts": dict(sorted(resolved_iss_dist.items())),
            "resolved_severity_counts": dict(sorted(resolved_sev_dist.items())),
            "resolved_actionable_counts": {str(k): v for k, v in sorted(resolved_act_dist.items())},
            "missing_taxonomy_classes": missing_tax_classes,
        },
    }
    return rows, summary, report


def load_and_adjudicate_annotations(
    csv_path: str | Path,
    valid_issues: set[str],
    valid_severities: set[str] | None = None,
    *,
    reject_duplicates: bool = True,
) -> tuple[list[AnnotationRecord], dict[str, float]]:
    """Load dual-annotated CSV/Parquet, resolve adjudications, and compute agreement."""
    rows, summary, _ = load_annotation_batch_with_report(
        csv_path,
        valid_issues=valid_issues,
        valid_severities=valid_severities,
        reject_duplicates=reject_duplicates,
    )
    return rows, summary


def prepare_evaluation_ready_annotations(
    *,
    annotation_path: str | Path,
    output_path: str | Path,
    valid_issues: set[str],
    valid_severities: set[str] | None = None,
    raw_records_by_id: Optional[dict[str, RawRecord]] = None,
    require_zero_unresolved: bool = True,
    allow_synthetic: bool = False,
) -> dict[str, Any]:
    """Produce a validated evaluation-ready dataset CSV/Parquet only when all checks pass."""
    out = Path(output_path)
    if out.exists():
        raise FileExistsError(f"Refusing to overwrite existing evaluation-ready file: {out}")

    records, _, report = load_annotation_batch_with_report(
        annotation_path,
        valid_issues=valid_issues,
        valid_severities=valid_severities,
        reject_duplicates=True,
    )
    if not records:
        raise ValueError("Cannot produce evaluation-ready dataset from 0 annotation rows.")
    if require_zero_unresolved and (report["unresolved_disagreement_count"] > 0 or report["missing_or_incomplete_count"] > 0):
        raise ValueError(
            "Annotation batch contains unresolved disagreements or missing annotations "
            f"(unresolved={report['unresolved_disagreement_count']}, incomplete={report['missing_or_incomplete_count']}). "
            "Complete adjudication before producing an evaluation-ready dataset."
        )

    provenances = sorted({r.provenance_tag for r in records})
    has_synth = any(p.upper().startswith("SYNTHETIC_") for p in provenances)
    has_non_synth = any(not p.upper().startswith("SYNTHETIC_") for p in provenances)
    if has_synth and has_non_synth:
        raise ValueError(f"Mixed synthetic and real provenance in annotation batch: {provenances}")
    if has_synth and not allow_synthetic:
        raise ValueError(f"Synthetic provenance rejected for evaluation-ready dataset: {provenances}")

    ready_rows: list[dict[str, Any]] = []
    for rec in records:
        if rec.resolved_issue is None or rec.resolved_severity is None or rec.resolved_actionable is None:
            continue
        ts = rec.timestamp
        if not ts and raw_records_by_id and rec.record_id in raw_records_by_id:
            ts = raw_records_by_id[rec.record_id].timestamp.isoformat()
        if not ts:
            raise ValueError(
                f"Annotated record {rec.record_id!r} lacks `timestamp` and could not be matched to raw records."
            )
        ready_rows.append(
            {
                "record_id": rec.record_id,
                "source_channel": rec.source_channel,
                "store_id": rec.store_id,
                "timestamp": ts,
                "raw_text": rec.raw_text,
                "issue_type": rec.resolved_issue,
                "severity": rec.resolved_severity,
                "actionable": rec.resolved_actionable,
                "policy_sensitive": rec.resolved_policy_sensitive,
                "adjudication_status": rec.adjudication_status,
                "annotation_version": rec.annotation_version,
                "provenance_tag": rec.provenance_tag,
            }
        )

    if not ready_rows:
        raise ValueError("Zero resolved annotations remain for evaluation export.")

    out.parent.mkdir(parents=True, exist_ok=True)
    suffix = out.suffix.lower()
    if suffix == ".csv":
        fieldnames = list(ready_rows[0].keys())
        with out.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=fieldnames)
            w.writeheader()
            w.writerows(sanitize_rows_for_csv(ready_rows))
    elif suffix == ".parquet":
        pl.DataFrame(ready_rows).write_parquet(out)
    else:
        raise ValueError(f"Unsupported output format {suffix!r}; expected .csv or .parquet.")

    return {
        "output_path": str(out),
        "n_evaluation_ready_rows": len(ready_rows),
        "provenances": provenances,
        "annotation_report": report,
    }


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
