#!/usr/bin/env python
"""Why was the public example incident (EX-1) not flagged before its naive week?

Development diagnostic only: reads emerging_incidents_train.csv (runtime code never does) and replays the
detector's own steps for each week from onset to the naive week, for the incident's store and type.
Weeks, store and type all come from the incident file; nothing here is tuned on the result.

Writes FULL_CODE/experiments/r5/phase3/ex1_diagnostic.json.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from feedback_engine.r5.attribution import official_candidate_stores
from feedback_engine.r5.detector import DetectorConfig
from feedback_engine.r5.detector.core import ModelCache, _predict_rows, _select, build_week_table, score_week
from feedback_engine.r5.heads import R5Classifier
from feedback_engine.r5.io import load_bundle
from feedback_engine.r5.model_configs import SELECTED
from feedback_engine.r5.taxonomy import Taxonomy
from feedback_engine.r5.weeks import filter_as_of

ROOT = Path(__file__).resolve().parents[3]


def main() -> int:
    b = load_bundle(ROOT / "data" / "feedback.csv")
    tax = Taxonomy.from_frame(b.taxonomy)
    cfg = DetectorConfig()
    inc = pd.read_csv(ROOT / "data" / "emerging_incidents_train.csv", dtype=str, keep_default_na=False).iloc[0]
    store, itype = inc["store_ids"].split(";")[0], inc["issue_type_id"]
    cal = b.calendar
    widx = dict(zip(cal["week_start"].dt.strftime("%Y-%m-%d"), cal["week_index"].astype(int), strict=False))
    onset, naive = widx[inc["onset_week_start"]], widx[inc["naive_detect_week_start"]]
    labels = b.labels.assign(issue_type_id=b.labels["issue_type_id"].str.strip().str.upper())
    true = dict(zip(labels["feedback_id"], labels["issue_type_id"], strict=False))

    out = {
        "incident": inc["incident_id"],
        "issue_type": itype,
        "store": store,
        "onset_week": onset,
        "naive_week": naive,
        "config": cfg.to_dict(),
        "weeks": [],
    }
    for w in range(onset, naive + 1):
        monday = cal.loc[cal["week_index"] == w, "week_start"].iloc[0]
        rows = filter_as_of(b.feedback, monday).reset_index(drop=True)
        rows["official_stores"] = official_candidate_stores(rows, b.stores).to_numpy()
        rows["n_official_stores"] = rows["official_stores"].map(len).astype(int)
        preds = _predict_rows(b, rows, SELECTED, ModelCache())
        train = rows.merge(labels, on="feedback_id")
        n_type_labels = int((train["issue_type_id"] == itype).sum())
        # Probability of the incident type for every record at the store this week (needs the full vector).
        model = R5Classifier(tax, SELECTED).fit(
            train.sort_values(
                ["created_at", "text", "channel", "issue_type_id", "severity", "actionable"], kind="mergesort"
            ).reset_index(drop=True)
        )
        week_rows = rows[
            (rows["created_at"] >= monday) & rows["official_stores"].map(lambda s: store in s)
        ].reset_index(drop=True)
        proba = model._issue_proba(model.featurizer.transform(week_rows))
        col = list(model.issue_classes).index(itype) if itype in model.issue_classes else None
        recs = []
        for i, r in week_rows.iterrows():
            p = preds.loc[rows.index[rows["feedback_id"] == r["feedback_id"]][0]]
            recs.append(
                {
                    "feedback_id": r["feedback_id"],
                    "channel": r["channel"],
                    "store_id_blank": r["store_id"] == "",
                    "true_label": true.get(r["feedback_id"]),
                    "predicted": p["pred_issue"],
                    "predicted_confidence": round(float(p["pred_conf"]), 4),
                    "prob_of_incident_type": None if col is None else round(float(proba[i, col]), 4),
                    "text": r["text"][:160],
                }
            )
        relevant = [
            x
            for x in recs
            if x["predicted"] == itype or x["true_label"] == itype or (x["prob_of_incident_type"] or 0) >= 0.2
        ]

        table = build_week_table(rows, preds, b, tax, cfg)
        scored = score_week(table, w, cfg)
        scored = scored.sort_values(
            ["score", "n_conf", "store_name", "type"], ascending=[False, False, True, True]
        ).reset_index(drop=True)
        eligible = scored[scored["n_conf"] >= cfg.min_evidence].reset_index(drop=True)
        hit = scored[(scored["store"] == store) & (scored["type"] == itype)]
        chosen = _select(scored, {}, w, cfg)
        entry = {
            "week": w,
            "as_of": monday.strftime("%Y-%m-%d"),
            "training_labels": len(train),
            f"labels_of_{itype}_available": n_type_labels,
            "records_at_store_attributed": len(week_rows),
            f"records_at_store_true_{itype}_labelled": sum(x["true_label"] == itype for x in recs),
            f"records_at_store_predicted_{itype}": sum(x["predicted"] == itype for x in recs),
            "relevant_records": relevant,
            "top3_unsuppressed": chosen[["store", "type", "n", "n_conf", "score"]].round(3).to_dict("records"),
        }
        if len(hit):
            h = hit.iloc[0]
            rank_all = int(hit.index[0]) + 1
            rank_elig = (
                int(eligible.index[(eligible["store"] == store) & (eligible["type"] == itype)][0]) + 1
                if h["n_conf"] >= cfg.min_evidence
                else None
            )
            gates = []
            if h["n_conf"] < cfg.min_evidence:
                gates.append(
                    f"minimum evidence: {int(h['n_conf'])} record(s) at probability "
                    f">= {cfg.evidence_min_confidence}, need {cfg.min_evidence}"
                )
            if rank_elig is not None and rank_elig > cfg.max_flags_per_week:
                gates.append(f"rank {rank_elig} among eligible candidates, budget {cfg.max_flags_per_week}")
            if h["downweight"] < 1:
                gates.append(f"chain context down-weight x{h['downweight']:.3f}")
            entry["candidate"] = {
                k: (
                    round(float(v), 4)
                    if isinstance(v, (float, np.floating))
                    else int(v)
                    if isinstance(v, (int, np.integer))
                    else v
                )
                for k, v in h[
                    [
                        "n",
                        "n_conf",
                        "channels",
                        "days",
                        "expected",
                        "surprise",
                        "ramp",
                        "chain_ratio",
                        "downweight",
                        "score",
                    ]
                ].items()
            }
            entry["rank_among_all"] = rank_all
            entry["rank_among_eligible"] = rank_elig
            entry["gates"] = gates or ["flagged"]
        else:
            entry["candidate"] = None
            entry["gates"] = [f"no record at the store predicted as {itype}: no candidate"]
        out["weeks"].append(entry)
        print(w, entry["gates"], flush=True)
    p = ROOT / "FULL_CODE" / "experiments" / "r5" / "phase3" / "ex1_diagnostic.json"
    p.write_text(json.dumps(out, indent=2, default=str) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
