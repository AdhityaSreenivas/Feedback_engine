"""Isolated workspaces for custom datasets, stored apart from every official file.

Layout (root = ``$R5_WORKSPACE_DIR`` or ``<repo>/.r5_workspace``, which is git-ignored)::

    datasets/<dataset_id>/
        meta.json          name, created, source, borrowed reference files, column mappings
        upload/            the uploaded files, byte for byte as received
        data/              the bundle the lab runs on (uploaded or mapped copies, plus any borrowed files)
        validation.json    the latest validation report
        runs/<run_id>/     config.json, metrics.json, predictions.csv
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parents[5]
DEFAULT_ROOT = REPO / ".r5_workspace"


def workspace_root() -> Path:
    """Root folder for custom datasets and the review database."""
    return Path(os.environ.get("R5_WORKSPACE_DIR", DEFAULT_ROOT))


def _slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return (s or "dataset")[:40]


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


@dataclass
class Workspace:
    """One custom dataset's folder."""

    path: Path

    @property
    def id(self) -> str:
        return self.path.name

    @property
    def upload_dir(self) -> Path:
        return self.path / "upload"

    @property
    def data_dir(self) -> Path:
        return self.path / "data"

    @property
    def runs_dir(self) -> Path:
        return self.path / "runs"

    def meta(self) -> dict:
        p = self.path / "meta.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}

    def update_meta(self, **changes) -> dict:
        m = {**self.meta(), **changes}
        (self.path / "meta.json").write_text(json.dumps(m, indent=2, default=str) + "\n", encoding="utf-8")
        return m

    def save_validation(self, report: dict) -> None:
        (self.path / "validation.json").write_text(json.dumps(report, indent=2, default=str) + "\n", "utf-8")
        self.update_meta(validation_status=report.get("overall"), validated_at=_now())

    def validation(self) -> dict:
        p = self.path / "validation.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}

    def size_bytes(self) -> int:
        return sum(f.stat().st_size for f in self.upload_dir.glob("*") if f.is_file())

    def files(self) -> list[str]:
        return sorted(f.name for f in self.data_dir.glob("*.csv"))

    def new_run_dir(self, mode: str) -> Path:
        run_id = time.strftime("%Y%m%d-%H%M%S") + f"-{mode}-{uuid.uuid4().hex[:4]}"
        d = self.runs_dir / run_id
        d.mkdir(parents=True)
        return d

    def runs(self) -> list[dict]:
        out = []
        for d in sorted(self.runs_dir.glob("*"), reverse=True):
            mp = d / "metrics.json"
            if mp.exists():
                m = json.loads(mp.read_text(encoding="utf-8"))
                out.append({"run_id": d.name, "path": str(d), **m.get("summary", {})})
        return out

    def run(self, run_id: str) -> dict:
        d = self.runs_dir / run_id
        return {
            "config": json.loads((d / "config.json").read_text(encoding="utf-8")),
            "metrics": json.loads((d / "metrics.json").read_text(encoding="utf-8")),
            "predictions_path": d / "predictions.csv",
        }


def create_workspace(name: str, source: str = "upload", root: Path | None = None) -> Workspace:
    """A new empty workspace with a unique id derived from ``name``."""
    root = root or workspace_root()
    ds = root / "datasets"
    ds.mkdir(parents=True, exist_ok=True)
    wid = f"{_slug(name)}-{uuid.uuid4().hex[:6]}"
    ws = Workspace(ds / wid)
    for d in (ws.upload_dir, ws.data_dir, ws.runs_dir):
        d.mkdir(parents=True)
    ws.update_meta(name=name, created=_now(), source=source, borrowed_reference_files=[], column_mappings=[])
    return ws


def list_workspaces(root: Path | None = None) -> list[Workspace]:
    """All workspaces, newest first."""
    root = root or workspace_root()
    ds = root / "datasets"
    if not ds.exists():
        return []
    items = [Workspace(p) for p in ds.iterdir() if (p / "meta.json").exists()]
    return sorted(items, key=lambda w: w.meta().get("created", ""), reverse=True)


def workspace_table(items: list[Workspace]) -> pd.DataFrame:
    """One row per workspace: name, created, size, validation status, number of runs."""
    rows = []
    for w in items:
        m = w.meta()
        rows.append(
            {
                "dataset": m.get("name"),
                "id": w.id,
                "created": m.get("created"),
                "source": m.get("source"),
                "files": ", ".join(w.files()),
                "size (KB)": round(w.size_bytes() / 1024, 1),
                "validation": m.get("validation_status", "not run"),
                "runs": len(w.runs()),
            }
        )
    return pd.DataFrame(rows)


def stage_uploads(ws: Workspace) -> list[str]:
    """Copy every uploaded file unchanged into the run folder ``data/`` (mapped copies are written separately)."""
    out = []
    for f in sorted(ws.upload_dir.glob("*.csv")):
        shutil.copyfile(f, ws.data_dir / f.name)
        out.append(f.name)
    return out


def borrow_reference_files(ws: Workspace, official_dir: Path, names: list[str]) -> list[str]:
    """Copy official reference files the upload lacks into ``data/``; recorded in meta, never hidden."""
    done = []
    for n in names:
        src = official_dir / n
        if src.is_file() and not (ws.data_dir / n).exists():
            shutil.copyfile(src, ws.data_dir / n)
            done.append(n)
    m = ws.meta()
    ws.update_meta(borrowed_reference_files=sorted(set(m.get("borrowed_reference_files", [])) | set(done)))
    return done


def delete_workspace(ws: Workspace, root: Path | None = None) -> None:
    """Remove a workspace folder (only folders under the workspace root are ever removed)."""
    root = (root or workspace_root()).resolve()
    target = ws.path.resolve()
    if root not in target.parents:
        raise ValueError(f"Refusing to delete {target}: not inside {root}")
    shutil.rmtree(target)
