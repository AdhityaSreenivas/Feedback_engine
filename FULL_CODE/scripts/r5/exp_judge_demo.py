#!/usr/bin/env python
"""Separate experiments for the judge-demo upgrade. They never change the submitted files or any earlier result.

    safety    Development folds only (dev A, dev B; never the locked fold). How would three changes move P1
              recall and precision? (a) also escalating high-severity records of lower-floor types, (b) a
              lower probability threshold for "critical" (chosen on dev A, checked on dev B), (c) both.
              Also IT-type-level recall of the high-floor types the P1 queue relies on.
    language  Out-of-fold predictions of the submitted configuration on dev A, dev B and the locked fold,
              split by a heuristic language tag (English / Hinglish / Tamil / Marathi, guessed from the text:
              the data has no language field). Reporting only; no model change. Also how noisy the safety
              word list is per language, against the true labels (the word list is not trained, so all 3,000
              labels are used).
    detector  The adopted detector setting on a NEW seed set 4001-4036, diagnostics only: by incident kind, with
              and without a chain-wide decoy wave. Nothing is tuned and no setting is adopted from it.

Outputs: FULL_CODE/experiments/r5/judge_demo/<step>.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

from feedback_engine.r5.experiment import dev_folds, locked_fold, prepare
from feedback_engine.r5.heads import R5Classifier
from feedback_engine.r5.io import load_bundle
from feedback_engine.r5.lab.metrics import p1_mask, safety_metrics
from feedback_engine.r5.lab.runner import selected_config
from feedback_engine.r5.taxonomy import SEVERITY_RANK, Taxonomy

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "FULL_CODE" / "experiments" / "r5" / "judge_demo"
DATA = ROOT / "data" / "feedback.csv"
NEW_SEEDS = list(range(4001, 4037))

# Marker words for the heuristic language tag (transliterated). Order of the checks: Tamil, Marathi, Hinglish.
TAMIL = (
    r"\b(romba|illa|illai|irukku|iruku|pannunga|panna|vandhu|azhugudhu|adhigam|ennoda|enna|konjam|sollunga|kadai"
    r"|paathu|aachu|varala|kedaikala|thaan|ellam|nalla)\b"
)
MARATHI = (
    r"\b(aahe|ahe|nahiye|khup|zala|zhala|kara|hota|mala|tumhi|ithe|kasa|kay|hoti|ghya|milala|nako|pan|aani|aamhi)\b"
)
HINGLISH = (
    r"\b(hai|hain|nahi|nahin|bahut|kya|mein|ko|wala|wali|gaya|hua|kar|raha|rahi|bhi|ki|ka|ke|yaar|kuch|abhi|mujhe)\b"
)


def language_tag(text: str) -> str:
    """Heuristic language of a feedback text (an estimate; the data carries no language field)."""
    t = str(text).lower()
    if re.search(r"[\u0B80-\u0BFF]", t) or len(re.findall(TAMIL, t)) >= 1:
        return "Tamil (transliterated)"
    if re.search(r"[\u0900-\u097F]", t):
        return "Hindi/Marathi script"
    if len(re.findall(MARATHI, t)) >= 2:
        return "Marathi (transliterated)"
    if len(re.findall(HINGLISH, t)) >= 2:
        return "Hinglish"
    return "English"


def _write(name: str, payload: dict) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{name}.json").write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2, default=str)[:4000])


def _oof(b, folds):
    tax = Taxonomy.from_frame(b.taxonomy)
    _, lab = prepare(b)
    cfg = selected_config()
    out = []
    for f in folds:
        train, test = lab[lab["week"].isin(f.train_weeks)], lab[lab["week"].isin(f.test_weeks)]
        m = R5Classifier(tax, cfg).fit(train)
        p = m.predict(test)
        X = m.featurizer.transform(test)
        proba = m.sev_model.predict_proba(X)
        p["p_critical"] = (
            proba[:, list(m.sev_model.classes_).index("critical")] if "critical" in m.sev_model.classes_ else 0.0
        )
        out.append((f.name, test.reset_index(drop=True), p.reset_index(drop=True)))
    return tax, out


def _with_critical_threshold(p: pd.DataFrame, t: float) -> pd.DataFrame:
    q = p.copy()
    q.loc[q["p_critical"] >= t, "severity"] = "critical"
    return q


def _p1_any_high(df: pd.DataFrame, tax: Taxonomy) -> pd.Series:
    return p1_mask(df, tax) | (df["severity"].map(SEVERITY_RANK) >= SEVERITY_RANK["high"])


def _variant_stats(test, pred, tax, rule) -> dict:
    t = test[["feedback_id", "issue_type_id", "severity", "actionable"]]
    m = t.merge(pred[["feedback_id", "issue_type_id", "severity", "actionable"]], on="feedback_id", suffixes=("", "_p"))
    pp = m[["issue_type_id_p", "severity_p"]].rename(
        columns={"issue_type_id_p": "issue_type_id", "severity_p": "severity"}
    )
    q = (rule(pp, tax)).to_numpy()
    hc = m["severity"].isin(["high", "critical"]).to_numpy()
    crit = (m["severity"] == "critical").to_numpy()
    return {
        "queue": int(q.sum()),
        "precision_vs_true_high_or_critical": round(float((q & hc).sum() / q.sum()), 4) if q.sum() else None,
        "recall_of_true_high_or_critical": round(float((q & hc).sum() / hc.sum()), 4) if hc.sum() else None,
        "recall_of_true_critical": round(float((q & crit).sum() / crit.sum()), 4) if crit.sum() else None,
        "exact_critical_recall": round(float(((m["severity_p"] == "critical") & crit).sum() / crit.sum()), 4)
        if crit.sum()
        else None,
        "critical_predicted": int((m["severity_p"] == "critical").sum()),
    }


def step_safety() -> None:
    b = load_bundle(DATA)
    tax, res = _oof(b, dev_folds(b))
    (na, ta, pa), (nb, tb, pb) = res
    # (b) threshold chosen on dev A only: the lowest t whose critical precision on dev A stays >= 0.5
    grid = [0.5, 0.4, 0.3, 0.25, 0.2, 0.15, 0.1]
    sweep = []
    for t in grid:
        q = _with_critical_threshold(pa, t)
        m = ta.merge(q, on="feedback_id", suffixes=("", "_p"))
        pc = m["severity_p"] == "critical"
        tc = m["severity"] == "critical"
        sweep.append(
            {
                "threshold": t,
                "critical_predicted": int(pc.sum()),
                "critical_precision": round(float((pc & tc).sum() / pc.sum()), 4) if pc.sum() else None,
                "critical_recall": round(float((pc & tc).sum() / tc.sum()), 4) if tc.sum() else None,
            }
        )
    ok = [s for s in sweep if (s["critical_precision"] or 0) >= 0.5]
    chosen = min((s["threshold"] for s in ok), default=None)
    variants = {}
    for name, test, pred in ((na, ta, pa), (nb, tb, pb)):
        thr = _with_critical_threshold(pred, chosen) if chosen is not None else pred
        variants[name] = {
            "current_rule": _variant_stats(test, pred, tax, p1_mask),
            "a_any_high_severity_to_P1": _variant_stats(test, pred, tax, _p1_any_high),
            "b_critical_threshold": _variant_stats(test, thr, tax, p1_mask),
            "c_both": _variant_stats(test, thr, tax, _p1_any_high),
        }
    hf = sorted(tax.high_floor_ids)
    per_type = {}
    for name, test, pred in res:
        m = test.merge(pred, on="feedback_id", suffixes=("", "_p"))
        per_type[name] = {
            t: {
                "n": int((m["issue_type_id"] == t).sum()),
                "recall": round(
                    float(
                        ((m["issue_type_id"] == t) & (m["issue_type_id_p"] == t)).sum()
                        / max(1, (m["issue_type_id"] == t).sum())
                    ),
                    3,
                ),
                "confused_with": m.loc[(m["issue_type_id"] == t) & (m["issue_type_id_p"] != t), "issue_type_id_p"]
                .value_counts()
                .head(3)
                .to_dict(),
            }
            for t in hf
        }
    _write(
        "safety",
        {
            "folds": "dev A and dev B only; the locked fold is not used",
            "critical_threshold_sweep_dev_a": sweep,
            "critical_threshold_rule": (
                "lowest threshold whose critical precision on dev A is >= 0.5; then checked on dev B"
            ),
            "critical_threshold_chosen_on_dev_a": chosen,
            "variants": variants,
            "high_floor_type_recall": per_type,
            "reference_current_dev_metrics": {n: safety_metrics(p, t, tax) for n, t, p in res},
            "status": "proposal only: the submitted model, rule and files are unchanged",
        },
    )


def step_language() -> None:
    b = load_bundle(DATA)
    tax, res = _oof(b, [*dev_folds(b), locked_fold(b)])
    rows = []
    for name, test, pred in res:
        m = test.merge(
            pred[["feedback_id", "issue_type_id", "severity", "actionable"]], on="feedback_id", suffixes=("", "_p")
        )
        m["fold"] = name
        rows.append(m)
    m = pd.concat(rows, ignore_index=True)
    m["language"] = m["text"].map(language_tag)
    out = {}
    for scope, part in (
        ("dev folds (A+B)", m[m["fold"] != "locked"]),
        ("locked fold (report only)", m[m["fold"] == "locked"]),
    ):
        out[scope] = {}
        for lang, g in part.groupby("language"):
            out[scope][lang] = {
                "n": len(g),
                "issue_accuracy": round(float((g["issue_type_id"] == g["issue_type_id_p"]).mean()), 4),
                "severity_accuracy": round(float((g["severity"] == g["severity_p"]).mean()), 4),
                "actionable_accuracy": round(
                    float((g["actionable"].astype(int) == g["actionable_p"].astype(int)).mean()), 4
                ),
                "true_high_or_critical": int(g["severity"].isin(["high", "critical"]).sum()),
            }
    # safety word list noise, all labels (the word list is deterministic, not trained)
    from feedback_engine.r5.product.safety import lexicon_categories

    _, lab = prepare(b)
    lab = lab.reset_index(drop=True)
    lab["language"] = lab["text"].map(language_tag)
    lab["lexicon"] = lexicon_categories(lab).to_numpy()
    hit = lab["lexicon"] != ""
    risky = lab["severity"].isin(["high", "critical"]) | lab["issue_type_id"].isin(tax.high_floor_ids)
    lex = {}
    for lang, g in lab.groupby("language"):
        h, r = g["lexicon"] != "", risky.loc[g.index]
        lex[lang] = {
            "labelled": len(g),
            "lexicon_hits": int(h.sum()),
            "hit_precision_vs_true_high_or_high_floor": round(float((h & r).sum() / h.sum()), 4) if h.sum() else None,
            "recall_of_true_high_or_high_floor": round(float((h & r).sum() / r.sum()), 4) if r.sum() else None,
        }
    _write(
        "language",
        {
            "language_tag": "heuristic, from marker words and script; an estimate (the data has no language field)",
            "language_mix_all_feedback": b.feedback["text"].map(language_tag).value_counts().to_dict(),
            "classifier_by_language": out,
            "safety_word_list_by_language": lex,
            "safety_word_list_overall": {
                "hits": int(hit.sum()),
                "precision": round(float((hit & risky).sum() / hit.sum()), 4) if hit.sum() else None,
                "recall": round(float((hit & risky).sum() / risky.sum()), 4),
            },
            "status": "report only; no model change",
        },
    )


def step_detector() -> None:
    from feedback_engine.r5.bench.run import evaluate, make_scenarios, organic_context
    from feedback_engine.r5.detector import DetectorConfig
    from feedback_engine.r5.detector.core import ModelCache

    marker = OUT / "detector.json"
    if marker.exists():
        print("detector diagnostics on seeds 4001-4036 already ran; refusing to re-run", file=sys.stderr)
        sys.exit(2)
    b = load_bundle(DATA)
    cache = ModelCache()
    organic = organic_context(b, cache)
    cfgs = {"adopted": DetectorConfig()}
    rows, t0 = [], time.time()
    for i, sc in enumerate(make_scenarios(b, NEW_SEEDS, organic)):
        rows += evaluate(b, sc, cfgs, organic, cache, 0.3)
        print(f"[detector] {i + 1}/{len(NEW_SEEDS)} {sc.name} {sc.kind} {time.time() - t0:.0f}s", flush=True)
    df = pd.DataFrame(rows)
    _write(
        "detector",
        {
            "seeds": [NEW_SEEDS[0], NEW_SEEDS[-1]],
            "config": "adopted (DetectorConfig defaults, min_score 4.0); diagnostics only, nothing tuned",
            "mean_incident_score": round(float(df["incident_score"].mean()), 4),
            "mean_lead_weeks": round(float(df["lead_weeks"].mean()), 3),
            "detected": int(df["detect_week"].notna().sum()),
            "n": len(df),
            "by_kind": df.groupby("kind")["incident_score"].mean().round(3).to_dict(),
            "detected_by_kind": df.groupby("kind")["detect_week"].apply(lambda s: int(s.notna().sum())).to_dict(),
            "with_decoy": round(float(df.loc[df["decoy"], "incident_score"].mean()), 4),
            "without_decoy": round(float(df.loc[~df["decoy"], "incident_score"].mean()), 4),
            "decoy_flags_mean": round(float(df.loc[df["decoy"], "decoy_flags"].mean()), 3),
            "other_flags_per_week": round(float(df["flags_not_on_incident"].sum() / df["weeks_run"].sum()), 3),
            "rows": df.replace({np.nan: None}).to_dict(orient="records"),
        },
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["safety", "language", "detector"])
    a = ap.parse_args()
    {"safety": step_safety, "language": step_language, "detector": step_detector}[a.step]()
    return 0


if __name__ == "__main__":
    sys.exit(main())
