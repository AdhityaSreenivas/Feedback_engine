#!/usr/bin/env python
"""Master audit (2026-12-18): report-only re-measurements. Nothing is tuned and no committed result is rewritten.

    classifier  organiser baseline vs the selected classifier on the same chronological folds (dev A, dev B,
                locked), re-run through ``audit_final.classifier`` (which asserts the locked fold still equals
                the committed locked_fold.json), plus per-fold macro F1, weighted F1, actionable F1 and the
                rare / high-floor / critical breakdown.
    detector    the CURRENT detector settings, unchanged, on a brand-new seed set 5001-5036 never used before
                (tuning used 1-36; 1001-1036, 2001-2036, 3001-3036 and 4001-4036 are spent). Novel text
                (30% of incident text paraphrased from records whose labels are withheld). Detection rate, lead,
                decoy behaviour, runtime and peak memory. Synthetic incidents only: not hidden-incident
                performance.

Outputs go to FULL_CODE/experiments/r5/master_audit/ (new folder).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import resource
import sys
import time
from pathlib import Path

import pandas as pd

FULL_CODE = Path(__file__).resolve().parents[2]
ROOT = FULL_CODE.parent
OUT = FULL_CODE / "experiments" / "r5" / "master_audit"
NEW_SEEDS = list(range(5001, 5037))
SPENT = [range(1, 37), range(1001, 1037), range(2001, 2037), range(3001, 3037), range(4001, 4037)]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _peak_mb() -> float:
    r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(r / (1024 * 1024) if sys.platform == "darwin" else r / 1024, 1)


def classifier() -> dict:
    from feedback_engine.r5.io import load_bundle
    from feedback_engine.r5.taxonomy import Taxonomy

    af = _load("audit_final", FULL_CODE / "scripts" / "r5" / "audit_final.py")
    t0 = time.time()
    res = af.classifier()
    tax = Taxonomy.from_frame(load_bundle(ROOT / "data" / "feedback.csv").taxonomy)
    labels = pd.read_csv(ROOT / "data" / "feedback_labels_train.csv")
    counts = labels["issue_type_id"].str.strip().str.upper().value_counts()
    rare = sorted(t for t, n in counts.items() if n < 30)
    res["groups"] = {
        "rare_types_lt30_labels": rare,
        "high_floor_types": sorted(tax.high_floor_ids),
    }
    res["seconds"] = round(time.time() - t0, 1)
    res["peak_rss_mb"] = _peak_mb()
    return res


def detector() -> dict:
    from feedback_engine.r5.detector import DetectorConfig

    assert not any(s in r for s in NEW_SEEDS for r in SPENT), "seed set overlaps a spent set"
    pb = _load("phase3_bench", FULL_CODE / "scripts" / "r5" / "phase3_bench.py")
    cfg = DetectorConfig()  # the submitted settings, unchanged
    t0 = time.time()
    df = pb.run(NEW_SEEDS, {"current": cfg}, "master", holdout_frac=pb.HOLDOUT_FRAC)
    secs = time.time() - t0
    summ = pb._summary(df)["current"]
    detected = df["detect_week"].notna()
    summ.update(
        {
            "seeds": f"{NEW_SEEDS[0]}-{NEW_SEEDS[-1]}",
            "config": cfg.to_dict(),
            "detection_rate": round(float(detected.mean()), 4),
            "median_lead_weeks_when_detected": float(df.loc[detected, "lead_weeks"].median())
            if detected.any()
            else None,
            "detected_by_kind": {k: f"{int(v.notna().sum())}/{len(v)}" for k, v in df.groupby("kind")["detect_week"]},
            "seconds_total": round(secs, 1),
            "seconds_per_scenario": round(secs / len(NEW_SEEDS), 1),
            "peak_rss_mb": _peak_mb(),
            "note": "Synthetic injected incidents on a seed set never used before; report only, nothing tuned.",
        }
    )
    return {"summary": summ, "rows": df.to_dict("records")}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["classifier", "detector"])
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{a.step}.json"
    if a.step == "detector" and path.exists():
        print("detector.json exists: seeds 5001-5036 are scored once only", file=sys.stderr)
        return 1
    res = {"classifier": classifier, "detector": detector}[a.step]()
    path.write_text(json.dumps(res, indent=2, default=str) + "\n")
    print(json.dumps(res.get("summary", res), indent=1, default=str)[:5000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
