"""Lab runs on a custom dataset: predict-only (mode A) and train-and-evaluate (mode B).

* **Mode A, predict-only.** The submitted classifier configuration is trained on the official public labels and
  applied to the uploaded feedback. Without labels its accuracy cannot be checked. If the upload carries labels,
  rows whose ``feedback_id`` is among the official training labels are excluded from scoring (they were seen in
  training), and the rest are scored as an external check.
* **Mode B, train-and-evaluate.** The same fixed configuration (no tuning) is trained on the earliest labelled
  weeks of the upload and scored once on the latest ones, using the upload's own taxonomy. The split is by time:
  every test row is later than every training row.
"""

from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from ..experiment import evaluate_predictions, prepare
from ..features import normalise_text
from ..heads import HeadConfig, R5Classifier
from ..io import R5Bundle, load_bundle
from ..taxonomy import Taxonomy
from .config import LabConfig
from .metrics import p1_mask, per_class_prf, safety_metrics, severity_confusion
from .workspace import Workspace

EXP = Path(__file__).resolve().parents[4] / "experiments" / "r5"
DOMAIN_SHIFT_CAVEAT = (
    "Scores on a custom dataset describe that dataset only. A different store network, language mix, channel mix or "
    "labelling practice can move them in either direction; they are not an estimate of the RT-05 hidden split."
)


def selected_config() -> HeadConfig:
    """The classifier configuration chosen on the development folds (the one the submission uses)."""
    summary = json.loads((EXP / "phase2" / "dev_summary.json").read_text(encoding="utf-8"))
    return HeadConfig(**summary["selected_config"])


@dataclass
class OfficialModel:
    """The submitted configuration trained on the official public labels."""

    model: R5Classifier
    taxonomy: Taxonomy
    train_ids: frozenset[str]
    train_texts: frozenset[str]


def train_official(official_dir: Path, cfg: HeadConfig | None = None) -> OfficialModel:
    """Train the selected configuration on every official public label (as ``phase2_classifier.py final``)."""
    b = load_bundle(official_dir / "feedback.csv")
    tax = Taxonomy.from_frame(b.taxonomy)
    _, lab = prepare(b)
    model = R5Classifier(tax, cfg or selected_config()).fit(lab)
    return OfficialModel(model, tax, frozenset(lab["feedback_id"]), frozenset(lab["text"].map(normalise_text).tolist()))


def _prepare_custom(ws: Workspace, require_labels: bool) -> tuple[R5Bundle, pd.DataFrame, pd.DataFrame | None]:
    b = load_bundle(ws.data_dir / "feedback.csv", require_labels=require_labels)
    if b.labels is None:
        from ..attribution import official_candidate_stores
        from ..weeks import week_index_from_calendar

        fb = b.feedback.copy()
        fb["week"] = week_index_from_calendar(fb["created_at"], b.calendar)
        fb["n_official_stores"] = official_candidate_stores(fb, b.stores).map(len).astype(int)
        return b, fb, None
    fb, lab = prepare(b)
    return b, fb, lab


def _write_run(run_dir: Path, config: dict, metrics: dict, predictions: pd.DataFrame) -> None:
    (run_dir / "config.json").write_text(json.dumps(config, indent=2, default=str) + "\n", encoding="utf-8")
    (run_dir / "metrics.json").write_text(json.dumps(metrics, indent=2, default=str) + "\n", encoding="utf-8")
    predictions.to_csv(run_dir / "predictions.csv", index=False)


def _classification_block(pred: pd.DataFrame, truth: pd.DataFrame, tax: Taxonomy) -> dict:
    official = evaluate_predictions(pred, truth)
    m = truth.merge(pred, on="feedback_id", suffixes=("", "_pred"))
    return {
        "official": official["official"],
        "safety": safety_metrics(pred, truth, tax),
        "severity_confusion": severity_confusion(m["severity"], m["severity_pred"]).to_dict(),
        "issue_per_class": per_class_prf(m["issue_type_id"], m["issue_type_id_pred"]).to_dict(orient="records"),
        "issue_confusion_offdiag_top": official["issue_confusion_offdiag_top"],
    }


