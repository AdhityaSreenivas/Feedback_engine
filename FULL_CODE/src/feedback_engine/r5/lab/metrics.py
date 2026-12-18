"""Safety and classification metrics shared by the lab and the dashboard.

The P1 rule is the product rule in :mod:`feedback_engine.r5.product.view_model`: a type whose taxonomy floor is
high or above with severity at least high, or any record predicted critical.
"""

from __future__ import annotations

import pandas as pd

from ..taxonomy import SEVERITY_ORDER, SEVERITY_RANK, Taxonomy


def p1_mask(df: pd.DataFrame, tax: Taxonomy) -> pd.Series:
    """True where ``issue_type_id`` and ``severity`` put a record in the P1 safety queue."""
    rank = df["severity"].map(SEVERITY_RANK)
    return (df["issue_type_id"].isin(tax.high_floor_ids) & (rank >= SEVERITY_RANK["high"])) | (
        rank >= SEVERITY_RANK["critical"]
    )


def _ratio(num: int, den: int) -> dict:
    return {"num": int(num), "den": int(den), "value": round(num / den, 4) if den else None}


def safety_metrics(pred: pd.DataFrame, truth: pd.DataFrame, tax: Taxonomy) -> dict:
    """P1 queue precision/recall, exact critical recall and actionable precision/recall/F1 on matched rows."""
    t = truth[["feedback_id", "issue_type_id", "severity", "actionable"]].copy()
    m = t.merge(pred[["feedback_id", "issue_type_id", "severity", "actionable"]], on="feedback_id", suffixes=("", "_p"))
    pp = m[["issue_type_id_p", "severity_p"]].rename(
        columns={"issue_type_id_p": "issue_type_id", "severity_p": "severity"}
    )
    queue = p1_mask(pp, tax).to_numpy()
    true_hc = m["severity"].isin(["high", "critical"]).to_numpy()
    true_crit = (m["severity"] == "critical").to_numpy()
    true_rule = p1_mask(m[["issue_type_id", "severity"]], tax).to_numpy()
    act_p = m["actionable_p"].astype(int).to_numpy() == 1
    act_t = m["actionable"].astype(int).to_numpy() == 1
    tp = int((act_p & act_t).sum())
    prec = tp / act_p.sum() if act_p.sum() else None
    rec = tp / act_t.sum() if act_t.sum() else None
    f1 = 2 * prec * rec / (prec + rec) if prec and rec else None
    return {
        "n_rows": len(m),
        "p1_queue_size": int(queue.sum()),
        "true_high_or_critical": int(true_hc.sum()),
        "true_critical": int(true_crit.sum()),
        "p1_precision_vs_true_high_or_critical": _ratio((queue & true_hc).sum(), queue.sum()),
        "p1_recall_of_true_high_or_critical": _ratio((queue & true_hc).sum(), true_hc.sum()),
        "p1_recall_of_true_critical": _ratio((queue & true_crit).sum(), true_crit.sum()),
        "p1_recall_vs_same_rule_on_true_labels": _ratio((queue & true_rule).sum(), true_rule.sum()),
        "exact_critical_recall": _ratio(((m["severity_p"] == "critical") & true_crit).sum(), true_crit.sum()),
        "actionable_precision": None if prec is None else round(prec, 4),
        "actionable_recall": None if rec is None else round(rec, 4),
        "actionable_f1": None if f1 is None else round(f1, 4),
    }


def confusion(truth: pd.Series, pred: pd.Series, labels: list[str] | None = None) -> pd.DataFrame:
    """Confusion counts: rows true, columns predicted."""
    labels = labels or sorted(set(truth) | set(pred))
    return pd.crosstab(pd.Categorical(truth, labels), pd.Categorical(pred, labels), dropna=False).rename_axis(
        index="true", columns="predicted"
    )


def severity_confusion(truth: pd.Series, pred: pd.Series) -> pd.DataFrame:
    """Severity confusion in severity order (rows true, columns predicted)."""
    return confusion(truth, pred, list(SEVERITY_ORDER))


def per_class_prf(truth: pd.Series, pred: pd.Series) -> pd.DataFrame:
    """Precision, recall, F1 and support per class."""
    rows = []
    for c in sorted(set(truth) | set(pred)):
        tp = int(((truth == c) & (pred == c)).sum())
        p_n, t_n = int((pred == c).sum()), int((truth == c).sum())
        p = tp / p_n if p_n else 0.0
        r = tp / t_n if t_n else 0.0
        rows.append(
            {
                "class": c,
                "precision": round(p, 4),
                "recall": round(r, 4),
                "f1": round(2 * p * r / (p + r), 4) if p + r else 0.0,
                "support": t_n,
            }
        )
    return pd.DataFrame(rows)


__all__ = ["confusion", "p1_mask", "per_class_prf", "safety_metrics", "severity_confusion"]
