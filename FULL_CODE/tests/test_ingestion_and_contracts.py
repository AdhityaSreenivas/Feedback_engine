"""Test Suites 1 & 2: Data schema validation and immutable raw-text preservation."""

from datetime import datetime

import pytest
from pydantic import ValidationError

from feedback_engine.ingestion import persist_raw_artifacts, validate_raw_records, validate_store_master
from feedback_engine.normalisation import normalize_batch


def test_raw_record_schema_validation_and_channel_coercion():
    rows = [
        {
            "source_channel": "WhatsApp",
            "store_id": "S-01",
            "timestamp": "2026-11-10T10:00:00",
            "raw_text": "  chlr #2 temp 9C!!  ",
            "reporter_id": "STAFF-1",
        },
        {
            "source_channel": "call_centre",
            "store_id": "S-01",
            "timestamp": datetime(2026, 11, 10, 11, 0),
            "raw_text": "Thank you for calling. Caller: milk spoiled.",
        },
    ]
    records = validate_raw_records(rows)
    assert len(records) == 2
    assert records[0].source_channel.value == "staff_whatsapp"
    assert records[1].source_channel.value == "call_transcript"
    # Byte-for-byte preservation including leading/trailing spaces
    assert records[0].raw_text == "  chlr #2 temp 9C!!  "


def test_invalid_channel_or_rating_fails():
    with pytest.raises(ValueError, match="Unsupported source_channel"):
        validate_raw_records(
            [{"source_channel": "radio", "store_id": "S-1", "timestamp": "2026-11-10T10:00:00", "raw_text": "hi"}]
        )
    with pytest.raises(ValidationError):
        validate_raw_records(
            [
                {
                    "source_channel": "app_rating",
                    "store_id": "S-1",
                    "timestamp": "2026-11-10T10:00:00",
                    "raw_text": "hi",
                    "rating": 7.0,
                }
            ]
        )


def test_duplicate_record_ids_and_stores_rejected():
    with pytest.raises(ValueError, match="Duplicate immutable record_id"):
        validate_raw_records(
            [
                {
                    "record_id": "R1",
                    "source_channel": "review",
                    "store_id": "S1",
                    "timestamp": "2026-11-10T10:00:00",
                    "raw_text": "a",
                },
                {
                    "record_id": "R1",
                    "source_channel": "review",
                    "store_id": "S1",
                    "timestamp": "2026-11-10T10:05:00",
                    "raw_text": "b",
                },
            ]
        )
    with pytest.raises(ValueError, match="Duplicate store_id"):
        validate_store_master(
            [
                {"store_id": "S1", "region": "West", "store_size": 1000.0},
                {"store_id": "S1", "region": "West", "store_size": 2000.0},
            ]
        )


def test_raw_text_preserved_through_normalization_and_parquet(tmp_path):
    weird_raw = "  Freeezer #2   GARAM ho rha h!! 😡  "
    recs = validate_raw_records(
        [
            {
                "record_id": "REC-RAW-1",
                "source_channel": "app_rating",
                "store_id": "S1",
                "timestamp": "2026-11-10T10:00:00",
                "raw_text": weird_raw,
            }
        ]
    )
    stores = validate_store_master([{"store_id": "S1", "region": "West", "store_size": 1000.0}])
    norms = normalize_batch(recs)
    assert norms[0].raw_text == weird_raw
    assert norms[0].norm_text != weird_raw
    rec_p, store_p = persist_raw_artifacts(recs, stores, tmp_path, tmp_path / "test.duckdb")
    assert rec_p.exists() and store_p.exists()


def test_unknown_store_id_rejected_cleanly(tmp_path):
    from feedback_engine.config import load_configs
    from feedback_engine.evaluation import run_level1_pipeline
    from feedback_engine.evaluation.dev_fixtures import build_synthetic_dev_fixture
    from feedback_engine.models import train_level1_baseline

    cfg = load_configs("configs")
    stores, raw, labels = build_synthetic_dev_fixture(seed=42)
    lbl_map = {x["record_id"]: x for x in labels}
    norms = normalize_batch(raw)
    bundle = train_level1_baseline(
        norms,
        raw,
        [lbl_map[r.record_id]["issue_type"] for r in raw],
        [lbl_map[r.record_id]["severity"] for r in raw],
        [lbl_map[r.record_id]["actionable"] for r in raw],
        cfg.taxonomy,
        cfg.model,
    )
    bad_rec = validate_raw_records(
        [
            {
                "record_id": "BAD-ST",
                "source_channel": "app_rating",
                "store_id": "S-UNKNOWN",
                "timestamp": "2026-11-10T10:00:00",
                "raw_text": "bad",
            }
        ]
    )
    with pytest.raises(ValueError, match="missing from store_master"):
        run_level1_pipeline(bad_rec, stores, cfg, model_bundle=bundle, output_dir=tmp_path)
