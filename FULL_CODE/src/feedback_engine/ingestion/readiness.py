"""Organiser Round 2 dataset readiness validator, provenance separation, and quality auditing.

Design guarantees:
- Non-destructive auditing: never deletes malformed rows or overwrites source files.
- Distinguishes hard-rejected records, recoverable schema coercions, and quality warnings.
- Never logs sensitive raw feedback text or reporter identifiers.
- Strictly enforces separation between real datasets and `SYNTHETIC_DEV_ONLY` / `SYNTHETIC_DEMO_ONLY`.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
from polars.exceptions import PolarsError
from pydantic import ValidationError

from feedback_engine.annotation.workflow import validate_not_sentiment_label
from feedback_engine.anomaly.baseline import resolve_exposure_weights_with_provenance
from feedback_engine.config import EngineConfig
from feedback_engine.contracts import RawRecord, SourceChannel, StoreMasterRecord
from feedback_engine.dedup import deduplicate_exact
from feedback_engine.ingestion.loader import CHANNEL_ALIASES, _make_immutable_record_id
from feedback_engine.logging_utils import get_logger
from feedback_engine.normalisation import normalize_batch
from feedback_engine.security import DEFAULT_MAX_ROWS, DEFAULT_MAX_UPLOAD_BYTES, reject_remote_uri

logger = get_logger(__name__)

SYNTHETIC_PROVENANCE_TAGS = frozenset({"SYNTHETIC_DEV_ONLY", "SYNTHETIC_DEMO_ONLY"})

REQUIRED_FEEDBACK_COLUMNS = ("source_channel", "store_id", "timestamp", "raw_text")
OPTIONAL_FEEDBACK_COLUMNS = (
    "record_id",
    "source_record_id",
    "rating",
    "reporter_id",
    "message_id",
    "ingestion_provenance",
    "copy_provenance_id",
    "provenance_tag",
    "language",
    "detected_language",
    "issue_type",
)

REQUIRED_STORE_COLUMNS = ("store_id", "region")
EXPOSURE_STORE_COLUMNS = ("store_size", "transaction_count", "footfall_count", "exposure_weight")
OPTIONAL_STORE_COLUMNS = (
    "store_size",
    "store_format",
    "city_tier",
    "exposure_weight",
    "transaction_count",
    "footfall_count",
)


def is_synthetic_provenance(provenance_tag: str | None) -> bool:
    """Return True if provenance explicitly marks synthetic/demo data."""
    tag = (provenance_tag or "").strip().upper()
    return tag in SYNTHETIC_PROVENANCE_TAGS or tag.startswith("SYNTHETIC_")


def validate_provenance_separation(
    provenance_tags: list[str],
    *,
    allow_synthetic_only: bool = False,
) -> dict[str, Any]:
    """Validate that synthetic (`SYNTHETIC_DEV_ONLY`/`SYNTHETIC_DEMO_ONLY`) and real records never mix."""
    norm_tags = sorted({(t or "UNSPECIFIED").strip() or "UNSPECIFIED" for t in provenance_tags})
    synthetic_tags = [t for t in norm_tags if is_synthetic_provenance(t)]
    non_synthetic_tags = [t for t in norm_tags if not is_synthetic_provenance(t)]

    if synthetic_tags and non_synthetic_tags:
        raise ValueError(
            "Mixed provenance violation: synthetic records "
            f"({synthetic_tags}) cannot be mixed with real/external records ({non_synthetic_tags})."
        )
    if synthetic_tags and not allow_synthetic_only:
        raise ValueError(
            "Synthetic provenance rejected for real evaluation/production validation: "
            f"{synthetic_tags}. Explicitly opt in to an isolated synthetic experiment if intended."
        )
    return {
        "provenance_tags": norm_tags,
        "contains_synthetic": bool(synthetic_tags),
        "contains_non_synthetic": bool(non_synthetic_tags),
        "mixed_provenance": bool(synthetic_tags and non_synthetic_tags),
    }


def _read_tabular_with_schema(
    path: str | Path,
    *,
    max_bytes: int | None = DEFAULT_MAX_UPLOAD_BYTES,
    max_rows: int | None = DEFAULT_MAX_ROWS,
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    fpath = reject_remote_uri(path)
    if not fpath.exists() or not fpath.is_file():
        raise FileNotFoundError(f"Input file not found: {fpath}")
    size_bytes = fpath.stat().st_size
    if max_bytes is not None and size_bytes > max_bytes:
        raise ValueError(
            f"Input file size ({size_bytes:,} bytes) exceeds allowed limit ({max_bytes:,} bytes). "
            "No records were silently dropped."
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
                raise ValueError(f"Parquet row count ({row_cnt:,}) exceeds allowed limit ({max_rows:,} rows).")
            df = lf.collect()
        elif suffix in {".jsonl", ".ndjson"}:
            df = pl.read_ndjson(fpath, n_rows=(max_rows + 1) if max_rows is not None else None)
        else:
            raise ValueError(f"Unsupported file format: {suffix}. Accepted: .csv, .parquet, .jsonl, .ndjson")
    except (PolarsError, UnicodeDecodeError, OSError) as exc:
        raise ValueError(f"Unable to parse {suffix} input file cleanly: {type(exc).__name__}") from exc

    if max_rows is not None and df.height > max_rows:
        raise ValueError(f"Input file row count exceeds allowed limit of {max_rows:,} rows.")
    schema = {name: str(dtype) for name, dtype in df.schema.items()}
    return df.to_dicts(), schema


def _parse_timestamp_strict(value: Any) -> tuple[datetime | None, bool]:
    """Return (parsed_naive_utc_datetime, was_recovered_or_normalized)."""
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            return value.astimezone(UTC).replace(tzinfo=None), True
        return value, False
    if value is None:
        return None, False
    s = str(value).strip()
    if not s:
        return None, False
    recovered = s.endswith("Z") or (" " in s and "T" not in s) or ("+" in s[10:]) or ("-" in s[10:])
    try:
        iso_cand = s.replace("Z", "+00:00")
        parsed = datetime.fromisoformat(iso_cand)
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(UTC).replace(tzinfo=None)
            recovered = True
        return parsed, recovered
    except ValueError:
        for fmt in ("%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M", "%Y/%m/%d"):
            try:
                return datetime.strptime(s, fmt), True
            except ValueError:
                continue
        return None, False


def _apply_column_aliases(
    rows: list[dict[str, Any]],
    schema: dict[str, str],
    aliases: Mapping[str, str] | None,
) -> tuple[list[dict[str, Any]], dict[str, str], dict[str, str]]:
    """Rename configured source columns to canonical field names without overwriting existing columns."""
    if not aliases:
        return rows, schema, {}
    applied: dict[str, str] = {}
    new_schema = dict(schema)
    for src_col, dst_col in aliases.items():
        if src_col in new_schema and dst_col not in new_schema and src_col != dst_col:
            applied[src_col] = dst_col
            new_schema[dst_col] = new_schema.pop(src_col)
    if not applied:
        return rows, schema, {}
    remapped_rows: list[dict[str, Any]] = []
    for r in rows:
        nr = dict(r)
        for src_col, dst_col in applied.items():
            if src_col in nr and dst_col not in nr:
                nr[dst_col] = nr.pop(src_col)
        remapped_rows.append(nr)
    return remapped_rows, new_schema, applied


@dataclass(frozen=True)
class ValidationFinding:
    row_index: int
    severity: str  # "rejected" | "recoverable" | "warning"
    code: str
    record_id: str | None
    field: str
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "row_index": self.row_index,
            "severity": self.severity,
            "code": self.code,
            "record_id": self.record_id,
            "field": self.field,
            "detail": self.detail,
        }


@dataclass
class Round2ValidationResult:
    valid_records: list[RawRecord]
    valid_stores: list[StoreMasterRecord]
    report: dict[str, Any]


def validate_round2_dataset(
    *,
    feedback_path: str | Path,
    store_master_path: str | Path,
    cfg: EngineConfig | None = None,
    allow_synthetic: bool = False,
    max_findings_logged: int = 200,
    column_mapping: Mapping[str, Mapping[str, str]] | None = None,
    channel_mapping: Mapping[str, str] | None = None,
) -> Round2ValidationResult:
    """Perform comprehensive schema, provenance, and quality validation without dropping source data."""
    store_rows, store_schema = _read_tabular_with_schema(store_master_path)
    fb_rows, fb_schema = _read_tabular_with_schema(feedback_path)

    effective_mapping = dict(column_mapping or (cfg.eval.get("schema_mapping") if cfg else {}) or {})
    effective_channels: dict[str, SourceChannel] = dict(CHANNEL_ALIASES)
    custom_ch_raw = dict(channel_mapping or (cfg.eval.get("channel_aliases") if cfg else {}) or {})
    for raw_key, canon_val in custom_ch_raw.items():
        norm_k = str(raw_key).strip().lower().replace("-", "_").replace(" ", "_")
        effective_channels[norm_k] = SourceChannel(str(canon_val).strip().lower())
    store_rows, store_schema, store_aliases_applied = _apply_column_aliases(
        store_rows, store_schema, effective_mapping.get("store_master")
    )
    fb_rows, fb_schema, fb_aliases_applied = _apply_column_aliases(
        fb_rows, fb_schema, effective_mapping.get("feedback")
    )

    store_findings: list[ValidationFinding] = []
    for src_c, dst_c in sorted(store_aliases_applied.items()):
        store_findings.append(
            ValidationFinding(
                -1, "recoverable", "APPLIED_COLUMN_ALIAS", None, dst_c, f"Mapped column {src_c!r} -> {dst_c!r}."
            )
        )
    valid_stores: list[StoreMasterRecord] = []
    seen_stores: set[str] = set()

    store_missing_req = [c for c in REQUIRED_STORE_COLUMNS if c not in store_schema]
    if store_rows and not any(c in store_schema for c in EXPOSURE_STORE_COLUMNS):
        store_missing_req.append("exposure(store_size|transaction_count|footfall_count|exposure_weight)")
    store_present_opt = [c for c in OPTIONAL_STORE_COLUMNS if c in store_schema]

    if not store_rows:
        store_findings.append(
            ValidationFinding(-1, "rejected", "EMPTY_STORE_MASTER", None, "store_master", "store_master has 0 rows.")
        )
    elif not store_missing_req:
        for idx, row in enumerate(store_rows):
            raw_sid = str(row.get("store_id") or "").strip()
            if raw_sid in seen_stores:
                store_findings.append(
                    ValidationFinding(
                        idx,
                        "rejected",
                        "DUPLICATE_STORE_ID",
                        raw_sid or None,
                        "store_id",
                        f"Duplicate store_id {raw_sid!r}",
                    )
                )
                continue
            try:
                st = StoreMasterRecord.model_validate(row)
                seen_stores.add(st.store_id)
                valid_stores.append(st)
            except (ValidationError, ValueError, TypeError) as exc:
                store_findings.append(
                    ValidationFinding(
                        idx, "rejected", "INVALID_STORE_ROW", raw_sid or None, "store_master", str(exc).splitlines()[0]
                    )
                )

    exposure_provenance: dict[str, Any] = {}
    warning_count = 0
    if valid_stores:
        try:
            _, exposure_provenance = resolve_exposure_weights_with_provenance(
                valid_stores, cfg.exposure if cfg is not None else {}
            )
        except ValueError as exc:
            store_findings.append(
                ValidationFinding(-1, "rejected", "INCONSISTENT_EXPOSURE_MEASURE", None, "exposure", str(exc))
            )
        else:
            used_col = str(exposure_provenance.get("exposure_variable_used", ""))
            for alt_col in ("transaction_count", "footfall_count", "store_size"):
                if alt_col == used_col:
                    continue
                present_n = sum(1 for s in valid_stores if getattr(s, alt_col, None) is not None)
                if 0 < present_n < len(valid_stores):
                    warning_count += 1
                    store_findings.append(
                        ValidationFinding(
                            -1,
                            "warning",
                            "PARTIAL_ALTERNATIVE_EXPOSURE_COLUMN",
                            None,
                            alt_col,
                            f"Alternative exposure column {alt_col!r} is only populated on {present_n}/{len(valid_stores)} stores while {used_col!r} is active.",
                        )
                    )

    fb_missing_req = [c for c in REQUIRED_FEEDBACK_COLUMNS if c not in fb_schema]
    fb_present_opt = [c for c in OPTIONAL_FEEDBACK_COLUMNS if c in fb_schema]
    fb_known_cols = set(REQUIRED_FEEDBACK_COLUMNS) | set(OPTIONAL_FEEDBACK_COLUMNS)
    store_known_cols = set(REQUIRED_STORE_COLUMNS) | set(OPTIONAL_STORE_COLUMNS)
    fb_extra_cols = sorted(set(fb_schema.keys()) - fb_known_cols)
    store_extra_cols = sorted(set(store_schema.keys()) - store_known_cols)

    fb_findings: list[ValidationFinding] = []
    valid_records: list[RawRecord] = []
    seen_rec_ids: set[str] = set()
    valid_store_ids = {s.store_id for s in valid_stores}
    configured_issues = {str(x["id"]) for x in cfg.taxonomy.get("issue_types", [])} if cfg is not None else set()

    recoverable_count = len(store_aliases_applied) + len(fb_aliases_applied)
    for src_c, dst_c in sorted(fb_aliases_applied.items()):
        fb_findings.append(
            ValidationFinding(
                -1, "recoverable", "APPLIED_COLUMN_ALIAS", None, dst_c, f"Mapped column {src_c!r} -> {dst_c!r}."
            )
        )
    if store_extra_cols:
        warning_count += 1
        store_findings.append(
            ValidationFinding(
                -1,
                "warning",
                "UNMAPPED_EXTRA_COLUMNS",
                None,
                "store_master",
                f"Unmapped store_master columns retained as unparsed extras (no silent inference): {store_extra_cols}",
            )
        )
    if fb_extra_cols:
        warning_count += 1
        fb_findings.append(
            ValidationFinding(
                -1,
                "warning",
                "UNMAPPED_EXTRA_COLUMNS",
                None,
                "feedback",
                f"Unmapped feedback columns retained as unparsed extras (no silent inference): {fb_extra_cols}",
            )
        )
    rejected_row_indices: set[int] = set()
    raw_language_vals: Counter[str] = Counter()
    all_provenances: list[str] = []

    missing_counts: Counter[str] = Counter()
    all_checked_cols = list(REQUIRED_FEEDBACK_COLUMNS) + [c for c in OPTIONAL_FEEDBACK_COLUMNS if c in fb_schema]
    for row in fb_rows:
        for col in all_checked_cols:
            val = row.get(col)
            if val is None or (isinstance(val, str) and val == ""):
                missing_counts[col] += 1

    if not fb_rows:
        fb_findings.append(
            ValidationFinding(-1, "rejected", "EMPTY_FEEDBACK_FILE", None, "feedback", "Feedback file has 0 rows.")
        )
    elif not fb_missing_req:
        for idx, row in enumerate(fb_rows):
            payload = dict(row)
            explicit_rid = payload.get("record_id")
            rec_label = str(explicit_rid).strip() if explicit_rid is not None else None
            row_rejected = False

            # 1. Identifier validation (blank whitespace record_id vs absent -> synthesized cleanly)
            if "record_id" in fb_schema and explicit_rid is not None and not str(explicit_rid).strip():
                fb_findings.append(
                    ValidationFinding(
                        idx, "rejected", "INVALID_IDENTIFIER", None, "record_id", "record_id is blank whitespace."
                    )
                )
                row_rejected = True
            elif not explicit_rid:
                payload["record_id"] = _make_immutable_record_id(payload, idx)
                rec_label = payload["record_id"]
                recoverable_count += 1
                fb_findings.append(
                    ValidationFinding(
                        idx,
                        "recoverable",
                        "SYNTHESIZED_RECORD_ID",
                        rec_label,
                        "record_id",
                        "Missing record_id deterministically assigned at ingestion.",
                    )
                )

            # 2. Duplicate immutable record_id check
            if not row_rejected and rec_label in seen_rec_ids:
                fb_findings.append(
                    ValidationFinding(
                        idx,
                        "rejected",
                        "DUPLICATE_RECORD_ID",
                        rec_label,
                        "record_id",
                        f"Duplicate record_id {rec_label!r}.",
                    )
                )
                row_rejected = True

            # 3. Channel validation & alias recovery
            raw_ch = payload.get("source_channel")
            if raw_ch is None or not str(raw_ch).strip():
                fb_findings.append(
                    ValidationFinding(
                        idx, "rejected", "MISSING_CHANNEL", rec_label, "source_channel", "Missing source_channel."
                    )
                )
                row_rejected = True
            else:
                ch_key = str(raw_ch).strip().lower().replace("-", "_").replace(" ", "_")
                if ch_key not in effective_channels:
                    fb_findings.append(
                        ValidationFinding(
                            idx,
                            "rejected",
                            "INVALID_CHANNEL",
                            rec_label,
                            "source_channel",
                            f"Unsupported source_channel: {raw_ch!r}.",
                        )
                    )
                    row_rejected = True
                else:
                    coerced_ch = effective_channels[ch_key]
                    if str(raw_ch).strip() != coerced_ch.value:
                        recoverable_count += 1
                        fb_findings.append(
                            ValidationFinding(
                                idx,
                                "recoverable",
                                "COERCED_CHANNEL_ALIAS",
                                rec_label,
                                "source_channel",
                                f"Alias {raw_ch!r} mapped to {coerced_ch.value!r}.",
                            )
                        )
                    payload["source_channel"] = coerced_ch

            # 4. Timestamp validation
            parsed_ts, ts_recovered = _parse_timestamp_strict(payload.get("timestamp"))
            if parsed_ts is None:
                fb_findings.append(
                    ValidationFinding(
                        idx,
                        "rejected",
                        "INVALID_TIMESTAMP",
                        rec_label,
                        "timestamp",
                        f"Unparseable or missing timestamp: {payload.get('timestamp')!r}.",
                    )
                )
                row_rejected = True
            else:
                if ts_recovered:
                    recoverable_count += 1
                    fb_findings.append(
                        ValidationFinding(
                            idx,
                            "recoverable",
                            "NORMALIZED_TIMESTAMP_FORMAT",
                            rec_label,
                            "timestamp",
                            "Parsed string timestamp into ISO datetime.",
                        )
                    )
                payload["timestamp"] = parsed_ts

            # 5. Store linkage validation
            sid = str(payload.get("store_id") or "").strip()
            if not sid:
                fb_findings.append(
                    ValidationFinding(idx, "rejected", "MISSING_STORE_ID", rec_label, "store_id", "Empty store_id.")
                )
                row_rejected = True
            elif valid_store_ids and sid not in valid_store_ids:
                fb_findings.append(
                    ValidationFinding(
                        idx,
                        "rejected",
                        "UNKNOWN_STORE_ID",
                        rec_label,
                        "store_id",
                        f"store_id={sid!r} missing from store_master.",
                    )
                )
                row_rejected = True
            payload["store_id"] = sid

            # 6. Raw text check (None rejected; empty/whitespace string is warning while preserved!)
            if payload.get("raw_text") is None:
                fb_findings.append(
                    ValidationFinding(idx, "rejected", "NULL_RAW_TEXT", rec_label, "raw_text", "raw_text is null/None.")
                )
                row_rejected = True
            elif not str(payload["raw_text"]).strip():
                warning_count += 1
                fb_findings.append(
                    ValidationFinding(
                        idx,
                        "warning",
                        "EMPTY_RAW_TEXT",
                        rec_label,
                        "raw_text",
                        "raw_text is empty/whitespace; preserved conservatively.",
                    )
                )

            # 7. Optional issue category sanity check if pre-labelled column exists
            if cfg is not None and payload.get("issue_type"):
                iss = str(payload["issue_type"]).strip()
                try:
                    validate_not_sentiment_label(iss, "issue_type")
                except ValueError as exc:
                    fb_findings.append(
                        ValidationFinding(
                            idx, "rejected", "SENTIMENT_LABEL_AS_ISSUE", rec_label, "issue_type", str(exc)
                        )
                    )
                    row_rejected = True
                else:
                    if configured_issues and iss not in configured_issues:
                        fb_findings.append(
                            ValidationFinding(
                                idx,
                                "rejected",
                                "UNEXPECTED_TAXONOMY_CATEGORY",
                                rec_label,
                                "issue_type",
                                f"Unexpected category {iss!r} missing from configs/taxonomy.yaml.",
                            )
                        )
                        row_rejected = True

            # 8. Provenance tracking
            ptag = str(payload.get("provenance_tag") or "PRODUCTION_OR_ORGANISER").strip() or "PRODUCTION_OR_ORGANISER"
            payload["provenance_tag"] = ptag
            all_provenances.append(ptag)

            lang_val = payload.get("language") or payload.get("detected_language")
            if lang_val:
                raw_language_vals[str(lang_val).strip()] += 1

            if row_rejected:
                rejected_row_indices.add(idx)
                continue

            try:
                rec = RawRecord.model_validate(payload)
            except (ValidationError, ValueError, TypeError) as exc:
                rejected_row_indices.add(idx)
                fb_findings.append(
                    ValidationFinding(
                        idx, "rejected", "SCHEMA_VALIDATION_ERROR", rec_label, "raw_record", str(exc).splitlines()[0]
                    )
                )
                continue

            seen_rec_ids.add(rec.record_id)
            valid_records.append(rec)

    # Check synthetic / real mixing cleanly
    provenance_error: str | None = None
    provenance_status: dict[str, Any] = {}
    if all_provenances:
        try:
            provenance_status = validate_provenance_separation(all_provenances, allow_synthetic_only=allow_synthetic)
        except ValueError as exc:
            provenance_error = str(exc)

    # Quality metrics computed strictly on validated records (without storing raw text in report!)
    quality_summary: dict[str, Any] = {}
    if valid_records:
        norms = normalize_batch(valid_records)
        dedups = deduplicate_exact(valid_records, norms)

        char_lens = np.asarray([n.char_length for n in norms], dtype=np.int64)
        tok_lens = np.asarray([n.token_length for n in norms], dtype=np.int64)
        truncated_count = sum(1 for n in norms if n.is_truncated)
        empty_norm_count = sum(1 for n in norms if not n.norm_text.strip())

        ch_dist = Counter(r.source_channel.value for r in valid_records)
        st_dist = Counter(r.store_id for r in valid_records)
        store_region = {s.store_id: s.region for s in valid_stores}
        reg_dist = Counter(store_region.get(r.store_id, "UNMAPPED") for r in valid_records)
        day_dist = Counter(r.timestamp.date().isoformat() for r in valid_records)
        week_dist = Counter(
            f"{r.timestamp.isocalendar().year}-W{r.timestamp.isocalendar().week:02d}" for r in valid_records
        )
        detected_lang_dist = Counter(lang for n in norms for lang in n.detected_languages)
        dedup_dist = Counter(d.dedup_status.value for d in dedups)

        n_val = len(valid_records)
        concentration_alerts: list[dict[str, Any]] = []
        top_st, top_st_n = st_dist.most_common(1)[0]
        if n_val >= 20 and (top_st_n / n_val) > 0.35:
            concentration_alerts.append(
                {
                    "type": "HIGH_STORE_CONCENTRATION",
                    "store_id": top_st,
                    "share": round(top_st_n / n_val, 4),
                    "detail": f"Store {top_st} accounts for {top_st_n}/{n_val} ({top_st_n / n_val:.1%}) records.",
                }
            )
        top_ch, top_ch_n = ch_dist.most_common(1)[0]
        if n_val >= 20 and (top_ch_n / n_val) > 0.75:
            concentration_alerts.append(
                {
                    "type": "HIGH_CHANNEL_CONCENTRATION",
                    "channel": top_ch,
                    "share": round(top_ch_n / n_val, 4),
                    "detail": f"Channel {top_ch} accounts for {top_ch_n}/{n_val} ({top_ch_n / n_val:.1%}) records.",
                }
            )
        missing_identity_n = sum(1 for r in valid_records if not r.reporter_id and not r.message_id)
        if missing_identity_n > 0:
            warning_count += 1
            fb_findings.append(
                ValidationFinding(
                    -1,
                    "warning",
                    "MISSING_REPORTER_AND_MESSAGE_ID",
                    None,
                    "reporter_id/message_id",
                    f"{missing_identity_n}/{n_val} valid records lack both reporter_id and message_id; identical texts fall back conservatively to DUPLICATE_CANDIDATE.",
                )
            )

        quality_summary = {
            "channel_distribution": dict(sorted(ch_dist.items())),
            "store_distribution": dict(sorted(st_dist.items())),
            "region_distribution": dict(sorted(reg_dist.items())),
            "zero_feedback_stores": sorted(valid_store_ids - set(st_dist.keys())),
            "period_counts": {
                "min_timestamp": min(r.timestamp for r in valid_records).isoformat(),
                "max_timestamp": max(r.timestamp for r in valid_records).isoformat(),
                "daily_counts": dict(sorted(day_dist.items())),
                "iso_week_counts": dict(sorted(week_dist.items())),
            },
            "language_distribution": {
                "from_input_metadata": dict(sorted(raw_language_vals.items())),
                "from_normaliser_cues": dict(sorted(detected_lang_dist.items())),
            },
            "text_length_distribution": {
                "char_min": int(char_lens.min()),
                "char_p50": float(np.median(char_lens)),
                "char_p95": float(np.percentile(char_lens, 95)),
                "char_max": int(char_lens.max()),
                "token_min": int(tok_lens.min()),
                "token_p50": float(np.median(tok_lens)),
                "token_p95": float(np.percentile(tok_lens, 95)),
                "token_max": int(tok_lens.max()),
                "empty_normalized_count": empty_norm_count,
                "truncated_count": truncated_count,
            },
            "deduplication_summary": dict(sorted(dedup_dist.items())),
            "duplicate_candidate_count": int(sum(1 for d in dedups if d.duplicate_candidate_flag)),
            "concentration_alerts": concentration_alerts,
        }

    total_fb = len(fb_rows)
    missing_pct = {
        col: round((missing_counts[col] / total_fb) * 100.0, 2) if total_fb > 0 else 0.0
        for col in sorted(all_checked_cols)
    }

    rejected_count = (
        len(rejected_row_indices)
        + len([f for f in store_findings if f.severity == "rejected"])
        + (1 if fb_missing_req or store_missing_req or provenance_error else 0)
    )
    is_ready = (
        len(fb_missing_req) == 0
        and len(store_missing_req) == 0
        and len(rejected_row_indices) == 0
        and len(valid_records) > 0
        and len(valid_stores) > 0
        and provenance_error is None
        and not any(f.severity == "rejected" for f in store_findings)
    )

    findings_all = (store_findings + fb_findings)[:max_findings_logged]
    report = {
        "readiness_status": "READY_FOR_PIPELINE" if is_ready else "FAILED_VALIDATION",
        "schema_validation": {
            "feedback_path": str(feedback_path),
            "store_master_path": str(store_master_path),
            "feedback_columns_schema": fb_schema,
            "store_master_columns_schema": store_schema,
            "feedback_missing_required_columns": fb_missing_req,
            "feedback_present_optional_columns": fb_present_opt,
            "feedback_extra_columns": fb_extra_cols,
            "feedback_applied_column_aliases": fb_aliases_applied,
            "store_missing_required_columns": store_missing_req,
            "store_present_optional_columns": store_present_opt,
            "store_extra_columns": store_extra_cols,
            "store_applied_column_aliases": store_aliases_applied,
            "raw_feedback_rows": total_fb,
            "accepted_feedback_rows": len(valid_records),
            "rejected_feedback_rows": len(rejected_row_indices),
            "raw_store_rows": len(store_rows),
            "accepted_store_rows": len(valid_stores),
            "rejected_store_rows": len([f for f in store_findings if f.severity == "rejected"]),
            "recoverable_issues_count": recoverable_count,
            "warnings_count": warning_count,
            "rejected_summary_count": rejected_count,
            "missing_field_percentages": missing_pct,
        },
        "provenance": {
            "error": provenance_error,
            **provenance_status,
        },
        "data_quality": {
            **quality_summary,
            "exposure_provenance": exposure_provenance,
        },
        "findings_sample": [f.to_dict() for f in findings_all],
        "findings_truncated": (len(store_findings) + len(fb_findings)) > max_findings_logged,
    }

    logger.info(
        "Round 2 validation completed: status=%s accepted=%d/%d rejected=%d warnings=%d recoverable=%d",
        report["readiness_status"],
        len(valid_records),
        total_fb,
        len(rejected_row_indices),
        warning_count,
        recoverable_count,
    )
    return Round2ValidationResult(valid_records=valid_records, valid_stores=valid_stores, report=report)
