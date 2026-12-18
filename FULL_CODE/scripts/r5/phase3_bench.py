#!/usr/bin/env python
"""Phase 3 injection bench: tune on tuning seeds, then report held-out seeds once.

    python FULL_CODE/scripts/r5/phase3_bench.py tune      # grid on tuning seeds -> tuning.json
    python FULL_CODE/scripts/r5/phase3_bench.py heldout   # default + selected on held-out seeds -> heldout.json

Seeds: tuning 1..36, held-out 1001..1036 (each set covers every scenario kind six times). The public
example incident is never used here.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import replace
from pathlib import Path

import pandas as pd

from feedback_engine.r5.bench.run import evaluate, grid, make_scenarios, organic_context
from feedback_engine.r5.detector import DetectorConfig
from feedback_engine.r5.detector.core import ModelCache
from feedback_engine.r5.io import load_bundle

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "FULL_CODE" / "experiments" / "r5" / "phase3"
TUNING_SEEDS = list(range(1, 37))
HELDOUT_SEEDS = list(range(1001, 1037))  # spent (scored once in Phase 3)
HELDOUT_V2_SEEDS = list(range(2001, 2037))  # fresh set for the Phase 3.1 novel-text bench
HOLDOUT_FRAC = 0.3  # v2: incidents are paraphrased from labelled records whose labels are withheld


def _summary(df: pd.DataFrame) -> dict:
    g = df.groupby("config")
    s = {
        c: {
            "mean_incident_score": round(float(x["incident_score"].mean()), 4),
            "mean_lead_weeks": round(float(x["lead_weeks"].mean()), 3),
            "detected": int(x["detect_week"].notna().sum()),
            "n": len(x),
            "by_kind": {k: round(float(v), 4) for k, v in x.groupby("kind")["incident_score"].mean().items()},
            "with_decoy": round(float(x.loc[x["decoy"], "incident_score"].mean()), 4),
            "decoy_flags_mean": round(float(x.loc[x["decoy"], "decoy_flags"].mean()), 3),
        }
        for c, x in g
    }
    return s


def run(seeds, cfgs, label, holdout_frac: float = 0.0):
    bundle = load_bundle(ROOT / "data" / "feedback.csv")
    cache = ModelCache()
    organic = organic_context(bundle, cache)
    rows = []
    t0 = time.time()
    for i, sc in enumerate(make_scenarios(bundle, seeds, organic)):
        rows += evaluate(bundle, sc, cfgs, organic, cache, holdout_frac)
        print(f"[{label}] {i + 1}/{len(seeds)} {sc.name} {sc.kind} {time.time() - t0:.0f}s", flush=True)
    return pd.DataFrame(rows)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["tune", "heldout", "tune2", "heldout2"])
    ap.add_argument("--seeds", type=int, default=None, help="use only the first N seeds (smoke test; writes nothing)")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    # Pinned to the Phase 3 setting (min_score 0.0) so a re-run reproduces the committed results.
    base = replace(DetectorConfig(), min_score=0.0)
    if a.step in ("tune2", "heldout2"):
        return v2(a.step, a.seeds)
    if a.step == "tune":
        cfgs = grid(base)
        df = run(TUNING_SEEDS[: a.seeds], cfgs, "tune")
        summ = _summary(df)
        base_score = summ["default"]["mean_incident_score"]
        winners = sorted(
            (c for c in summ if c != "default" and summ[c]["mean_incident_score"] > base_score),
            key=lambda c: summ[c]["mean_incident_score"],
        )  # ascending: higher mean applied last wins
        best = max(winners, key=lambda c: summ[c]["mean_incident_score"]) if winners else "default"
        combo_note = "fewer than two winners: no combination tried"
        if len(winners) >= 2:
            changes = {}
            for c in winners:
                changes.update({k: v for k, v in cfgs[c].to_dict().items() if v != base.to_dict()[k]})
            combo_name = "combined[" + "+".join(f"{k}={v}" for k, v in sorted(changes.items())) + "]"
            cfgs[combo_name] = replace(base, **changes)
            df = pd.concat(
                [df, run(TUNING_SEEDS[: a.seeds], {combo_name: cfgs[combo_name]}, "tune-combo")], ignore_index=True
            )
            summ = _summary(df)
            if summ[combo_name]["mean_incident_score"] > summ[best]["mean_incident_score"]:
                best, combo_note = combo_name, "combination beat the best single winner"
            else:
                combo_note = "combination did not beat the best single winner"
        result = {
            "seeds": TUNING_SEEDS[: a.seeds],
            "summary": summ,
            "selected": best,
            "winners": winners,
            "combination": combo_note,
            "selected_config": cfgs[best].to_dict(),
            "rows": df.to_dict("records"),
        }
        if a.seeds is None:
            (OUT / "tuning.json").write_text(json.dumps(result, indent=2, default=str) + "\n")
        print(json.dumps({k: v["mean_incident_score"] for k, v in summ.items()}, indent=1), "\nselected:", best)
    else:
        if (OUT / "heldout.json").exists() and a.seeds is None:
            print("heldout.json exists: the held-out seeds are scored once only", file=sys.stderr)
            return 1
        tuned = json.loads((OUT / "tuning.json").read_text())
        cfgs = {"default": base, "selected": DetectorConfig(**tuned["selected_config"])}
        df = run(HELDOUT_SEEDS[: a.seeds], cfgs, "heldout")
        summ = _summary(df)
        result = {
            "seeds": HELDOUT_SEEDS[: a.seeds],
            "selected_name": tuned["selected"],
            "summary": summ,
            "rows": df.to_dict("records"),
        }
        if a.seeds is None:
            (OUT / "heldout.json").write_text(json.dumps(result, indent=2, default=str) + "\n")
        print(json.dumps(summ, indent=1))
    return 0


def v2_candidates() -> dict:
    """Phase 3.1 candidates, declared before any v2 run: the current settings, the calibration-justified
    evidence threshold (out-of-fold precision is 0.98 for confidences 0.5-0.7), a safety-priority boost for
    high-floor taxonomy types, and both."""
    # "current" is pinned to the Phase 3 setting this experiment started from (evidence 0.7), so a re-run
    # reproduces the committed result after the default changed to the adopted 0.5.
    cur = replace(DetectorConfig(), evidence_min_confidence=0.7, safety_boost=0.0, min_score=0.0)
    return {
        "current": cur,
        "evidence_0.5": replace(cur, evidence_min_confidence=0.5),
        "safety_boost_0.25": replace(cur, safety_boost=0.25),
        "evidence_0.5+safety_boost_0.25": replace(cur, evidence_min_confidence=0.5, safety_boost=0.25),
    }


def v2(step: str, n: int | None) -> int:
    cfgs = v2_candidates()
    if step == "tune2":
        df = run(TUNING_SEEDS[:n], cfgs, "tune2", HOLDOUT_FRAC)
        summ = _summary(df)
        best = max(summ, key=lambda c: (summ[c]["mean_incident_score"], c == "current"))
        result = {
            "bench": f"novel texts, holdout_frac={HOLDOUT_FRAC}",
            "seeds": TUNING_SEEDS[:n],
            "summary": summ,
            "selected": best,
            "selected_config": cfgs[best].to_dict(),
            "rows": df.to_dict("records"),
        }
        if n is None:
            (OUT / "tuning_v2.json").write_text(json.dumps(result, indent=2, default=str) + "\n")
        print(json.dumps({k: v["mean_incident_score"] for k, v in summ.items()}, indent=1), "\nselected:", best)
        return 0
    if (OUT / "heldout_v2.json").exists() and n is None:
        print("heldout_v2.json exists: the v2 held-out seeds are scored once only", file=sys.stderr)
        return 1
    tuned = json.loads((OUT / "tuning_v2.json").read_text())
    df = run(HELDOUT_V2_SEEDS[:n], cfgs, "heldout2", HOLDOUT_FRAC)
    summ = _summary(df)
    sel, cur = summ[tuned["selected"]], summ["current"]
    adopt = (
        tuned["selected"] != "current"
        and sel["mean_incident_score"] > cur["mean_incident_score"]
        and sel["with_decoy"] >= cur["with_decoy"]
        and sel["decoy_flags_mean"] <= cur["decoy_flags_mean"]
    )
    result = {
        "bench": f"novel texts, holdout_frac={HOLDOUT_FRAC}",
        "seeds": HELDOUT_V2_SEEDS[:n],
        "selected_on_tuning": tuned["selected"],
        "adopt": adopt,
        "rule": (
            "adopt only if the tuning-selected candidate beats current on mean "
            "incident score, without a lower decoy-scenario score or more decoy flags"
        ),
        "summary": summ,
        "rows": df.to_dict("records"),
    }
    if n is None:
        (OUT / "heldout_v2.json").write_text(json.dumps(result, indent=2, default=str) + "\n")
    print(json.dumps(summ, indent=1), "\nadopt:", adopt)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
