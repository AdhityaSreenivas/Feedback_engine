#!/usr/bin/env python
"""RT-05 weekly emerging-issue detector.

    python FULL_CODE/detect.py --feedback {feedback} --as-of {asof} --out {out}

Writes the flags for the week (Monday-Sunday) containing --as-of to --out. Uses only feedback rows created
up to that Sunday 23:59:59, reads every data file from the folder that contains --feedback, trains its own
classifier at run time from feedback_labels_train.csv in that folder, and needs no network. Its settings
(flag budget, evidence threshold and the rest) come from FULL_CODE/configs/r5/detector.json.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from feedback_engine.r5.detector import FLAG_COLS, run_week
from feedback_engine.r5.io import load_bundle
from feedback_engine.r5.settings import detector_settings


def main() -> int:
    ap = argparse.ArgumentParser(description="RT-05 weekly emerging-issue detector")
    ap.add_argument("--feedback", required=True, help="path to feedback.csv (the other data files must sit beside it)")
    ap.add_argument("--as-of", dest="as_of", required=True, help="YYYY-MM-DD, any day of the week to flag")
    ap.add_argument("--out", required=True, help="flags CSV to write")
    a = ap.parse_args()

    t0 = time.time()
    res = run_week(load_bundle(a.feedback), a.as_of, cfg=detector_settings())
    out = Path(a.out)
    if out.parent and not out.parent.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
    res.flags[FLAG_COLS].to_csv(out, index=False)
    print(
        f"as_of={a.as_of} flags={len(res.flags)} rows_used={res.n_rows_used} "
        f"training_labels={res.n_training_labels} seconds={time.time() - t0:.1f}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
