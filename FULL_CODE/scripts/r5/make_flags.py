#!/usr/bin/env python
"""Build submission/R5_emerging_flags.csv by running the detector command once per calendar week.

Runs the exact command in submission/detector_cmd.txt (as the organisers would), from the repository
root, for every week in week_calendar.csv, then concatenates the weekly outputs. Writes a per-week runtime
log to FULL_CODE/experiments/r5/phase3/cli_run_log.json.
"""

from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[3]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--feedback", default=str(ROOT / "data" / "feedback.csv"))
    ap.add_argument("--out", default=str(ROOT / "submission" / "R5_emerging_flags.csv"))
    ap.add_argument("--log", default=str(ROOT / "FULL_CODE" / "experiments" / "r5" / "phase3" / "cli_run_log.json"))
    a = ap.parse_args()

    template = (ROOT / "submission" / "detector_cmd.txt").read_text(encoding="utf-8").strip()
    cal = pd.read_csv(Path(a.feedback).parent / "week_calendar.csv", dtype=str)
    frames, log = [], []
    with tempfile.TemporaryDirectory() as tmp:
        for wk in cal.sort_values("week_index", key=lambda s: s.astype(int))["week_start"]:
            out = Path(tmp) / f"{wk}.csv"
            cmd = template.format(feedback=a.feedback, asof=wk, out=str(out))
            argv = shlex.split(cmd)
            argv[0] = sys.executable  # "python" -> this interpreter
            t0 = time.time()
            proc = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True)
            secs = round(time.time() - t0, 1)
            if proc.returncode != 0:
                sys.stderr.write(proc.stderr)
                return proc.returncode
            df = pd.read_csv(out, dtype=str, keep_default_na=False)
            frames.append(df)
            log.append({"as_of": wk, "flags": len(df), "seconds_wall": secs, "detector_stderr": proc.stderr.strip()})
            print(f"{wk}: {len(df)} flags, {secs}s", flush=True)
    flags = pd.concat(frames, ignore_index=True)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    flags.to_csv(a.out, index=False)
    Path(a.log).parent.mkdir(parents=True, exist_ok=True)
    Path(a.log).write_text(json.dumps({"command": template, "weeks": log,
                                       "max_seconds": max(x["seconds_wall"] for x in log)}, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {a.out} ({len(flags)} flags)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
