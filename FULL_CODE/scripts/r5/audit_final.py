#!/usr/bin/env python
"""Final audit: report-only measurements on folds and data that already exist (nothing is tuned here).

    classifier  organiser baseline vs our selected classifier on the SAME chronological folds (dev A, dev B,
                locked), and P1 safety-queue recall/precision on the locked fold. The locked fold is re-run
                with the unchanged selected configuration only to obtain per-row predictions; the script
                checks that the composite equals the committed locked_fold.json and never rewrites that file.
    evidence    out-of-time version of the evidence-validity estimate: precision of a predicted issue type by
                confidence band on the later weeks of the chronological folds, applied to the submitted flags.
    stream      the submitted flags on the real stream: flags per week and the detector score of each flag.

Outputs go to FULL_CODE/experiments/r5/audit/.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from feedback_engine.r5.experiment import dev_folds, evaluate_predictions, locked_fold, prepare, write_json
from feedback_engine.r5.heads import R5Classifier
from feedback_engine.r5.io import load_bundle
from feedback_engine.r5.model_configs import SELECTED
from feedback_engine.r5.taxonomy import SEVERITY_RANK, Taxonomy

FULL_CODE = Path(__file__).resolve().parents[2]
ROOT = FULL_CODE.parent
DATA = ROOT / "data"
OUT = FULL_CODE / "experiments" / "r5" / "audit"
BASELINE = FULL_CODE / "reference" / "r5_pack" / "baseline" / "baseline.py"
BANDS = [0.0, 0.5, 0.7, 0.9, 1.01]


def load_baseline():
    """Import the organiser's untouched baseline.py read-only, as a module."""
    spec = importlib.util.spec_from_file_location("r5_organiser_baseline", BASELINE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def folds(bundle):
    return [*dev_folds(bundle), locked_fold(bundle)]


def p1_mask(df: pd.DataFrame, tax: Taxonomy) -> pd.Series:
    """The product's P1 rule (view_model.py) applied to a frame of predictions or of true labels."""
    rank = df["severity"].map(SEVERITY_RANK)
    return (df["issue_type_id"].isin(tax.high_floor_ids) & (rank >= SEVERITY_RANK["high"])) | (
        rank >= SEVERITY_RANK["critical"]
    )


def classifier() -> dict:
    b = load_bundle(DATA / "feedback.csv")
    tax = Taxonomy.from_frame(b.taxonomy)
    _fb, lab = prepare(b)
    base = load_baseline()
    raw = pd.read_csv(DATA / "feedback.csv", dtype={"store_id": str})
    btax = pd.read_csv(DATA / "issue_taxonomy.csv").set_index("issue_type_id")
    bpred = base.label(raw, btax)[["feedback_id", "issue_type_id", "severity", "actionable"]]

    out = {"note": "Baseline is rule-based (no training): it is scored directly on each fold's test rows.", "folds": {}}
    out["baseline_all_3000_labels"] = evaluate_predictions(bpred, lab)["official"]
    locked_committed = json.loads((FULL_CODE / "experiments/r5/phase2/locked_fold.json").read_text())["result"]
    for f in folds(b):
        train = lab[lab["week"].isin(f.train_weeks)]
        test = lab[lab["week"].isin(f.test_weeks)]
        ours = R5Classifier(tax, SELECTED).fit(train).predict(test)
        ev_ours = evaluate_predictions(ours, test)
        ev_base = evaluate_predictions(bpred[bpred["feedback_id"].isin(test["feedback_id"])], test)
        row = {
            "train_weeks": list(f.train_weeks),
            "test_weeks": list(f.test_weeks),
            "n_test": len(test),
            "selected": ev_ours["official"],
            "baseline": ev_base["official"],
            "baseline_severity_recall": ev_base["severity_recall"],
        }
        if f.name == "locked":
            assert (
                ev_ours["official"]["classification_score"] == locked_committed["official"]["classification_score"]
            ), "locked re-run differs from the committed locked_fold.json"
            row["matches_committed_locked_fold"] = True
            row["p1"] = p1_stats(ours, test, tax)
            row["p1_baseline"] = p1_stats(bpred[bpred["feedback_id"].isin(test["feedback_id"])], test, tax)
        out["folds"][f.name] = row
    return out


def p1_stats(pred: pd.DataFrame, truth: pd.DataFrame, tax: Taxonomy) -> dict:
    t = truth[["feedback_id", "issue_type_id", "severity", "actionable"]].copy()
    m = t.merge(pred[["feedback_id", "issue_type_id", "severity", "actionable"]], on="feedback_id", suffixes=("", "_p"))
    pp = m[["issue_type_id_p", "severity_p"]].rename(
        columns={"issue_type_id_p": "issue_type_id", "severity_p": "severity"}
    )
    queue = p1_mask(pp, tax).to_numpy()
    true_hc = m["severity"].isin(["high", "critical"]).to_numpy()
    true_rule = p1_mask(m[["issue_type_id", "severity"]], tax).to_numpy()
    true_crit = (m["severity"] == "critical").to_numpy()
    act_p = m["actionable_p"].astype(int).to_numpy() == 1
    act_t = m["actionable"].astype(int).to_numpy() == 1

    def ratio(a, b):
        return {"num": int(a), "den": int(b), "value": round(a / b, 4) if b else None}

    return {
        "n_rows": len(m),
        "queue_size": int(queue.sum()),
        "true_high_or_critical": int(true_hc.sum()),
        "queue_precision_vs_true_high_or_critical": ratio((queue & true_hc).sum(), queue.sum()),
        "queue_recall_of_true_high_or_critical": ratio((queue & true_hc).sum(), true_hc.sum()),
        "queue_recall_of_true_critical": ratio((queue & true_crit).sum(), true_crit.sum()),
        "queue_precision_vs_same_rule_on_true_labels": ratio((queue & true_rule).sum(), queue.sum()),
        "queue_recall_vs_same_rule_on_true_labels": ratio((queue & true_rule).sum(), true_rule.sum()),
        "exact_critical_recall": ratio(((m["severity_p"] == "critical") & true_crit).sum(), true_crit.sum()),
        "actionable_precision": ratio((act_p & act_t).sum(), act_p.sum()),
        "missed_true_high_or_critical_by_true_type": m.loc[true_hc & ~queue, "issue_type_id"].value_counts().to_dict(),
    }


def evidence() -> dict:
    b = load_bundle(DATA / "feedback.csv")
    tax = Taxonomy.from_frame(b.taxonomy)
    fb, lab = prepare(b)
    ok_all, conf_all, per_fold = [], [], {}
    for f in folds(b):
        train = lab[lab["week"].isin(f.train_weeks)]
        test = lab[lab["week"].isin(f.test_weeks)]
        p = R5Classifier(tax, SELECTED).fit(train).predict(test)
        ok = p["issue_type_id"].to_numpy() == test["issue_type_id"].to_numpy()
        c = p["issue_confidence"].to_numpy()
        per_fold[f.name] = band_table(ok, c)
        ok_all.append(ok)
        conf_all.append(c)
    ok, conf = np.concatenate(ok_all), np.concatenate(conf_all)
    pooled = band_table(ok, conf)
    prec = [pooled[k]["precision"] for k in pooled]

    full = R5Classifier(tax, SELECTED).fit(lab)
    pa = full.predict(fb)
    cmap = dict(zip(pa["feedback_id"], pa["issue_confidence"], strict=False))
    truth = dict(zip(lab["feedback_id"], lab["issue_type_id"], strict=False))
    flags = pd.read_csv(ROOT / "submission" / "R5_emerging_flags.csv", dtype=str, keep_default_na=False)
    half = dict(zip(b.calendar["week_start"].dt.strftime("%Y-%m-%d"), b.calendar["labelled_period"], strict=False))
    pv = []
    for f in flags.itertuples():
        ps = []
        for x in f.evidence_feedback_ids.split(";"):
            if x in truth:
                ps.append(1.0 if truth[x] == f.issue_type_id else 0.0)
            else:
                ps.append(float(prec[np.searchsorted(BANDS, cmap[x], side="right") - 1] or 0.0))
        dist = np.zeros(len(ps) + 1)
        dist[0] = 1.0
        for p in ps:
            dist[1:] = dist[1:] * (1 - p) + dist[:-1] * p
            dist[0] *= 1 - p
        pv.append(1.0 - dist[0] - dist[1])
    flags["p_valid"] = pv
    flags["half"] = flags["as_of_week_start"].map(half)
    return {
        "method": "Chronological folds (train on earlier weeks, test on the next 2): dev A, dev B, locked. The "
        "out-of-time precision of a predicted issue type by confidence band replaces the shuffled 5-fold "
        "precision of phase3/evidence_oof.json; the rest of the calculation is unchanged.",
        "precision_by_band_per_fold": per_fold,
        "precision_by_band_pooled": pooled,
        "issue_accuracy_pooled": round(float(ok.mean()), 4),
        "expected_valid_fraction": {h: round(float(g["p_valid"].mean()), 4) for h, g in flags.groupby("half")},
        "flags_with_p_valid_below_0.9": int((flags["p_valid"] < 0.9).sum()),
        "min_p_valid": round(float(flags["p_valid"].min()), 4),
        "n_flags": len(flags),
    }


def band_table(ok: np.ndarray, conf: np.ndarray) -> dict:
    band = pd.cut(conf, BANDS, right=False)
    g = pd.Series(ok).groupby(np.asarray(band), observed=False)
    return {str(k): {"n": int(v.size), "precision": round(float(v.mean()), 4) if v.size else None} for k, v in g}


def stream() -> dict:
    b = load_bundle(DATA / "feedback.csv")
    flags = pd.read_csv(ROOT / "submission" / "R5_emerging_flags.csv", dtype=str, keep_default_na=False)
    c = flags["confidence"].astype(float)
    flags["score"] = 3.0 * c / (1.0 - c)  # inverse of confidence = score / (score + 3)
    cal = b.calendar
    half = dict(zip(cal["week_start"].dt.strftime("%Y-%m-%d"), cal["labelled_period"], strict=False))
    weeks = cal["week_start"].dt.strftime("%Y-%m-%d").tolist()
    flags["half"] = flags["as_of_week_start"].map(half)
    inc = pd.read_csv(DATA / "emerging_incidents_train.csv", dtype=str)
    known = set()
    for r in inc.itertuples():
        for s in str(r.store_ids).split(";"):
            known.add((s, r.issue_type_id))
    flags["matches_public_incident"] = [
        (s, t) in known for s, t in zip(flags["store_id"], flags["issue_type_id"], strict=False)
    ]
    per_week = flags.groupby("as_of_week_start").size().reindex(weeks, fill_value=0)
    q = flags["score"].quantile([0, 0.1, 0.25, 0.5, 0.75, 0.9, 1]).round(2)
    thresholds = [1.0, 2.0, 3.0, 4.0, 6.0]
    return {
        "n_flags": len(flags),
        "weeks": len(weeks),
        "flags_per_week_histogram": {int(k): int(v) for k, v in per_week.value_counts().sort_index().items()},
        "weeks_with_3_flags": int((per_week == 3).sum()),
        "score_quantiles": {str(k): float(v) for k, v in q.items()},
        "flags_kept_at_min_score": {str(t): int((flags["score"] >= t).sum()) for t in thresholds},
        "weeks_with_no_flag_at_min_score": {
            str(t): int(
                (flags[flags["score"] >= t].groupby("as_of_week_start").size().reindex(weeks, fill_value=0) == 0).sum()
            )
            for t in thresholds
        },
        "public_incident_flags": flags.loc[
            flags["matches_public_incident"], ["as_of_week_start", "store_id", "issue_type_id", "score"]
        ]
        .round(2)
        .to_dict("records"),
        "labelled_half_flags_not_matching_public_incident": int(
            ((flags["half"].str.lower() == "train") & ~flags["matches_public_incident"]).sum()
        ),
        "score_note": "score = -log10 tail probability of the week's count plus small corroboration bonuses; "
        "confidence in the flags file = score / (score + 3).",
    }


def newcategory() -> dict:
    """How many labelled examples a new category needs (on-site drill 1), on development fold B only.

    IT12 stands in for a brand-new category: training keeps only the first k of its labelled examples
    (by time) and drops the rest; its test rows (weeks after the fold's training weeks) are scored.
    """
    b = load_bundle(DATA / "feedback.csv")
    tax = Taxonomy.from_frame(b.taxonomy)
    _fb, lab = prepare(b)
    f = dev_folds(b)[1]
    train = lab[lab["week"].isin(f.train_weeks)].sort_values("created_at")
    test = lab[lab["week"].isin(f.test_weeks)]
    new = "IT12"
    n_avail = int((train["issue_type_id"] == new).sum())
    out = {
        "stand_in_category": new,
        "fold": f.name,
        "train_examples_available": n_avail,
        "test_rows_of_category": int((test["issue_type_id"] == new).sum()),
        "by_k": {},
    }
    for k in [0, 5, 10, 20, n_avail]:
        keep_idx = train.index[train["issue_type_id"] == new][:k]
        tr = train[(train["issue_type_id"] != new) | train.index.isin(keep_idx)]
        p = R5Classifier(tax, SELECTED).fit(tr).predict(test)
        y, yp = test["issue_type_id"].to_numpy() == new, p["issue_type_id"].to_numpy() == new
        tp = int((y & yp).sum())
        prec = tp / yp.sum() if yp.sum() else None
        rec = tp / y.sum() if y.sum() else None
        f1 = 2 * prec * rec / (prec + rec) if prec and rec else 0.0
        out["by_k"][str(k)] = {
            "precision": None if prec is None else round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
            "predicted": int(yp.sum()),
        }
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["classifier", "evidence", "stream", "newcategory"])
    a = ap.parse_args()
    res = {"classifier": classifier, "evidence": evidence, "stream": stream, "newcategory": newcategory}[a.step]()
    write_json(OUT / f"{a.step}.json", res)
    print(json.dumps(res, indent=1, default=str)[:6000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