def run_predict_only(ws: Workspace, official: OfficialModel) -> dict:
    """Mode A: score the upload with the officially trained model; evaluate only on labels it never saw."""
    t0 = time.time()
    b, fb, lab = _prepare_custom(ws, require_labels=False)
    pred = official.model.predict(fb)
    pred["p1"] = p1_mask(pred, official.taxonomy).to_numpy()
    pred["owner"] = pred["issue_type_id"].map(official.taxonomy.owner)
    custom_ids = set(b.taxonomy["issue_type_id"].str.strip().str.upper())
    notes = []
    if custom_ids != set(official.taxonomy.ids):
        notes.append(
            "The uploaded taxonomy differs from the official one; predictions use the official issue types "
            f"({len(set(official.taxonomy.ids) - custom_ids)} official types not in the upload, "
            f"{len(custom_ids - set(official.taxonomy.ids))} uploaded types the model cannot predict)."
        )
    evaluation: dict = {"status": "unverifiable", "reason": "No labels were uploaded, so accuracy cannot be checked."}
    if lab is not None:
        seen = lab["feedback_id"].isin(official.train_ids)
        same_text = lab["text"].map(normalise_text).isin(official.train_texts)
        usable = lab[~seen & lab["issue_type_id"].isin(official.taxonomy.ids)]
        if usable.empty:
            evaluation = {
                "status": "unverifiable",
                "reason": f"All {len(lab)} labelled rows were in the official training labels (or use issue types "
                "the official model does not know), so scoring them would be in-sample.",
            }
        else:
            evaluation = {
                "status": "external_check",
                "n_scored": len(usable),
                "n_excluded_seen_in_training": int(seen.sum()),
                "n_scored_with_text_identical_to_a_training_text": int((same_text & ~seen).loc[usable.index].sum()),
                **_classification_block(
                    pred[pred["feedback_id"].isin(usable["feedback_id"])], usable, official.taxonomy
                ),
            }
    out = pred[["feedback_id", "issue_type_id", "severity", "actionable", "issue_confidence", "p1", "owner"]]
    summary = {
        "mode": "predict_only",
        "rows": len(out),
        "actionable": int(out["actionable"].sum()),
        "p1": int(out["p1"].sum()),
        "classification_score": (evaluation.get("official") or {}).get("classification_score"),
        "evaluation": evaluation["status"],
        "seconds": round(time.time() - t0, 1),
    }
    metrics = {
        "summary": summary,
        "evaluation": evaluation,
        "notes": notes,
        "prediction_mix": {
            "issue_type": out["issue_type_id"].value_counts().to_dict(),
            "severity": out["severity"].value_counts().to_dict(),
            "owner": out["owner"].value_counts().to_dict(),
        },
        "low_confidence_share": round(float((out["issue_confidence"] < 0.5).mean()), 4),
        "caveat": DOMAIN_SHIFT_CAVEAT,
    }
    config = {"mode": "predict_only", "model": "official selected configuration trained on official public labels"}
    config["classifier"] = official.model.config.to_dict()
    _write_run(ws.new_run_dir("predict"), config, metrics, out)
    return metrics


def chronological_split(lab: pd.DataFrame, cfg: LabConfig) -> tuple[list[int], list[int]]:
    """Labelled weeks split by time: the latest ``test_week_share`` (at least ``min_test_weeks``) are the test set."""
    weeks = sorted(int(w) for w in lab["week"].dropna().unique())
    if len(weeks) < 2:
        raise ValueError("Train-and-evaluate needs labels in at least two calendar weeks")
    n_test = min(len(weeks) - 1, max(cfg.min_test_weeks, math.ceil(cfg.test_week_share * len(weeks))))
    return weeks[:-n_test], weeks[-n_test:]


