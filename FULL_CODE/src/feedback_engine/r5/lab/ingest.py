"""Safe intake of custom dataset files: CSV uploads, ZIP bundles, templates and column mapping.

Safety rules:

* Only the six known file names are accepted (after sanitising); anything else is reported and skipped.
* ZIP members are never extracted by their own path: each accepted member is read into memory and written to
  ``dest / <known file name>``, so absolute paths, ``..`` segments and symlinks cannot escape the workspace.
* Size limits per file, per archive, for the total expanded size, for the member count and for the
  compression ratio (zip-bomb guard), all from :class:`~feedback_engine.r5.lab.config.LabConfig`.
* Uploaded bytes are stored unchanged. Column mapping writes a *separate* mapped copy and records the mapping.
"""

from __future__ import annotations

import io
import json
import re
import stat
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

import pandas as pd

from ..io import (
    CALENDAR_COLUMNS,
    CALENDAR_FILE,
    FEEDBACK_COLUMNS,
    LABEL_COLUMNS,
    LABELS_FILE,
    STORE_COLUMNS,
    STORES_FILE,
    TAXONOMY_COLUMNS,
    TAXONOMY_FILE,
)
from .config import LabConfig

FEEDBACK_FILE = "feedback.csv"
KNOWN_FILES: dict[str, tuple[str, ...]] = {
    FEEDBACK_FILE: FEEDBACK_COLUMNS,
    LABELS_FILE: LABEL_COLUMNS,
    STORES_FILE: STORE_COLUMNS,
    TAXONOMY_FILE: TAXONOMY_COLUMNS,
    CALENDAR_FILE: CALENDAR_COLUMNS,
}
REFERENCE_FILES = (STORES_FILE, TAXONOMY_FILE, CALENDAR_FILE)

TEMPLATES_PATH = Path(__file__).resolve().parents[4] / "configs" / "r5" / "lab_templates.json"


class IngestError(ValueError):
    """Raised when an upload is refused (unsafe, too large or not a known file)."""


@dataclass
class IngestResult:
    """What an upload produced: files written, members skipped and why."""

    written: list[str] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)


def sanitize_filename(name: str) -> str:
    """Base name only, lower-cased, restricted to ``[a-z0-9._-]``; raises if nothing safe is left."""
    base = PurePosixPath(str(name).replace("\\", "/")).name.strip().lower()
    base = re.sub(r"[^a-z0-9._-]", "_", base)
    base = base.lstrip(".")
    if not base or base in {".", ".."}:
        raise IngestError(f"Unusable file name: {name!r}")
    return base


def template_csv(file_name: str) -> bytes:
    """A one-row example CSV with the exact required header for ``file_name``."""
    if file_name not in KNOWN_FILES:
        raise IngestError(f"No template for {file_name!r}")
    row = json.loads(TEMPLATES_PATH.read_text(encoding="utf-8"))[file_name]
    return pd.DataFrame([row], columns=list(KNOWN_FILES[file_name])).to_csv(index=False).encode("utf-8")


def schema_table() -> pd.DataFrame:
    """Every accepted file with its required columns and whether it is needed per mode."""
    need = {
        FEEDBACK_FILE: "Always",
        LABELS_FILE: "Train & evaluate (optional for predict-only)",
        STORES_FILE: "Always (or borrow the official one)",
        TAXONOMY_FILE: "Always (or borrow the official one)",
        CALENDAR_FILE: "Always (or borrow the official one)",
    }
    return pd.DataFrame(
        [{"file": f, "required columns": ", ".join(c), "needed for": need[f]} for f, c in KNOWN_FILES.items()]
    )


def _check_size(n_bytes: int, limit_mb: float, what: str) -> None:
    if n_bytes > limit_mb * 1024 * 1024:
        raise IngestError(f"{what} is {n_bytes / 1048576:.1f} MB; the limit is {limit_mb:g} MB")


