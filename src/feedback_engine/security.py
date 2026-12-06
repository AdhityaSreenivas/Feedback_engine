"""Defensive security, upload validation, path containment, CSV sanitization, and PII redaction utilities."""

from __future__ import annotations

import os
from pathlib import Path
import re
from typing import Any, Iterable, Optional, Sequence
import uuid

DEFAULT_MAX_UPLOAD_BYTES = int(os.environ.get("FEEDBACK_ENGINE_MAX_UPLOAD_BYTES", str(50 * 1024 * 1024)))
DEFAULT_MAX_ROWS = int(os.environ.get("FEEDBACK_ENGINE_MAX_ROWS", "100000"))

ALLOWED_DATA_EXTENSIONS = frozenset({".csv", ".parquet", ".jsonl", ".ndjson"})
DISALLOWED_MODEL_OR_ARCHIVE_EXTENSIONS = frozenset(
    {".joblib", ".pkl", ".pickle", ".dill", ".pt", ".pth", ".bin", ".h5", ".safetensors", ".zip", ".tar", ".gz", ".7z"}
)

_URL_PATTERN = re.compile(r"^(?:[a-zA-Z][a-zA-Z0-9+.-]*://|\\\\)")
_FORMULA_TRIGGER_CHARS = frozenset({"=", "+", "-", "@", "\t", "\r"})
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_CANDIDATE_RE = re.compile(r"(?<!\w)(?:\+?\d[\d\s().-]{8,18}\d)(?!\w)")
_LONG_DIGIT_RE = re.compile(r"\b\d{12,19}\b")
_HOME_PATH_RE = re.compile(r"(?:/Users/[^/\s'\"]+|/home/[^/\s'\"]+|/private/var/folders/[^\s'\"]+)")


def get_repo_root() -> Path:
    """Return repository/package root directory cleanly."""
    return Path(__file__).resolve().parents[2]


def reject_remote_uri(path_or_uri: str | Path) -> Path:
    """Reject remote URLs/UNC paths and return a resolved local Path."""
    text = str(path_or_uri).strip()
    if not text:
        raise ValueError("Path cannot be empty.")
    if "\x00" in text:
        raise ValueError("Invalid null byte in path.")
    if _URL_PATTERN.match(text):
        raise ValueError(
            "Remote URLs are disabled for security/privacy (network shares are also blocked). "
            "Provide local paths inside approved directories or upload allowed data files directly."
        )
    return Path(text).expanduser().resolve()


def safe_filename_token(value: str, *, fallback: str = "item", max_len: int = 64) -> str:
    """Sanitize a dynamic identifier (`region`, `team`, etc.) for safe single-segment filenames."""
    raw = str(value or "").strip()
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", raw).strip("._-")
    if not cleaned:
        return fallback
    return cleaned[:max_len]


def safe_child_path(base_dir: str | Path, filename: str) -> Path:
    """Ensure `filename` resolves strictly within `base_dir` (blocks path traversal)."""
    base = Path(base_dir).resolve()
    cand_name = str(filename).strip()
    if not cand_name or "\x00" in cand_name or "/" in cand_name or "\\" in cand_name or cand_name in {".", ".."}:
        raise ValueError(f"Invalid unsafe filename: {filename!r}")
    target = (base / cand_name).resolve()
    if not target.is_relative_to(base) or target == base:
        raise ValueError(f"Path traversal blocked for filename: {filename!r}")
    return target


def validate_upload_bytes_and_name(
    raw_bytes: bytes,
    filename: str,
    *,
    max_bytes: int = DEFAULT_MAX_UPLOAD_BYTES,
) -> str:
    """Validate uploaded byte size and data extension; strictly reject model/archive uploads."""
    if raw_bytes is None:
        raise ValueError("Uploaded file payload cannot be None.")
    orig = str(filename or "").strip()
    if not orig or "\x00" in orig:
        raise ValueError("Uploaded filename is empty or invalid.")
    # Reject explicit path separators or parent traversal embedded inside filename
    if "/" in orig or "\\" in orig or ".." in Path(orig).parts:
        raise ValueError(f"Unsafe uploaded filename rejected: {orig!r}")

    suffix = Path(orig).suffix.lower()
    if suffix in DISALLOWED_MODEL_OR_ARCHIVE_EXTENSIONS:
        raise ValueError(
            f"Uploaded model or archive file {orig!r} ({suffix}) is rejected for security. "
            "Only trusted local data tables (CSV, Parquet, NDJSON) may be uploaded; "
            "model artifacts must come from trusted local application directories."
        )
    if suffix not in ALLOWED_DATA_EXTENSIONS:
        raise ValueError(
            f"Unsupported uploaded file format {suffix!r} for {orig!r}. Allowed: CSV, Parquet, NDJSON."
        )
    if len(raw_bytes) == 0:
        raise ValueError(f"Uploaded file {orig!r} is 0 bytes.")
    if len(raw_bytes) > max_bytes:
        raise ValueError(
            f"Uploaded file {orig!r} size ({len(raw_bytes):,} bytes) exceeds configured limit of "
            f"{max_bytes:,} bytes. Split the file or raise the limit via FEEDBACK_ENGINE_MAX_UPLOAD_BYTES."
        )
    safe_stem = re.sub(r"[^A-Za-z0-9_-]+", "_", Path(orig).stem).strip("._-") or "upload"
    return f"{uuid.uuid4().hex[:8]}_{safe_stem[:48]}{suffix}"


