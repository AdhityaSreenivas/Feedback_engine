"""Chronological validation for the R5 classifier.

Folds are defined by *position* among the calendar's labelled (train) weeks, so nothing depends on
literal dates or week numbers:

* development folds: first 7 labelled weeks -> next 2, first 9 -> next 2 (all tuning and selection);
* locked confirmation fold: first 11 -> last 2, run once on the configuration chosen on the dev folds.

Scores come from the organiser evaluator's own ``score`` function (imported read-only).
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from .attribution import official_candidate_stores
from .evalref import load_reference_evaluator
from .heads import HeadConfig, R5Classifier
from .io import R5Bundle
from .taxonomy import SEVERITY_ORDER, Taxonomy
from .weeks import week_index_from_calendar


@dataclass(frozen=True)
class Fold:
    """A chronological fold: train on ``train_weeks``, score on the later ``test_weeks``."""

    name: str
    train_weeks: tuple[int, ...]
    test_weeks: tuple[int, ...]


def labelled_weeks(bundle: R5Bundle) -> list[int]:
    """Week indexes whose labels are public (labelled_period == train), ascending."""
    cal = bundle.calendar
    return sorted(cal.loc[cal["labelled_period"].str.strip().str.lower() == "train", "week_index"].astype(int))


def dev_folds(bundle: R5Bundle) -> list[Fold]:
    """The two chronological development folds: first 7 weeks -> next 2, first 9 -> next 2."""
    w = labelled_weeks(bundle)
    return [Fold("dev_a", tuple(w[:7]), tuple(w[7:9])), Fold("dev_b", tuple(w[:9]), tuple(w[9:11]))]


def locked_fold(bundle: R5Bundle) -> Fold:
    """The locked confirmation fold: first 11 labelled weeks -> the last 2, run once."""
    w = labelled_weeks(bundle)
    return Fold("locked", tuple(w[:11]), tuple(w[11:13]))


def prepare(bundle: R5Bundle) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Feedback with ``week`` and ``n_official_stores``; and the labelled subset merged with labels."""
    fb = bundle.feedback.copy()
    fb["week"] = week_index_from_calendar(fb["created_at"], bundle.calendar)
    fb["n_official_stores"] = official_candidate_stores(fb, bundle.stores).map(len).astype(int)
    lab = bundle.labels.copy()
    lab["issue_type_id"] = lab["issue_type_id"].str.strip().str.upper()
    lab["severity"] = lab["severity"].str.strip().str.lower()
    labelled = fb.merge(lab, on="feedback_id", how="inner", validate="one_to_one")
    return fb, labelled


def _per_class_f1(y_true, y_pred, labels) -> dict[str, float]:
    ev = load_reference_evaluator()
    return {k: round(v, 4) for k, v in ev.f1_per_class(np.asarray(y_true), np.asarray(y_pred), labels).items()}


def evaluate_predictions(pred: pd.DataFrame, truth: pd.DataFrame) -> dict:
    """Official classification metrics (evaluator ``score``) plus diagnostics."""
    ev = load_reference_evaluator()
    p = pred[["feedback_id", "issue_type_id", "severity", "actionable"]].copy()
    t = truth[["feedback_id", "issue_type_id", "severity", "actionable"]].copy()
    t["actionable"] = t["actionable"].astype(int)
    res = ev.score(p, t, None, None)
    m = t.merge(p, on="feedback_id", suffixes=("", "_pred"))
    sev_rec = {}
    for s in ("critical", "high"):
        sel = m["severity"] == s
        sev_rec[f"{s}_recall_exact"] = round(float((m.loc[sel, "severity_pred"] == s).mean()), 4) if sel.any() else None
    classes = sorted(set(m["issue_type_id"]))
    conf = pd.crosstab(m["issue_type_id"], m["issue_type_id_pred"]).reindex(index=classes).fillna(0).astype(int)
    return {
        "official": {
            k: res[k]
            for k in (
                "issue_type_macro_f1",
                "severity_weighted_f1",
                "actionable_f1",
                "classification_score",
                "precision_statement",
            )
        },
        "n_rows": len(m),
        "severity_recall": sev_rec,
        "severity_confusion": pd.crosstab(m["severity"], m["severity_pred"])
        .reindex(index=list(SEVERITY_ORDER))
        .fillna(0)
        .astype(int)
        .to_dict(),
        "issue_per_class_f1": _per_class_f1(m["issue_type_id"], m["issue_type_id_pred"], classes),
        "issue_confusion_offdiag_top": _top_confusions(conf),
    }


def _top_confusions(conf: pd.DataFrame, k: int = 10) -> list[dict]:
    out = []
    for t in conf.index:
        for p_, n in conf.loc[t].items():
            if t != p_ and n > 0:
                out.append({"true": t, "pred": p_, "n": int(n)})
    return sorted(out, key=lambda d: -d["n"])[:k]


def run_fold(bundle: R5Bundle, fb: pd.DataFrame, labelled: pd.DataFrame, cfg: HeadConfig, fold: Fold) -> dict:
    """Train ``cfg`` on the fold's training weeks and score it on its test weeks (out-of-fold)."""
    tax = Taxonomy.from_frame(bundle.taxonomy)
    train = labelled[labelled["week"].isin(fold.train_weeks)]
    test = labelled[labelled["week"].isin(fold.test_weeks)]
    cutoff_week = max(fold.train_weeks)
    unlabelled = (
        fb[(fb["week"] <= cutoff_week) & ~fb["feedback_id"].isin(train["feedback_id"])] if cfg.self_training else None
    )
    t0 = time.time()
    model = R5Classifier(tax, cfg).fit(train, unlabelled)
    pred = model.predict(test)
    out = evaluate_predictions(pred, test)
    out.update(
        fold=fold.name,
        train_weeks=list(fold.train_weeks),
        test_weeks=list(fold.test_weeks),
        n_train=len(train),
        n_test=len(test),
        seconds=round(time.time() - t0, 1),
        exact_text_propagated=int(pred["exact_text_propagated"].sum()),
        chain_level_types=sorted(model.chain_level_types),
    )
    return out


def write_json(path: Path, payload: dict) -> None:
    """Write ``payload`` as indented JSON, creating the parent folder."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=False, default=str) + "\n", encoding="utf-8")