def save_csv_upload(name: str, data: bytes, dest: Path, cfg: LabConfig) -> IngestResult:
    """Store one uploaded CSV under its sanitised known name; unknown names are refused."""
    safe = sanitize_filename(name)
    if safe not in KNOWN_FILES:
        raise IngestError(f"{name!r} is not one of the accepted files: {sorted(KNOWN_FILES)}")
    _check_size(len(data), cfg.max_file_mb, safe)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / safe).write_bytes(data)
    return IngestResult(written=[safe])


def extract_zip_safely(data: bytes, dest: Path, cfg: LabConfig) -> IngestResult:
    """Write the known CSVs found anywhere in the ZIP to ``dest``, refusing anything unsafe."""
    _check_size(len(data), cfg.max_zip_mb, "ZIP")
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise IngestError(f"Not a valid ZIP file: {exc}") from exc
    infos = zf.infolist()
    if len(infos) > cfg.max_zip_members:
        raise IngestError(f"ZIP has {len(infos)} entries; the limit is {cfg.max_zip_members}")
    total = sum(i.file_size for i in infos)
    _check_size(total, cfg.max_unzipped_mb, "Expanded ZIP")
    res = IngestResult()
    seen: set[str] = set()
    dest.mkdir(parents=True, exist_ok=True)
    for info in infos:
        raw = info.filename
        if info.is_dir():
            continue
        parts = PurePosixPath(raw.replace("\\", "/")).parts
        if raw.startswith(("/", "\\")) or ".." in parts or re.match(r"^[A-Za-z]:", raw):
            res.skipped.append((raw, "unsafe path (absolute or contains '..')"))
            continue
        if stat.S_ISLNK(info.external_attr >> 16):
            res.skipped.append((raw, "symbolic link"))
            continue
        if parts and (parts[-1].startswith(".") or "__MACOSX" in parts):
            res.skipped.append((raw, "hidden or system file"))
            continue
        try:
            safe = sanitize_filename(raw)
        except IngestError:
            res.skipped.append((raw, "unusable name"))
            continue
        if safe not in KNOWN_FILES:
            res.skipped.append((raw, "not one of the accepted file names"))
            continue
        if safe in seen:
            res.skipped.append((raw, f"duplicate {safe}"))
            continue
        if info.compress_size and info.file_size / info.compress_size > cfg.max_compression_ratio:
            res.skipped.append((raw, "compression ratio too high (possible zip bomb)"))
            continue
        _check_size(info.file_size, cfg.max_file_mb, safe)
        with zf.open(info) as fh:
            body = fh.read(int(cfg.max_file_mb * 1024 * 1024) + 1)
        _check_size(len(body), cfg.max_file_mb, safe)
        (dest / safe).write_bytes(body)  # written by its known name only: no path from the archive is used
        seen.add(safe)
        res.written.append(safe)
    if not res.written:
        raise IngestError("The ZIP contained none of the accepted files")
    return res


def read_header(path: Path) -> list[str]:
    """Column names of a CSV without reading its body."""
    return list(pd.read_csv(path, nrows=0, dtype=str).columns)


def apply_mapping(src: Path, dest: Path, mapping: dict[str, str], required: tuple[str, ...]) -> dict:
    """Write a copy of ``src`` with columns renamed by ``mapping`` (uploaded name -> required name).

    The uploaded file is never changed. Columns not mapped are kept as they are. Returns a record of the mapping.
    """
    df = pd.read_csv(src, dtype=str, keep_default_na=False)
    clean = {k: v for k, v in mapping.items() if k and v and k != v}
    missing_src = [k for k in clean if k not in df.columns]
    if missing_src:
        raise IngestError(f"{src.name}: mapped column(s) {missing_src} not in the file")
    targets = list(clean.values())
    if len(set(targets)) != len(targets):
        raise IngestError(f"{src.name}: two columns are mapped to the same target")
    clash = [v for k, v in clean.items() if v in df.columns and v not in clean]
    if clash:
        raise IngestError(f"{src.name}: target column(s) {clash} already exist in the file")
    out = df.rename(columns=clean)
    dest.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(dest, index=False)
    return {
        "file": src.name,
        "renamed": clean,
        "still_missing": [c for c in required if c not in out.columns],
    }