def run_train_evaluate(ws: Workspace, cfg: LabConfig, head_cfg: HeadConfig | None = None) -> dict:
    """Mode B: fixed configuration, trained on the earliest labelled weeks, scored once on the latest."""
    t0 = time.time()
    b, _fb, lab = _prepare_custom(ws, require_labels=True)
    tax = Taxonomy.from_frame(b.taxonomy)
    lab = lab[lab["week"].notna()].copy()
    train_weeks, test_weeks = chronological_split(lab, cfg)
    train = lab[lab["week"].isin(train_weeks)]
    test = lab[lab["week"].isin(test_weeks)]
    if train["created_at"].max() >= test["created_at"].min():
        raise AssertionError("time split violated: a training row is not earlier than every test row")
    head_cfg = head_cfg or selected_config()
    model = R5Classifier(tax, head_cfg).fit(train)
    pred = model.predict(test)
    block = _classification_block(pred, test, tax)
    train_counts = train["issue_type_id"].value_counts()
    warnings = []
    unseen = sorted(set(test["issue_type_id"]) - set(train_counts.index))
    if unseen:
        warnings.append(f"{len(unseen)} test classes never appear in training and cannot be predicted: {unseen}")
    rare = sorted(train_counts[train_counts < cfg.rare_class_min].index)
    if rare:
        warnings.append(f"{len(rare)} classes have fewer than {cfg.rare_class_min} training examples: {rare}")
    if block["safety"]["true_critical"] < 5:
        warnings.append("Fewer than 5 critical records in the test weeks: critical recall is not reliable.")
    out = pred[["feedback_id", "issue_type_id", "severity", "actionable", "issue_confidence"]].merge(
        test[["feedback_id", "issue_type_id", "severity", "actionable"]].rename(
            columns={
                "issue_type_id": "true_issue_type_id",
                "severity": "true_severity",
                "actionable": "true_actionable",
            }
        ),
        on="feedback_id",
    )
    off = block["official"]
    summary = {
        "mode": "train_evaluate",
        "train_rows": len(train),
        "test_rows": len(test),
        "classification_score": off["classification_score"],
        "issue_macro_f1": off["issue_type_macro_f1"],
        "severity_weighted_f1": off["severity_weighted_f1"],
        "actionable_f1": off["actionable_f1"],
        "p1_recall_high_critical": block["safety"]["p1_recall_of_true_high_or_critical"]["value"],
        "exact_critical_recall": block["safety"]["exact_critical_recall"]["value"],
        "seconds": round(time.time() - t0, 1),
    }
    metrics = {
        "summary": summary,
        "split": {
            "train_weeks": train_weeks,
            "test_weeks": test_weeks,
            "train_last_record": str(train["created_at"].max()),
            "test_first_record": str(test["created_at"].min()),
            "rule": "latest labelled weeks held out; every test row is later than every training row; nothing tuned",
        },
        **block,
        "class_coverage_warnings": warnings,
        "caveat": DOMAIN_SHIFT_CAVEAT,
    }
    config = {"mode": "train_evaluate", "lab": cfg.to_dict(), "classifier": head_cfg.to_dict()}
    _write_run(ws.new_run_dir("traineval"), config, metrics, out)
    return metrics


def compare_runs(a: dict, b: dict) -> pd.DataFrame:
    """Side-by-side summary of two runs' ``metrics.json`` summaries."""
    keys = list(dict.fromkeys(list(a.get("summary", {})) + list(b.get("summary", {}))))
    return pd.DataFrame(
        {"metric": keys, "run A": [a["summary"].get(k) for k in keys], "run B": [b["summary"].get(k) for k in keys]}
    )


__all__ = [
    "DOMAIN_SHIFT_CAVEAT",
    "OfficialModel",
    "chronological_split",
    "compare_runs",
    "run_predict_only",
    "run_train_evaluate",
    "selected_config",
    "train_official",
]
