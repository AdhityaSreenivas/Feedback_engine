"""One-command check of the RT-05 submission: prints PASS or FAIL per line, exits non-zero on any FAIL.

    python FULL_CODE/scripts/r5/verify_all.py --data data          (from the repository root, about 2 minutes)

Checks, in order: the three submission files (schema, one prediction per feedback record), the evidence rule and
the 3-flags-a-week cap, the untouched organiser evaluator, the locked-fold reproduction (re-run in memory, compared
with the saved result), the detector command for three weeks compared with the submitted flags, and a Sunday cut-off
check (adding records dated after that Sunday must not change the week's flags). Nothing is written to the
repository; temporary files go to a temporary folder.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
FULL_CODE = ROOT / "FULL_CODE"
sys.path.insert(0, str(FULL_CODE / "src"))

from feedback_engine.r5.experiment import locked_fold, prepare, run_fold
from feedback_engine.r5.heads import HeadConfig
from feedback_engine.r5.io import load_bundle
from feedback_engine.r5.submission import (
    check_flag_evidence,
    validate_detector_cmd,
    validate_flags,
    validate_predictions,
)

SUB = ROOT / "submission"
RESULTS: list[bool] = []


def report(ok: bool, name: str, detail: str) -> None:
    RESULTS.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}: {detail}", flush=True)


def run_detector(feedback: Path, week: str, out: Path) -> pd.DataFrame:
    cmd = [
        sys.executable,
        str(FULL_CODE / "detect.py"),
        "--feedback",
        str(feedback),
        "--as-of",
        week,
        "--out",
        str(out),
    ]
    subprocess.run(cmd, check=True, capture_output=True, cwd=ROOT)
    return pd.read_csv(out, dtype=str)


def same_flags(a: pd.DataFrame, b: pd.DataFrame) -> bool:
    cols = ["as_of_week_start", "store_id", "issue_type_id", "evidence_feedback_ids"]
    norm = [x[cols].fillna("").sort_values(cols[:3]).reset_index(drop=True) for x in (a, b)]
    return norm[0].equals(norm[1])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=ROOT / "data", help="folder with the organiser CSVs")
    data = ap.parse_args().data.resolve()
    b = load_bundle(data / "feedback.csv")
    issue_ids = b.taxonomy["issue_type_id"].str.strip().str.upper()

    pred = validate_predictions(SUB / "R5_predictions.csv", b.feedback["feedback_id"], issue_ids)
    report(len(pred) == len(b.feedback), "predictions", f"{len(pred)} rows for {len(b.feedback)} feedback records")
    flags = validate_flags(SUB / "R5_emerging_flags.csv", b.calendar, b.stores, issue_ids)
    cmd = validate_detector_cmd((SUB / "detector_cmd.txt").read_text())
    report(True, "submission files", f"schemas valid; {len(flags)} flags; detector_cmd.txt runs {cmd.strip()}")

    ev = check_flag_evidence(flags, pred, b)
    report(bool(ev.valid.all()), "evidence rule", f"{int(ev.valid.sum())} of {len(flags)} flags pass checks a-d")
    per_week = flags.groupby("as_of_week_start").size()
    report(int(per_week.max()) <= 3, "flag cap", f"at most {int(per_week.max())} flags a week (limit 3)")

    ev_cmd = [
        sys.executable, str(FULL_CODE / "reference" / "r5_pack" / "evaluate.py"),
        "--submission", str(SUB / "R5_predictions.csv"), "--truth", str(data / "feedback_labels_train.csv"),
        "--flags", str(SUB / "R5_emerging_flags.csv"), "--incidents", str(data / "emerging_incidents_train.csv"),
        "--feedback", str(data / "feedback.csv"), "--stores", str(data / "store_master.csv"),
    ]  # fmt: skip
    with tempfile.TemporaryDirectory() as work:  # the evaluator writes score.json into its working folder
        res = subprocess.run(ev_cmd, capture_output=True, text=True, cwd=work)
    line = next((x for x in res.stdout.splitlines() if "primary" in x.lower()), res.stdout.strip()[-120:])
    report(res.returncode == 0, "organiser evaluate.py (public labels, in-sample)", line.strip())

    saved = json.loads((FULL_CODE / "experiments" / "r5" / "phase2" / "locked_fold.json").read_text())
    fb, lab = prepare(b)
    r = run_fold(b, fb, lab, HeadConfig(**saved["config"]), locked_fold(b))
    got, want = r["official"]["classification_score"], saved["result"]["official"]["classification_score"]
    report(abs(got - want) < 1e-6, "locked fold reproduced", f"classification {got:.4f} (saved {want:.4f})")

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        weeks = sorted(flags["as_of_week_start"].unique())
        pick = [weeks[0], weeks[len(weeks) // 2], weeks[-1]]
        submitted = pd.read_csv(SUB / "R5_emerging_flags.csv", dtype=str)
        ok = all(
            same_flags(run_detector(data / "feedback.csv", w, tmp / f"{w}.csv"),
                       submitted[submitted["as_of_week_start"] == w])
            for w in pick
        )  # fmt: skip
        report(ok, "detector command reproduces flags", f"weeks {', '.join(pick)} match the submitted file")

        # Sunday cut-off: copy the data, add records dated after the Sunday of the week, re-run: flags must not move.
        w = pick[1]
        cut = tmp / "future"
        cut.mkdir()
        for f in data.glob("*.csv"):
            (cut / f.name).write_bytes(f.read_bytes())
        raw = pd.read_csv(data / "feedback.csv", dtype=str)
        later = raw[pd.to_datetime(raw["created_at"]) >= pd.Timestamp(w) + pd.Timedelta(days=7)]
        noise = later.head(500).copy()
        noise["feedback_id"] = noise["feedback_id"] + "-FUTURE"
        pd.concat([raw, noise]).to_csv(cut / "feedback.csv", index=False)
        a = run_detector(data / "feedback.csv", w, tmp / "a.csv")
        c = run_detector(cut / "feedback.csv", w, tmp / "c.csv")
        report(
            same_flags(a, c), "Sunday cut-off", f"week {w}: {len(noise)} records after Sunday added, flags unchanged"
        )

    print(f"\n{sum(RESULTS)} of {len(RESULTS)} checks passed")
    return 0 if all(RESULTS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
