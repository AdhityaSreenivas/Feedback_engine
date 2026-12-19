#!/usr/bin/env python
"""Rehearse the organisers' check on a built zip, offline, outside the repository.

    python FULL_CODE/scripts/r5/rehearse_zip.py dist/ZE26R13_RT05.zip --data data

1. Unzips into a new temporary folder and copies the pack's CSVs into its data/ folder.
2. Checks the top level holds only README.md, submission/, FULL_CODE/ and .gitignore.
3. Runs the one line in the zip's submission/detector_cmd.txt from the unzipped top folder, for every week of
   week_calendar.csv, with the network blocked and the import path pointing only at the unzipped code.
4. Checks the rebuilt flags equal the zip's submission/R5_emerging_flags.csv.
5. Retrains the classifier from the unzipped code (network blocked) and checks the rebuilt predictions equal
   the zip's submission/R5_predictions.csv byte for byte; records the detector command file's SHA-256.
6. Runs the zip's untouched evaluate.py on the zip's predictions and the rebuilt flags.
Writes a JSON report next to the zip.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import pandas as pd

NO_NET = """
import socket
def _blocked(*a, **k):
    raise OSError("network disabled for the RT-05 zip rehearsal")
class _NoNetSocket(socket.socket):
    def connect(self, *a, **k):
        _blocked()
    def connect_ex(self, *a, **k):
        _blocked()
    def sendto(self, *a, **k):
        _blocked()
