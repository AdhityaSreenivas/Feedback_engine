"""Test Suite 14: Chronological + 20% leave-store-out leakage prevention & held-out warm-up separation."""

from datetime import datetime, timedelta
import pytest

from feedback_engine.anomaly import prepare_heldout_warmup_counts
from feedback_engine.config import load_configs
from feedback_engine.contracts import RawRecord, SourceChannel
from feedback_engine.dedup import deduplicate_exact
from feedback_engine.evaluation import build_leakage_free_splits
from feedback_engine.evaluation.dev_fixtures import build_synthetic_dev_fixture
from feedback_engine.models import run_level1_inference, train_level1_baseline
from feedback_engine.normalisation import normalize_batch


def test_chronological_and_leave_store_out_splits_prevent_leakage():
    cfg = load_configs("configs")
    stores, raw_records, labels = build_synthetic_dev_fixture(seed=42)

    # Add a confirmed duplicate across time to verify duplicate group stays in same split
    dup = RawRecord(
        record_id="DUP-COPY",
        source_record_id=raw_records[0].source_record_id,
        source_channel=raw_records[0].source_channel,
        store_id=raw_records[0].store_id,
        timestamp=raw_records[-1].timestamp + timedelta(days=5),
        raw_text=raw_records[0].raw_text,
        message_id=raw_records[0].message_id,
        provenance_tag="SYNTHETIC_DEV_ONLY",
    )
    all_recs = raw_records + [dup]
    labels.append({**labels[0], "record_id": "DUP-COPY"})
    norms = normalize_batch(all_recs)
    dedups = deduplicate_exact(all_recs, norms)

    splits = build_leakage_free_splits(all_recs, dedups, stores, leave_store_out_frac=0.20, seed=42)
    assert len(splits.heldout_store_ids) >= 1
    assert not (splits.train_store_ids & splits.heldout_store_ids)

    # Confirmed duplicate must not leak into chrono_test when original is in chrono_train
    if raw_records[0].record_id in splits.chrono_train_ids:
        assert "DUP-COPY" not in splits.chrono_test_ids

    # Trying to pass held-out store labels into supervised training MUST fail
    lbl_map = {x["record_id"]: x for x in labels}
    norm_map = {n.record_id: n for n in norms}
    with pytest.raises(ValueError, match="Leakage detected"):
        train_level1_baseline(
            norm_records=[norm_map[r.record_id] for r in all_recs],
            raw_records=all_recs,
            issue_labels=[lbl_map[r.record_id]["issue_type"] for r in all_recs],
            severity_labels=[lbl_map[r.record_id]["severity"] for r in all_recs],
            actionable_labels=[lbl_map[r.record_id]["actionable"] for r in all_recs],
            taxonomy_cfg=cfg.taxonomy,
            model_cfg=cfg.model,
            heldout_store_ids=splits.heldout_store_ids,
        )

    # Train ONLY on training stores, then run unlabelled warm-up sensitivity on held-out stores
    train_set = set(splits.chrono_train_ids)
    train_raw = [r for r in all_recs if r.record_id in train_set]
    bundle = train_level1_baseline(
        norm_records=[norm_map[r.record_id] for r in train_raw],
        raw_records=train_raw,
        issue_labels=[lbl_map[r.record_id]["issue_type"] for r in train_raw],
        severity_labels=[lbl_map[r.record_id]["severity"] for r in train_raw],
        actionable_labels=[lbl_map[r.record_id]["actionable"] for r in train_raw],
        taxonomy_cfg=cfg.taxonomy,
        model_cfg=cfg.model,
        heldout_store_ids=splits.heldout_store_ids,
    )

    warmup_set = set(splits.heldout_warmup_ids)
    warmup_raw = [r for r in all_recs if r.record_id in warmup_set]
    warmup_norm = [norm_map[r.record_id] for r in warmup_raw]
    warmup_dedup = [d for d in dedups if d.record_id in warmup_set]
    preds, _ = run_level1_inference(bundle, warmup_norm, warmup_raw, heldout_store_ids=splits.heldout_store_ids)
    assert all(p.is_heldout_store_warmup for p in preds)

    # Sensitivity analysis across multiple actionability thresholds
    counts_by_thresh = {}
    for th in [0.50, 0.65, 0.75]:
        ev, audit = prepare_heldout_warmup_counts(
            warmup_raw, preds, warmup_dedup, splits.heldout_store_ids, actionability_threshold=th
        )
        counts_by_thresh[th] = len(ev)
        assert all(a.is_heldout_store_warmup for a in audit)
    assert counts_by_thresh[0.50] >= counts_by_thresh[0.65] >= counts_by_thresh[0.75]
