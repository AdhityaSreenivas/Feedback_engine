#!/usr/bin/env python
"""Validate incident-association links.

    python FULL_CODE/scripts/r5/phase4_association_check.py bench    # injected cross-channel copies (known truth)
    python FULL_CODE/scripts/r5/phase4_association_check.py sample   # blinded pair sheet from the real data
    python FULL_CODE/scripts/r5/phase4_association_check.py score    # unblind the judged sheet

bench: every cross-channel scenario of the bench seed sets (tuning and both held-out sets) is injected; records are
predicted by the detector's own runtime model; links for each incident week are compared with the known
(original, copy) pairs. sample: 30 probable, 30 possible and 20 unlinked same-store same-issue pairs from four
hidden-period weeks are shuffled into a sheet without their state; a judge marks each pair same incident
yes / no / unclear; score reports precision per state.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "FULL_CODE" / "src"))

from feedback_engine.r5.attribution import official_candidate_stores, product_attribution
from feedback_engine.r5.bench.inject import inject
from feedback_engine.r5.bench.run import make_scenarios, organic_context
from feedback_engine.r5.detector.core import ModelCache, _predict_rows
from feedback_engine.r5.io import load_bundle
from feedback_engine.r5.model_configs import SELECTED
from feedback_engine.r5.product.association import EXACT, POSSIBLE, PROBABLE, associate

OUT = ROOT / "FULL_CODE" / "experiments" / "r5" / "phase4"
SEED = 20261218


def _records(bundle, rows, preds):
    att = product_attribution(rows, bundle.stores)
    return pd.DataFrame(
        {
            "feedback_id": rows["feedback_id"].to_numpy(),
            "created_at": rows["created_at"].to_numpy(),
            "channel": rows["channel"].to_numpy(),
            "text": rows["text"].to_numpy(),
            "attributed_store_id": att["attributed_store_id"].to_numpy(),
            "issue_type_id": preds,
        }
    )


def bench() -> int:
    b = load_bundle(ROOT / "data" / "feedback.csv")
    cache = ModelCache()
    org = organic_context(b, cache)
    seeds = [s for s in list(range(1, 37)) + list(range(1001, 1037)) + list(range(2001, 2037))]
    scen = [s for s in make_scenarios(b, seeds, org) if s.kind == "cross_channel"]
    tp = fn = 0
    probable_inj = probable_true = 0
    possible_on_copies = 0
    for sc in scen:
        inj = inject(b, sc, org["weekly"])
        rows = inj.bundle.feedback.copy()
        rows["n_official_stores"] = official_candidate_stores(rows, b.stores).map(len).astype(int).to_numpy()
        preds = _predict_rows(inj.bundle, rows, SELECTED, cache)["pred_issue"].to_numpy()
        rec = _records(b, rows, preds)
        true_pairs = {frozenset(p) for p in inj.copy_pairs}
        injected = set(inj.truth_types)
        weeks = sorted(
            {
                ts.normalize() - pd.Timedelta(days=ts.day_of_week)
                for ts in rows.loc[rows["feedback_id"].isin(injected), "created_at"]
            }
        )
        found = {}
        for monday in weeks:
            a = associate(rec[rec["created_at"] < monday + pd.Timedelta(days=7)], monday)
            for x in a.links.itertuples():
                k = frozenset((x.feedback_id_a, x.feedback_id_b))
                found[k] = found.get(k, x.state)
        for p in true_pairs:
            st = found.get(p)
            if st in (EXACT, PROBABLE):
                tp += 1
            else:
                fn += 1
                possible_on_copies += st == POSSIBLE
        for k, st in found.items():
            if st in (EXACT, PROBABLE) and k & injected:
                probable_inj += 1
                probable_true += k in true_pairs
        print(sc.name, "pairs", len(true_pairs), "tp so far", tp, flush=True)
    res = {
        "scenarios": [s.name for s in scen],
        "true_copy_pairs": tp + fn,
        "recall_probable_or_exact": round(tp / (tp + fn), 4) if tp + fn else None,
        "missed_but_possible": int(possible_on_copies),
        "probable_links_touching_injected": probable_inj,
        "precision_probable_on_injected": round(probable_true / probable_inj, 4) if probable_inj else None,
        "note": "Copies are paraphrases of the original complaint on another channel within 48 hours; precision counts "
        "probable/exact links touching an injected record that are not a true copy pair (e.g. two different "
        "customers of the same injected incident) as false.",
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "association_bench.json").write_text(json.dumps(res, indent=2) + "\n")
    print(json.dumps(res, indent=2))
    return 0


def sample() -> int:
    b = load_bundle(ROOT / "data" / "feedback.csv")
    pred = pd.read_csv(ROOT / "submission" / "R5_predictions.csv", dtype=str).set_index("feedback_id")["issue_type_id"]
    cal = b.calendar
    hidden = cal.loc[cal["labelled_period"] == "test"].sort_values("week_index")["week_start"].tolist()
    weeks = hidden[2::3][:4]
    rows = b.feedback
    rec = _records(b, rows, rows["feedback_id"].map(pred).to_numpy())
    rng = np.random.default_rng(SEED)
    pools = {PROBABLE: [], POSSIBLE: [], "UNLINKED": []}
    for monday in weeks:
        r = rec[rec["created_at"] < monday + pd.Timedelta(days=7)]
        a = associate(r, monday)
        for x in a.links.itertuples():
            if x.state in (PROBABLE, POSSIBLE):
                pools[x.state].append((x.feedback_id_a, x.feedback_id_b))
        linked = set(a.links["feedback_id_a"]) | set(a.links["feedback_id_b"])
        w = r[(r["created_at"] >= monday) & (r["attributed_store_id"] != "") & ~r["feedback_id"].isin(linked)]
        for _, g in w.groupby(["attributed_store_id", "issue_type_id"]):
            if len(g) >= 2:
                pools["UNLINKED"].append(tuple(g["feedback_id"].iloc[:2]))
    take = {PROBABLE: 30, POSSIBLE: 30, "UNLINKED": 20}
    items = []
    for st, n in take.items():
        pool = pools[st]
        for i in rng.choice(len(pool), min(n, len(pool)), replace=False):
            items.append((st, *pool[i]))
    order = rng.permutation(len(items))
    fb = b.feedback.set_index("feedback_id")
    sheet, key = [], []
    for k, i in enumerate(order, 1):
        st, fa, fb_ = items[i]
        sheet.append(
            {
                "pair": k,
                "a_channel": fb.at[fa, "channel"],
                "a_time": str(fb.at[fa, "created_at"]),
                "a_text": fb.at[fa, "text"],
                "b_channel": fb.at[fb_, "channel"],
                "b_time": str(fb.at[fb_, "created_at"]),
                "b_text": fb.at[fb_, "text"],
                "judgement": "",
            }
        )
        key.append({"pair": k, "state": st, "feedback_id_a": fa, "feedback_id_b": fb_})
    OUT.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(sheet).to_csv(OUT / "association_blind_sheet.csv", index=False)
    pd.DataFrame(key).to_csv(OUT / "association_blind_key.csv", index=False)
    print({k: len(v) for k, v in pools.items()}, "sheet rows", len(sheet))
    return 0


def score() -> int:
    sheet = pd.read_csv(OUT / "association_blind_sheet.csv", dtype=str, keep_default_na=False)
    key = pd.read_csv(OUT / "association_blind_key.csv", dtype=str)
    m = sheet[["pair", "judgement"]].merge(key, on="pair")
    out = {}
    for st, g in m.groupby("state"):
        j = g["judgement"].str.lower()
        out[st] = {
            "n": len(g),
            "yes": int((j == "yes").sum()),
            "no": int((j == "no").sum()),
            "unclear": int((j == "unclear").sum()),
            "share_yes_of_decided": round(float((j == "yes").sum() / max(1, (j != "unclear").sum())), 4),
        }
    res = {"judge": "Claude (the AI assistant), blinded to the link state; not a human review", "by_state": out}
    (OUT / "association_manual_sample.json").write_text(json.dumps(res, indent=2) + "\n")
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit({"bench": bench, "sample": sample, "score": score}[sys.argv[1]]())
