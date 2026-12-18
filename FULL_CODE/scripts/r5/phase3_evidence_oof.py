#!/usr/bin/env python
"""Estimate how many submitted flags pass the hidden evidence check (d), which uses TRUE labels.

The local evaluator checks (d) against our own predictions, which equal the true labels on the labelled
rows (label copying), so local validity is optimistic. Here:

1. 5-fold out-of-fold predictions on the labelled rows give the precision of a predicted type by
   confidence band (how often a record predicted as type T with that confidence truly is T).
2. For every flag, each cited record counts as truly matching with probability 1/0 if it is labelled
   (true label known) or with the out-of-fold precision of its confidence band otherwise; the probability
   that at least 2 cited records truly match follows from a Poisson-binomial.

Writes FULL_CODE/experiments/r5/phase3/evidence_oof.json.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedKFold

from feedback_engine.r5.attribution import official_candidate_stores
from feedback_engine.r5.heads import SEED, R5Classifier
from feedback_engine.r5.io import load_bundle
from feedback_engine.r5.model_configs import SELECTED
from feedback_engine.r5.taxonomy import Taxonomy

ROOT = Path(__file__).resolve().parents[3]
BANDS = [0.0, 0.5, 0.7, 0.9, 1.01]


def main() -> int:
    b = load_bundle(ROOT / "data" / "feedback.csv")
    tax = Taxonomy.from_frame(b.taxonomy)
    fb = b.feedback.copy()
    fb["n_official_stores"] = official_candidate_stores(fb, b.stores).map(len).astype(int).to_numpy()
    lab = b.labels.copy()
    lab["issue_type_id"] = lab["issue_type_id"].str.strip().str.upper()
    lab["severity"] = lab["severity"].str.strip().str.lower()
    train = fb.merge(lab, on="feedback_id")
    oof = pd.Series(index=train.index, dtype=object)
    oof_conf = pd.Series(index=train.index, dtype=float)
    for tr, te in StratifiedKFold(5, shuffle=True, random_state=SEED).split(train, train["issue_type_id"]):
        m = R5Classifier(tax, SELECTED).fit(train.iloc[tr])
        p = m.predict(train.iloc[te])
        oof.iloc[te] = p["issue_type_id"].to_numpy()
        oof_conf.iloc[te] = p["issue_confidence"].to_numpy()
    ok = oof.to_numpy() == train["issue_type_id"].to_numpy()
    band = pd.cut(oof_conf, BANDS, right=False)
    prec = pd.Series(ok).groupby(band.to_numpy(), observed=False).mean()
    prec_tbl = {str(k): round(float(v), 4) for k, v in prec.items()}

    full = R5Classifier(tax, SELECTED).fit(train)
    pa = full.predict(fb)
    conf = dict(zip(pa["feedback_id"], pa["issue_confidence"], strict=False))
    truth = dict(zip(lab["feedback_id"], lab["issue_type_id"], strict=False))
    flags = pd.read_csv(ROOT / "submission" / "R5_emerging_flags.csv", dtype=str, keep_default_na=False)
    cal = b.calendar
    half = dict(zip(cal["week_start"].dt.strftime("%Y-%m-%d"), cal["labelled_period"], strict=False))

    probs, n_lab_cited = [], []
    for f in flags.itertuples():
        ps, nl = [], 0
        for x in f.evidence_feedback_ids.split(";"):
            if x in truth:
                ps.append(1.0 if truth[x] == f.issue_type_id else 0.0)
                nl += 1
            else:
                c = conf[x]
                ps.append(float(prec.iloc[np.searchsorted(BANDS, c, side="right") - 1]))
        dist = np.zeros(len(ps) + 1)
        dist[0] = 1.0
        for p in ps:
            dist[1:] = dist[1:] * (1 - p) + dist[:-1] * p
            dist[0] *= 1 - p
        probs.append(1.0 - dist[0] - dist[1])
        n_lab_cited.append(nl)
    flags["p_valid"] = probs
    flags["half"] = flags["as_of_week_start"].map(half)
    out = {
        "oof_issue_accuracy": round(float(ok.mean()), 4),
        "oof_precision_by_confidence_band": prec_tbl,
        "expected_valid_fraction": {h: round(float(g["p_valid"].mean()), 4) for h, g in flags.groupby("half")},
        "flags_with_p_valid_below_0.9": int((flags["p_valid"] < 0.9).sum()),
        "n_flags": len(flags),
        "mean_cited_records": round(float(flags["evidence_feedback_ids"].str.count(";").add(1).mean()), 2),
        "share_of_cited_records_labelled": round(
            float(np.sum(n_lab_cited) / flags["evidence_feedback_ids"].str.count(";").add(1).sum()), 4
        ),
    }
    p = ROOT / "FULL_CODE" / "experiments" / "r5" / "phase3" / "evidence_oof.json"
    p.write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