def get_trusted_model_dirs(extra_dirs: Optional[Sequence[str | Path]] = None) -> list[Path]:
    """Return approved local directories permitted to supply pickled `.joblib` model artifacts."""
    root = get_repo_root()
    dirs: list[Path] = [
        (root / "data" / "processed").resolve(),
        (root / "outputs").resolve(),
        (root / "outputs" / "demo").resolve(),
    ]
    env_dirs = os.environ.get("FEEDBACK_ENGINE_TRUSTED_MODEL_DIR", "")
    for item in env_dirs.split(os.pathsep):
        if item.strip():
            dirs.append(Path(item.strip()).expanduser().resolve())
    for item in extra_dirs or ():
        dirs.append(Path(item).expanduser().resolve())
    # Deduplicate preserving order
    seen: set[Path] = set()
    out: list[Path] = []
    for d in dirs:
        if d not in seen:
            seen.add(d)
            out.append(d)
    return out


def get_trusted_config_dirs(extra_dirs: Optional[Sequence[str | Path]] = None) -> list[Path]:
    """Return approved local directories permitted to supply YAML config trees."""
    root = get_repo_root()
    dirs: list[Path] = [(root / "configs").resolve()]
    env_dirs = os.environ.get("FEEDBACK_ENGINE_TRUSTED_CONFIG_DIR", "")
    for item in env_dirs.split(os.pathsep):
        if item.strip():
            dirs.append(Path(item.strip()).expanduser().resolve())
    for item in extra_dirs or ():
        dirs.append(Path(item).expanduser().resolve())
    return dirs


def discover_trusted_model_artifacts(extra_dirs: Optional[Sequence[str | Path]] = None) -> list[Path]:
    """Discover existing `.joblib` files strictly inside trusted model directories."""
    found: list[Path] = []
    for tdir in get_trusted_model_dirs(extra_dirs):
        if tdir.exists() and tdir.is_dir():
            for cand in sorted(tdir.glob("*.joblib")):
                resolved = cand.resolve()
                if resolved.is_file() and resolved.is_relative_to(tdir):
                    found.append(resolved)
    return found


def resolve_trusted_model_artifact(
    model_path: str | Path,
    *,
    enforce_trusted_root: bool = True,
    extra_trusted_dirs: Optional[Sequence[str | Path]] = None,
) -> Path:
    """Validate `.joblib` artifact path and optionally enforce approved local asset directories."""
    resolved = reject_remote_uri(model_path)
    if resolved.suffix.lower() != ".joblib":
        raise ValueError(
            f"Untrusted model file extension {resolved.suffix!r}; only verified `.joblib` bundles are accepted."
        )
    if enforce_trusted_root:
        trusted_dirs = get_trusted_model_dirs(extra_trusted_dirs)
        if not any(resolved.is_relative_to(tdir) for tdir in trusted_dirs):
            raise ValueError(
                "Untrusted model artifact path rejected: UI model artifacts must reside inside an approved "
                "application model directory (`data/processed` or server-configured `FEEDBACK_ENGINE_TRUSTED_MODEL_DIR`)."
            )
    return resolved


def resolve_trusted_config_dir(
    config_dir: str | Path,
    *,
    enforce_trusted_root: bool = True,
    extra_trusted_dirs: Optional[Sequence[str | Path]] = None,
) -> Path:
    """Validate local config directory and optionally enforce approved application config roots."""
    resolved = reject_remote_uri(config_dir)
    if enforce_trusted_root:
        trusted_dirs = get_trusted_config_dirs(extra_trusted_dirs)
        if not any(resolved == tdir or resolved.is_relative_to(tdir) for tdir in trusted_dirs):
            raise ValueError(
                "Untrusted config directory rejected: interactive dashboard sessions may only load approved configs."
            )
    if not resolved.exists() or not resolved.is_dir():
        raise FileNotFoundError(f"Configuration directory not found: {resolved}")
    return resolved


def sanitize_csv_cell(value: Any) -> Any:
    """Neutralize spreadsheet formula triggers (`=`, `+`, `-`, `@`, `\\t`, `\\r`) in exported CSV text cells."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        if not value:
            return value
        stripped = value.lstrip(" ")
        if value[0] in _FORMULA_TRIGGER_CHARS or (stripped and stripped[0] in _FORMULA_TRIGGER_CHARS):
            return "'" + value
        return value
    return sanitize_csv_cell(str(value))


def sanitize_rows_for_csv(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return shallow-copied dicts with every exported cell neutralized against CSV formula injection."""
    return [{k: sanitize_csv_cell(v) for k, v in row.items()} for row in rows]


def _phone_repl(match: re.Match[str]) -> str:
    txt = match.group(0)
    # Ignore ISO date prefixes like 2026-11-10 or time formats
    if re.match(r"^\d{4}-\d{2}-\d{2}", txt):
        return txt
    digits = sum(ch.isdigit() for ch in txt)
    if 10 <= digits <= 15:
        return "[PHONE_REDACTED]"
    return txt


def mask_pii_for_display(text: str) -> str:
    """Mask email addresses, phone numbers, and long numeric IDs in summaries/logs without mutating source data."""
    if not text:
        return text
    masked = _EMAIL_RE.sub("[EMAIL_REDACTED]", str(text))
    masked = _PHONE_CANDIDATE_RE.sub(_phone_repl, masked)
    masked = _LONG_DIGIT_RE.sub("[ID_REDACTED]", masked)
    return masked


def sanitize_error_message(msg: str) -> str:
    """Redact local filesystem home/temp paths and PII before surfacing errors in the UI."""
    cleaned = mask_pii_for_display(str(msg))
    cleaned = _HOME_PATH_RE.sub("[LOCAL_PATH]", cleaned)
    return cleaned
