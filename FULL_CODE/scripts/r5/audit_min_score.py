#!/usr/bin/env python
"""Final audit, item 5: does a minimum detector score (min_score) improve alert quality without losing lead?

    tune     current setting (min_score 0.0) and the candidates below on the novel-text TUNING seeds 1-36
    confirm  only if a candidate passes the rule on the tuning seeds: current vs that candidate, once, on a
             NEW seed set 3001-3036 never used before (refuses to re-run)

Candidates, declared before any bench run. On the real stream every submitted flag already scores at least
3.55, so thresholds below that change nothing; 4.0 drops the weakest 9 of 75 real flags and 5.0 about half.

Rule (declared in advance): a candidate is taken to the confirmation set only if, on the tuning seeds, its
mean incident score is not lower than the current setting's and it emits fewer flags. The official flood
factor does not penalise 3 or fewer flags a week, so a threshold can only keep or lose lead score; it is
adopted only if confirmation shows no loss of mean incident score.

The previously used seed sets (1001-1036 and 2001-2036) are spent and are not used here.
Outputs go to FULL_CODE/experiments/r5/audit/.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import replace
from pathlib import Path

import pandas as pd

from feedback_engine.r5.bench.run import evaluate, make_scenarios, organic_context
from feedback_engine.r5.detector import DetectorConfig
from feedback_engine.r5.detector.core import ModelCache
from feedback_engine.r5.io import load_bundle

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "FULL_CODE" / "experiments" / "r5" / "audit"
TUNING_SEEDS = list(range(1, 37))
FRESH_SEEDS = list(range(3001, 3037))
HOLDOUT_FRAC = 0.3


def candidates() -> dict[str, DetectorConfig]:
    cur = replace(DetectorConfig(), min_score=0.0)  # the setting before this audit
    return {"current": cur, "min_score_4": replace(cur, min_score=4.0), "min_score_5": replace(cur, min_score=5.0)}


def summary(df: pd.DataFrame) -> dict:
    return {
        c: {
            "mean_incident_score": round(float(x["incident_score"].mean()), 4),
            "mean_lead_weeks": round(float(x["lead_weeks"].mean()), 3),
            "detected": int(x["detect_week"].notna().sum()),
            "n": len(x),
            "flags_emitted": int(x["flags_emitted"].sum()),
            "weeks_run": int(x["weeks_run"].sum()),
            "flags_per_week": round(float(x["flags_emitted"].sum() / x["weeks_run"].sum()), 3),
            "other_flags_per_week": round(float(x["flags_not_on_incident"].sum() / x["weeks_run"].sum()), 3),
            "with_decoy": round(float(x.loc[x["decoy"], "incident_score"].mean()), 4),
            "decoy_flags_mean": round(float(x.loc[x["decoy"], "decoy_flags"].mean()), 3),
        }
        for c, x in df.groupby("config")
    }


def run(seeds, cfgs, label) -> pd.DataFrame:
    bundle = load_bundle(ROOT / "data" / "feedback.csv")
    cache = ModelCache()
    organic = organic_context(bundle, cache)
    rows, t0 = [], time.time()
    for i, sc in enumerate(make_scenarios(bundle, seeds, organic)):
        rows += evaluate(bundle, sc, cfgs, organic, cache, HOLDOUT_FRAC)
        print(f"[{label}] {i + 1}/{len(seeds)} {sc.name} {sc.kind} {time.time() - t0:.0f}s", flush=True)
    return pd.DataFrame(rows)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["tune", "confirm"])
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    cfgs = candidates()
    if a.step == "tune":
        df = run(TUNING_SEEDS, cfgs, "tune")
        s = summary(df)
        cur = s["current"]
        passing = [
            c
            for c in s
            if c != "current"
            and s[c]["mean_incident_score"] >= cur["mean_incident_score"]
            and s[c]["flags_emitted"] < cur["flags_emitted"]
        ]
        best = max(passing, key=lambda c: (s[c]["mean_incident_score"], -s[c]["flags_emitted"])) if passing else None
        res = {
            "seeds": TUNING_SEEDS,
            "summary": s,
            "passing": passing,
            "to_confirm": best,
            "rows": df.to_dict("records"),
        }
        (OUT / "min_score_tuning.json").write_text(json.dumps(res, indent=2, default=str) + "\n")
        print(json.dumps(s, indent=1), "\nto confirm:", best)
        return 0
    if (OUT / "min_score_confirm.json").exists():
        print("min_score_confirm.json exists: the fresh seeds are scored once only", file=sys.stderr)
        return 1
    tuned = json.loads((OUT / "min_score_tuning.json").read_text())
    if not tuned["to_confirm"]:
        print("no candidate passed on the tuning seeds: nothing to confirm; min_score stays 0.0", file=sys.stderr)
        return 1
    name = tuned["to_confirm"]
    df = run(FRESH_SEEDS, {"current": cfgs["current"], name: cfgs[name]}, "confirm")
    s = summary(df)
    adopt = s[name]["mean_incident_score"] >= s["current"]["mean_incident_score"]
    res = {"seeds": FRESH_SEEDS, "candidate": name, "summary": s, "adopt": adopt, "rows": df.to_dict("records")}
    (OUT / "min_score_confirm.json").write_text(json.dumps(res, indent=2, default=str) + "\n")
    print(json.dumps(s, indent=1), "\nadopt:", adopt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
