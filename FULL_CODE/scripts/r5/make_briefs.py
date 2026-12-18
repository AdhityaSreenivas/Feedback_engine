#!/usr/bin/env python
"""Write the five one-page regional brief PDFs for one week from the weekly view-model.

    .venv/bin/python FULL_CODE/scripts/r5/make_briefs.py --as-of 2026-09-21 --out FULL_CODE/outputs/r5/briefs

Uses data/ (or --data), submission/R5_predictions.csv and submission/R5_emerging_flags.csv.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "FULL_CODE" / "src"))

from feedback_engine.r5.io import load_bundle
from feedback_engine.r5.product.overview import period_records
from feedback_engine.r5.product.pdf import region_history, render_all
from feedback_engine.r5.product.view_model import build_week_view, precision_statement_from
from feedback_engine.r5.settings import product_settings


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--as-of", dest="as_of", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--data", default=str(ROOT / "data"))
    a = ap.parse_args()
    b = load_bundle(Path(a.data) / "feedback.csv")
    pred = pd.read_csv(ROOT / "submission" / "R5_predictions.csv", dtype=str)
    flags = pd.read_csv(ROOT / "submission" / "R5_emerging_flags.csv", dtype=str, keep_default_na=False)
    locked = ROOT / "FULL_CODE" / "experiments" / "r5" / "phase2" / "locked_fold.json"
    precision = precision_statement_from(json.loads(locked.read_text())) if locked.exists() else ""
    view = build_week_view(b, pred, flags, a.as_of, cfg=product_settings(), precision_statement=precision)
    history = region_history(period_records(b, pred), view.week_start)
    pages = render_all(view, a.out, history)
    for region, n in pages.items():
        print(f"{region}: {n} page(s)")
    return 0 if all(n == 1 for n in pages.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