socket.socket = _NoNetSocket
socket.create_connection = _blocked
socket.getaddrinfo = _blocked
"""
ALLOWED_TOP = {"README.md", "submission", "FULL_CODE", ".gitignore"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("zip")
    ap.add_argument("--data", required=True, help="folder with the pack CSVs (feedback.csv and the rest)")
    ap.add_argument("--weeks", default="all", help="'all' (every calendar week) or 'scored' (the 13 test weeks)")
    a = ap.parse_args()
    zpath, data = Path(a.zip).resolve(), Path(a.data).resolve()
    report: dict = {"zip": zpath.name, "sha256": hashlib.sha256(zpath.read_bytes()).hexdigest()}

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "unzipped"
        with zipfile.ZipFile(zpath) as z:
            top = {n.split("/")[0] for n in z.namelist()}
            z.extractall(root)
        report["top_level"] = sorted(top)
        assert top <= ALLOWED_TOP and {"README.md", "submission", "FULL_CODE"} <= top, f"top level: {top}"
        (root / "data").mkdir()
        for f in data.glob("*.csv"):
            shutil.copy2(f, root / "data" / f.name)
        block = Path(tmp) / "nonet"
        block.mkdir()
        (block / "sitecustomize.py").write_text(NO_NET)
        env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
        env["PYTHONPATH"] = str(block)

        template = (root / "submission" / "detector_cmd.txt").read_text(encoding="utf-8").strip()
        report["detector_cmd"] = template
        cal = pd.read_csv(root / "data" / "week_calendar.csv", dtype=str)
        cal = cal.sort_values("week_index", key=lambda s: s.astype(int))
        if a.weeks == "scored":
            cal = cal[cal["labelled_period"] == "test"]
        # The detector must import the unzipped code, never the copy installed in this interpreter's environment.
        probe = subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys; sys.path.insert(0, 'FULL_CODE/src'); "
                "import feedback_engine; print(feedback_engine.__file__)",
            ],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        report["imported_from_zip"] = Path(probe.stdout.strip()).resolve().is_relative_to(root.resolve())
        assert report["imported_from_zip"], probe.stdout
        frames, weeks = [], []
        outdir = Path(tmp) / "flags"
        outdir.mkdir()
        for wk in cal["week_start"]:
            out = outdir / f"{wk}.csv"
            argv = shlex.split(template.format(feedback="data/feedback.csv", asof=wk, out=str(out)))
            argv[0] = sys.executable
            t0 = time.time()
            proc = subprocess.run(argv, cwd=root, env=env, capture_output=True, text=True)
            secs = round(time.time() - t0, 1)
            if proc.returncode != 0:
                sys.stderr.write(proc.stderr)
                return proc.returncode
            df = pd.read_csv(out, dtype=str, keep_default_na=False)
            frames.append(df)
            weeks.append({"as_of": wk, "flags": len(df), "seconds_wall": secs})
            print(f"{wk}: {len(df)} flags, {secs}s", flush=True)
        rebuilt = pd.concat(frames, ignore_index=True)
        rebuilt_path = Path(tmp) / "R5_emerging_flags_rebuilt.csv"
        rebuilt.to_csv(rebuilt_path, index=False)
        submitted = pd.read_csv(root / "submission" / "R5_emerging_flags.csv", dtype=str, keep_default_na=False)
        if a.weeks == "scored":
            submitted = submitted[submitted["as_of_week_start"].isin(set(cal["week_start"]))].reset_index(drop=True)
        report["weeks"] = weeks
        report["max_seconds"] = max(w["seconds_wall"] for w in weeks)
        report["rebuilt_flags"] = len(rebuilt)
        report["rebuilt_equals_submitted"] = bool(rebuilt.reset_index(drop=True).equals(submitted))

        # Rebuild the predictions file from the unzipped code alone.
        pred_dir = Path(tmp) / "pred"
        penv = dict(env, PYTHONPATH=os.pathsep.join([str(block), str(root / "FULL_CODE" / "src")]))
        t0 = time.time()
        pr = subprocess.run(
            [
                sys.executable,
                "FULL_CODE/scripts/r5/phase2_classifier.py",
                "final",
                "--feedback",
                "data/feedback.csv",
                "--submission-dir",
                str(pred_dir),
            ],
            cwd=root,
            env=penv,
            capture_output=True,
            text=True,
        )
        report["predictions_rebuild_exit_code"] = pr.returncode
        report["predictions_rebuild_seconds"] = round(time.time() - t0, 1)
        if pr.returncode != 0:
            report["predictions_rebuild_stderr"] = pr.stderr[-2000:]
        rebuilt_pred = pred_dir / "R5_predictions.csv"
        sub_pred = root / "submission" / "R5_predictions.csv"
        report["rebuilt_predictions_equal_submitted"] = bool(
            rebuilt_pred.exists() and rebuilt_pred.read_bytes() == sub_pred.read_bytes()
        )
        report["sha256"] = {
            "zip": report["sha256"],
            "R5_predictions.csv": hashlib.sha256(sub_pred.read_bytes()).hexdigest(),
            "R5_emerging_flags.csv": hashlib.sha256(
                (root / "submission" / "R5_emerging_flags.csv").read_bytes()
            ).hexdigest(),
            "detector_cmd.txt": hashlib.sha256((root / "submission" / "detector_cmd.txt").read_bytes()).hexdigest(),
        }

        score = Path(tmp) / "score.json"
        ev = subprocess.run(
            [
                sys.executable,
                "FULL_CODE/reference/r5_pack/evaluate.py",
                "--submission",
                "submission/R5_predictions.csv",
                "--truth",
                "data/feedback_labels_train.csv",
                "--flags",
                str(rebuilt_path),
                "--incidents",
                "data/emerging_incidents_train.csv",
                "--feedback",
                "data/feedback.csv",
                "--stores",
                "data/store_master.csv",
                "--out",
                str(score),
            ],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
        )
        report["evaluator_exit_code"] = ev.returncode
        if ev.returncode == 0:
            s = json.loads(score.read_text())
            report["evaluator"] = {
                k: s.get(k)
                for k in (
                    "primary_score",
                    "classification_score",
                    "lead_score",
                    "n_flags",
                    "n_flags_valid",
                    "n_flags_rejected",
                    "avg_flags_per_week",
                    "flood_factor",
                )
            }
        else:
            report["evaluator_stderr"] = ev.stderr[-2000:]
    out = zpath.with_suffix(".rehearsal.json")
    out.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({k: v for k, v in report.items() if k != "weeks"}, indent=2))
    ok = (
        report["rebuilt_equals_submitted"]
        and report["rebuilt_predictions_equal_submitted"]
        and report["evaluator_exit_code"] == 0
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
