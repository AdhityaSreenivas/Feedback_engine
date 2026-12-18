"""Detector command: CLI = library, full-period file = week-by-week runs, offline, disguised rehearsal."""

from __future__ import annotations

import os
import subprocess
import sys
import time

import pandas as pd

from feedback_engine.r5.bench.inject import Scenario, inject
from feedback_engine.r5.detector import FLAG_COLS, run_period, run_week
from feedback_engine.r5.detector.core import ModelCache
from feedback_engine.r5.io import load_bundle
from feedback_engine.r5.submission import validate_detector_cmd

from .conftest import FULL_CODE_ROOT

REPO_ROOT = FULL_CODE_ROOT.parent
NO_NET = """
import socket
def _blocked(*a, **k):
    raise OSError("network disabled for the RT-05 offline test")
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


def _scored_mondays(calendar: pd.DataFrame) -> list[str]:
    return calendar.loc[calendar["labelled_period"] == "test", "week_start"].dt.strftime("%Y-%m-%d").tolist()


def _run_cli(feedback, as_of, out, tmp_path):
    cmd = (REPO_ROOT / "submission" / "detector_cmd.txt").read_text().strip()
    validate_detector_cmd(cmd)
    argv = cmd.format(feedback=str(feedback), asof=as_of, out=str(out)).split()
    argv[0] = sys.executable
    block = tmp_path / "nonet"
    block.mkdir(exist_ok=True)
    (block / "sitecustomize.py").write_text(NO_NET)
    env = {**os.environ, "PYTHONPATH": str(block)}
    t0 = time.time()
    proc = subprocess.run(argv, cwd=REPO_ROOT, env=env, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    return time.time() - t0


def test_cli_offline_equals_library_and_is_fast(r5_data_dir, tmp_path):
    bundle = load_bundle(r5_data_dir / "feedback.csv")
    as_of = _scored_mondays(bundle.calendar)[5]
    out = tmp_path / "week.csv"
    secs = _run_cli(r5_data_dir / "feedback.csv", as_of, out, tmp_path)
    assert secs < 600, "organiser hard limit is 10 minutes per week"
    lib = tmp_path / "lib.csv"
    run_week(bundle, as_of).flags[FLAG_COLS].to_csv(lib, index=False)
    assert out.read_bytes() == lib.read_bytes()


def test_submitted_flags_file_equals_week_by_week_runs(r5_data_dir, tmp_path):
    bundle = load_bundle(r5_data_dir / "feedback.csv")
    weeks = bundle.calendar.sort_values("week_index")["week_start"].dt.strftime("%Y-%m-%d").tolist()
    flags, _ = run_period(r5_data_dir / "feedback.csv", weeks)
    rebuilt = tmp_path / "flags.csv"
    flags[FLAG_COLS].to_csv(rebuilt, index=False)
    assert rebuilt.read_bytes() == (REPO_ROOT / "submission" / "R5_emerging_flags.csv").read_bytes()


def _normalise(flags: pd.DataFrame, fid=None, sid=None, shift=None) -> pd.DataFrame:
    f = flags.copy()
    if sid is not None:
        f["store_id"] = f["store_id"].map(sid)
    if fid is not None:
        f["evidence_feedback_ids"] = f["evidence_feedback_ids"].map(lambda v: ";".join(fid[x] for x in v.split(";")))
    if shift is not None:
        f["as_of_week_start"] = (pd.to_datetime(f["as_of_week_start"]) - shift).dt.strftime("%Y-%m-%d")
    f["evidence_feedback_ids"] = f["evidence_feedback_ids"].map(lambda v: ";".join(sorted(v.split(";"))))
    return f[FLAG_COLS].sort_values(["as_of_week_start", "store_id", "issue_type_id"]).reset_index(drop=True)


def test_disguised_rehearsal_gives_the_same_flags(r5_data_dir, disguised_copy):
    real = load_bundle(r5_data_dir / "feedback.csv")
    weeks = _scored_mondays(real.calendar)
    original, _ = run_period(r5_data_dir / "feedback.csv", weeks)
    dis_feedback = disguised_copy.data_dir / "feedback.csv"
    dis_weeks = [(pd.Timestamp(w) + disguised_copy.shift).strftime("%Y-%m-%d") for w in weeks]
    disguised, _ = run_period(dis_feedback, dis_weeks)
    assert len(original) == len(disguised) > 0
    got = _normalise(disguised, disguised_copy.feedback_id_unmap, disguised_copy.store_id_unmap, disguised_copy.shift)
    pd.testing.assert_frame_equal(_normalise(original), got)


def test_fresh_incident_is_detected_on_the_disguised_copy(disguised_copy):
    b = load_bundle(disguised_copy.data_dir / "feedback.csv")
    cal = b.calendar
    onset = int(cal.loc[cal["labelled_period"] == "test", "week_index"].min()) + 3
    # A store x type with no history: pick the smallest store and a type it has never had.
    store = b.stores.sort_values(["avg_weekly_footfall", "store_name"])["store_id"].iloc[0]
    lab = b.labels.merge(b.feedback[["feedback_id", "store_id"]], on="feedback_id")
    used = set(lab.loc[lab["store_id"] == store, "issue_type_id"])
    counts = lab["issue_type_id"].value_counts()
    from feedback_engine.r5.taxonomy import Taxonomy

    tax = Taxonomy.from_frame(b.taxonomy)
    itype = next(t for t in counts.index if t in tax.operational_ids and t not in used and counts[t] >= 30)
    sc = Scenario(
        name="REHEARSAL",
        kind="burst",
        issue_type=itype,
        stores=(store,),
        onset_week=onset,
        weekly_counts=((6, 6),),
        store_lags=(0,),
        seed=7,
    )
    inj = inject(b, sc, {})
    monday = cal.loc[cal["week_index"] == onset, "week_start"].iloc[0]
    flags = run_week(inj.bundle, monday, cache=ModelCache()).flags
    hit = flags[(flags["store_id"] == store) & (flags["issue_type_id"] == itype)]
    assert len(hit) == 1
    cited = hit["evidence_feedback_ids"].iloc[0].split(";")
    assert sum(x in inj.truth_types for x in cited) >= 2
