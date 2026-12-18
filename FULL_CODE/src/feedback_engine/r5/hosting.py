"""Hosted start-up: fetch the organiser data from a private location at run time (never from the repository).

Set on the host (Render):

* ``R5_DATA_URL``: an HTTPS link to a zip of the organiser CSVs (``feedback.csv``, ``issue_taxonomy.csv``,
  ``store_master.csv``, ``week_calendar.csv``, and optionally ``feedback_labels_train.csv`` and
  ``emerging_incidents_train.csv``), at the top of the zip or in one folder.
* ``R5_DATA_SHA256``: the zip's SHA-256. Required: a zip that does not match is refused.
* ``R5_DATA_AUTH_HEADER`` (optional): one header for a private link, e.g. ``Authorization: Bearer <token>``.

The files are unpacked into ``R5_DATA_DIR`` (default ``/tmp/r5_data``), which the app then reads. Nothing here
runs unless ``R5_DATA_URL`` is set, so local use and the offline submission pipeline are unchanged. The URL, its
query string and the header are never logged.
"""

from __future__ import annotations

import hashlib
import io
import logging
import os
import threading
import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

log = logging.getLogger("feedback_engine.hosting")

REQUIRED = ("feedback.csv", "issue_taxonomy.csv", "store_master.csv", "week_calendar.csv")
OPTIONAL = ("feedback_labels_train.csv", "emerging_incidents_train.csv")
MAX_BYTES = 200 * 1024 * 1024
_LOCK = threading.Lock()


class DataFetchError(RuntimeError):
    """The private data could not be fetched or did not match its checksum."""


def _target_dir() -> Path:
    return Path(os.environ.get("R5_DATA_DIR") or "/tmp/r5_data")


def _have_all(d: Path) -> bool:
    return all((d / f).is_file() for f in REQUIRED)


def unpack(blob: bytes, sha256: str, dest: Path) -> list[str]:
    """Check ``blob`` against ``sha256`` and write only the known CSV names into ``dest`` (no paths from the zip)."""
    got = hashlib.sha256(blob).hexdigest()
    if not sha256 or got.lower() != sha256.strip().lower():
        raise DataFetchError("the data zip does not match R5_DATA_SHA256")
    wanted = set(REQUIRED + OPTIONAL)
    written: list[str] = []
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        for info in z.infolist():
            name = Path(info.filename).name  # flatten: a member's folder is ignored, so nothing escapes ``dest``
            if info.is_dir() or name not in wanted or name in written:
                continue
            if info.file_size > MAX_BYTES:
                raise DataFetchError(f"{name} is larger than allowed")
            tmp = dest / (name + ".part")
            tmp.write_bytes(z.read(info))
            tmp.replace(dest / name)
            written.append(name)
    missing = [f for f in REQUIRED if f not in written]
    if missing:
        raise DataFetchError(f"the data zip lacks {', '.join(missing)}")
    return sorted(written)


def _download(url: str, header: str) -> bytes:
    parts = urlsplit(url)
    local = parts.scheme == "http" and parts.hostname in ("localhost", "127.0.0.1")  # a local test server only
    if parts.scheme != "https" and not local:
        raise DataFetchError("R5_DATA_URL must be an https link")
    req = urllib.request.Request(url, headers={"User-Agent": "feedback-engine"})
    if header and ":" in header:
        k, v = header.split(":", 1)
        req.add_header(k.strip(), v.strip())
    with urllib.request.urlopen(req, timeout=120) as r:  # https (or a localhost test server) only, checked above
        blob = r.read(MAX_BYTES + 1)
    if len(blob) > MAX_BYTES:
        raise DataFetchError("the data zip is larger than allowed")
    return blob


def prepare_data() -> Path | None:
    """Make sure the organiser CSVs are on disk when ``R5_DATA_URL`` is set; return their folder (else None)."""
    url = os.environ.get("R5_DATA_URL", "").strip()
    if not url:
        return None
    with _LOCK:
        dest = _target_dir()
        os.environ["R5_DATA_DIR"] = str(dest)
        if _have_all(dest):
            return dest
        host = urlsplit(url).hostname or "?"
        log.info("fetching the private data zip from %s", host)  # host only: the path or query may hold a token
        blob = _download(url, os.environ.get("R5_DATA_AUTH_HEADER", ""))
        files = unpack(blob, os.environ.get("R5_DATA_SHA256", ""), dest)
        log.info("private data ready: %d files", len(files))
        return dest
