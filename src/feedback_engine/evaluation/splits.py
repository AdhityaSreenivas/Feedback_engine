"""Leakage-free chronological and leave-store-out splits with held-out warm-up separation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional
import numpy as np

from feedback_engine.contracts import DeduplicationResult, RawRecord, StoreMasterRecord


@dataclass(frozen=True)
class ValidationSplits:
    """Explicit split indices guaranteeing zero duplicate/cluster & held-out label leakage."""

    chrono_train_ids: list[str]
    chrono_val_ids: list[str]
    chrono_test_ids: list[str]
    train_store_ids: set[str]
    heldout_store_ids: set[str]
    heldout_warmup_ids: list[str]  # Unlabelled historical records only
    heldout_test_ids: list[str]    # Untouched future period for held-out stores


def build_leakage_free_splits(
    raw_records: list[RawRecord],
    dedup_results: list[DeduplicationResult],
    stores: list[StoreMasterRecord],
    chrono_train_frac: float = 0.70,
    chrono_val_frac: float = 0.15,
    leave_store_out_frac: float = 0.20,
    seed: int = 42,
) -> ValidationSplits:
    """Construct chronological and 20% leave-store-out splits without group leakage."""
    if not raw_records or not stores:
        raise ValueError("raw_records and stores must be non-empty.")

    dedup_by_id = {d.record_id: d for d in dedup_results}
    ordered = sorted(raw_records, key=lambda r: (r.timestamp, r.record_id))
    timestamps = [r.timestamp for r in ordered]
    n = len(ordered)

    t_train_end = timestamps[max(0, min(n - 1, int(n * chrono_train_frac) - 1))]
    t_val_end = timestamps[max(0, min(n - 1, int(n * (chrono_train_frac + chrono_val_frac)) - 1))]

    # Map each canonical group to its earliest timestamp so duplicate copies stay in one split
    group_min_ts: dict[str, object] = {}
    for r in ordered:
        gid = dedup_by_id[r.record_id].dedup_group_id
        if gid not in group_min_ts:
            group_min_ts[gid] = r.timestamp

    # Leave-store-out stratified by region
    rng = np.random.default_rng(seed)
    by_region: dict[str, list[str]] = {}
    for s in sorted(stores, key=lambda x: x.store_id):
        by_region.setdefault(s.region, []).append(s.store_id)

    heldout_stores: set[str] = set()
    for region, s_ids in sorted(by_region.items()):
        n_hold = max(1, int(round(len(s_ids) * leave_store_out_frac))) if len(s_ids) > 1 else 0
        if n_hold > 0:
            chosen = rng.choice(s_ids, size=n_hold, replace=False)
            heldout_stores.update(str(x) for x in chosen)

    all_store_ids = {s.store_id for s in stores}
    train_stores = all_store_ids - heldout_stores

    chrono_train, chrono_val, chrono_test = [], [], []
    heldout_warmup, heldout_test = [], []

    for r in ordered:
        gid = dedup_by_id[r.record_id].dedup_group_id
        anchor_ts = group_min_ts[gid]

        if r.store_id in heldout_stores:
            # Unlabelled historical records permitted for statistical baseline warm-up only
            if anchor_ts <= t_train_end:
                heldout_warmup.append(r.record_id)
            else:
                heldout_test.append(r.record_id)
        else:
            if anchor_ts <= t_train_end:
                chrono_train.append(r.record_id)
            elif anchor_ts <= t_val_end:
                chrono_val.append(r.record_id)
            else:
                chrono_test.append(r.record_id)

    return ValidationSplits(
        chrono_train_ids=chrono_train,
        chrono_val_ids=chrono_val,
        chrono_test_ids=chrono_test,
        train_store_ids=train_stores,
        heldout_store_ids=heldout_stores,
        heldout_warmup_ids=heldout_warmup,
        heldout_test_ids=heldout_test,
    )
