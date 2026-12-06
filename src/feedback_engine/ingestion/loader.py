"""Four-channel ingestion, schema validation, and immutable raw persistence."""

from __future__ import annotations

from datetime import timezone
import hashlib
from pathlib import Path
from typing import Iterable, Optional
import duckdb
import polars as pl
from polars.exceptions import PolarsError

from feedback_engine.contracts import RawRecord, SourceChannel, StoreMasterRecord
from feedback_engine.logging_utils import get_logger
from feedback_engine.security import DEFAULT_MAX_ROWS, DEFAULT_MAX_UPLOAD_BYTES, reject_remote_uri

logger = get_logger(__name__)

CHANNEL_ALIASES: dict[str, SourceChannel] = {
    "online_review": SourceChannel.ONLINE_REVIEW,
    "online_reviews": SourceChannel.ONLINE_REVIEW,
    "web_review": SourceChannel.ONLINE_REVIEW,
    "review": SourceChannel.ONLINE_REVIEW,
    "app_rating": SourceChannel.APP_RATING,
    "app_ratings": SourceChannel.APP_RATING,
    "app_comment": SourceChannel.APP_RATING,
    "mobile_app": SourceChannel.APP_RATING,
    "in_app": SourceChannel.APP_RATING,
    "staff_whatsapp": SourceChannel.STAFF_WHATSAPP,
    "whatsapp": SourceChannel.STAFF_WHATSAPP,
    "whatsapp_note": SourceChannel.STAFF_WHATSAPP,
    "shift_note": SourceChannel.STAFF_WHATSAPP,
    "staff_note": SourceChannel.STAFF_WHATSAPP,
    "staff_notes": SourceChannel.STAFF_WHATSAPP,
    "call_transcript": SourceChannel.CALL_TRANSCRIPT,
    "call_centre": SourceChannel.CALL_TRANSCRIPT,
    "call_center": SourceChannel.CALL_TRANSCRIPT,
    "phone_transcript": SourceChannel.CALL_TRANSCRIPT,
    "voice_transcript": SourceChannel.CALL_TRANSCRIPT,
    "ticket_transcript": SourceChannel.CALL_TRANSCRIPT,
}


def _coerce_channel(
    value: str | SourceChannel,
    custom_aliases: Optional[dict[str, str]] = None,
) -> SourceChannel:
    if isinstance(value, SourceChannel):
        return value
    key = str(value).strip().lower().replace("-", "_").replace(" ", "_")
    if custom_aliases:
        norm_custom = {
            str(k).strip().lower().replace("-", "_").replace(" ", "_"): SourceChannel(str(v).strip().lower())
            for k, v in custom_aliases.items()
        }
        if key in norm_custom:
            return norm_custom[key]
    if key not in CHANNEL_ALIASES:
        raise ValueError(f"Unsupported source_channel: {value!r}")
    return CHANNEL_ALIASES[key]


def _make_immutable_record_id(row: dict, row_index: int) -> str:
    """Create a deterministic unique immutable ID if record_id is missing."""
    raw_seed = (
        f"{row_index}|{row.get('source_record_id')}|{row.get('source_channel')}|"
        f"{row.get('store_id')}|{row.get('timestamp')}|{row.get('raw_text')}"
    )
    return "REC-" + hashlib.sha256(raw_seed.encode("utf-8")).hexdigest()[:16]


def validate_raw_records(
    rows: Iterable[dict],
    *,
    custom_channel_aliases: Optional[dict[str, str]] = None,
) -> list[RawRecord]:
    """Validate incoming dicts into immutable RawRecord models, preserving raw_text byte-for-byte."""
    records: list[RawRecord] = []
    seen_ids: set[str] = set()
    for idx, row in enumerate(rows):
        payload = dict(row)
        payload["source_channel"] = _coerce_channel(payload["source_channel"], custom_aliases=custom_channel_aliases)
        if not payload.get("record_id"):
            payload["record_id"] = _make_immutable_record_id(payload, idx)
        rec = RawRecord.model_validate(payload)
        if rec.timestamp.tzinfo is not None:
            rec = rec.model_copy(
                update={"timestamp": rec.timestamp.astimezone(timezone.utc).replace(tzinfo=None)}
            )
        if rec.record_id in seen_ids:
            raise ValueError(f"Duplicate immutable record_id detected at ingestion: {rec.record_id}")
        seen_ids.add(rec.record_id)
        records.append(rec)
    logger.info("Validated %d RawRecord objects.", len(records))
    return records


def validate_store_master(rows: Iterable[dict]) -> list[StoreMasterRecord]:
    """Validate store master rows and reject duplicate store_ids."""
    stores: list[StoreMasterRecord] = []
    seen: set[str] = set()
    for row in rows:
        st = StoreMasterRecord.model_validate(row)
        if st.store_id in seen:
            raise ValueError(f"Duplicate store_id in store_master: {st.store_id}")
        seen.add(st.store_id)
        stores.append(st)
    logger.info("Validated %d StoreMasterRecord objects.", len(stores))
    return stores


def read_tabular_file(
    path: str | Path,
    *,
    max_bytes: Optional[int] = DEFAULT_MAX_UPLOAD_BYTES,
    max_rows: Optional[int] = DEFAULT_MAX_ROWS,
) -> list[dict]:
    """Read CSV, Parquet, or NDJSON safely via Polars with byte-size & row-count limits."""
    fpath = reject_remote_uri(path)
    if not fpath.exists() or not fpath.is_file():
        raise FileNotFoundError(f"Input file not found: {fpath}")
    size_bytes = fpath.stat().st_size
    if max_bytes is not None and size_bytes > max_bytes:
        raise ValueError(
            f"Input file size ({size_bytes:,} bytes) exceeds allowed limit ({max_bytes:,} bytes). "
            "No records were silently dropped; split inputs or raise FEEDBACK_ENGINE_MAX_UPLOAD_BYTES."
        )
    suffix = fpath.suffix.lower()
    try:
        if suffix == ".csv":
            df = pl.read_csv(
                fpath,
                try_parse_dates=False,
                infer_schema_length=None,
                n_rows=(max_rows + 1) if max_rows is not None else None,
            )
        elif suffix == ".parquet":
            lf = pl.scan_parquet(fpath)
            row_cnt = int(lf.select(pl.len()).collect().item())
            if max_rows is not None and row_cnt > max_rows:
                raise ValueError(
                    f"Parquet row count ({row_cnt:,}) exceeds allowed limit ({max_rows:,} rows). "
                    "No records were silently truncated."
                )
            df = lf.collect()
        elif suffix in {".jsonl", ".ndjson"}:
            df = pl.read_ndjson(fpath, n_rows=(max_rows + 1) if max_rows is not None else None)
        else:
            raise ValueError(f"Unsupported file format: {suffix}")
    except (PolarsError, UnicodeDecodeError, OSError) as exc:
        raise ValueError(f"Unable to parse {suffix} input file cleanly: {type(exc).__name__}") from exc

    if max_rows is not None and df.height > max_rows:
        raise ValueError(
            f"Input file row count exceeds allowed limit of {max_rows:,} rows. "
            "No records were silently truncated; reduce input size or raise FEEDBACK_ENGINE_MAX_ROWS."
        )
    return df.to_dicts()


def persist_raw_artifacts(
    records: list[RawRecord],
    stores: list[StoreMasterRecord],
    parquet_dir: str | Path,
    duckdb_path: Optional[str | Path] = None,
) -> tuple[Path, Path]:
    """Persist validated raw records and store master to Parquet and optionally DuckDB."""
    out_dir = Path(parquet_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    rec_rows = [
        {
            "record_id": r.record_id,
            "source_record_id": r.source_record_id,
            "source_channel": r.source_channel.value,
            "store_id": r.store_id,
            "timestamp": r.timestamp,
            "raw_text": r.raw_text,
            "rating": r.rating,
            "reporter_id": r.reporter_id,
            "message_id": r.message_id,
            "ingestion_provenance": r.ingestion_provenance,
            "copy_provenance_id": r.copy_provenance_id,
            "provenance_tag": r.provenance_tag,
        }
        for r in records
    ]
    store_rows = [s.model_dump() for s in stores]

    rec_schema = {
        "record_id": pl.String,
        "source_record_id": pl.String,
        "source_channel": pl.String,
        "store_id": pl.String,
        "timestamp": pl.Datetime,
        "raw_text": pl.String,
        "rating": pl.Float64,
        "reporter_id": pl.String,
        "message_id": pl.String,
        "ingestion_provenance": pl.String,
        "copy_provenance_id": pl.String,
        "provenance_tag": pl.String,
    }
    store_schema = {
        "store_id": pl.String,
        "region": pl.String,
        "store_size": pl.Float64,
        "store_format": pl.String,
        "city_tier": pl.String,
        "exposure_weight": pl.Float64,
        "transaction_count": pl.Float64,
        "footfall_count": pl.Float64,
    }

    rec_df = pl.DataFrame(rec_rows, schema=rec_schema)
    store_df = pl.DataFrame(store_rows, schema=store_schema)

    rec_path = out_dir / "raw_records.parquet"
    store_path = out_dir / "store_master.parquet"
    rec_df.write_parquet(rec_path)
    store_df.write_parquet(store_path)

    if duckdb_path is not None:
        db_file = Path(duckdb_path)
        db_file.parent.mkdir(parents=True, exist_ok=True)
        with duckdb.connect(str(db_file)) as conn:
            conn.execute(
                "CREATE OR REPLACE TABLE raw_records AS SELECT * FROM read_parquet(?)",
                [str(rec_path)],
            )
            conn.execute(
                "CREATE OR REPLACE TABLE store_master AS SELECT * FROM read_parquet(?)",
                [str(store_path)],
            )
    return rec_path, store_path
