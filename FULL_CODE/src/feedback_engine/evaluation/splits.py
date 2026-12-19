"""Leakage-free chronological and leave-store-out splits with held-out warm-up separation."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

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
    heldout_test_ids: list[str]  # Untouched future period for held-out stores
    excluded_cross_store_bridge_ids: tuple[str, ...] = field(default_factory=tuple)


def split_chronological_calibration(
    train_records: list[RawRecord],
    calibration_fraction: float = 0.20,
) -> tuple[list[str], list[str]]:
    """Separate earliest base-training IDs from disjoint chronological tail calibration IDs."""
    if not train_records:
        return [], []
    ordered = sorted(train_records, key=lambda r: (r.timestamp, r.record_id))
    n = len(ordered)
    if n < 4:
        return [r.record_id for r in ordered], []
    frac = min(max(float(calibration_fraction), 0.10), 0.40)
    cut = max(1, min(n - 1, int(round(n * (1.0 - frac)))))
    return [r.record_id for r in ordered[:cut]], [r.record_id for r in ordered[cut:]]


def build_leakage_free_splits(
    raw_records: list[RawRecord],
    dedup_results: list[DeduplicationResult],
    stores: list[StoreMasterRecord],
    chrono_train_frac: float = 0.70,
    chrono_val_frac: float = 0.15,
    leave_store_out_frac: float = 0.20,
    seed: int = 42,
    extra_group_map: Mapping[str, str] | None = None,
) -> ValidationSplits:
    """Construct chronological and leave-store-out splits without duplicate/group leakage."""
    if not raw_records or not stores:
        raise ValueError("raw_records and stores must be non-empty.")

    dedup_by_id = {d.record_id: d for d in dedup_results}
    ordered = sorted(raw_records, key=lambda r: (r.timestamp, r.record_id))
    timestamps = [r.timestamp for r in ordered]
    n = len(ordered)

    t_train_end = timestamps[max(0, min(n - 1, int(n * chrono_train_frac) - 1))]
    t_val_end = timestamps[max(0, min(n - 1, int(n * (chrono_train_frac + chrono_val_frac)) - 1))]

    eff_group: dict[str, str] = {}
    for r in ordered:
        explicit_g = (extra_group_map or {}).get(r.record_id) or (
            str(r.metadata.get("group_id")) if r.metadata.get("group_id") else None
        )
        eff_group[r.record_id] = explicit_g or dedup_by_id[r.record_id].dedup_group_id

    # Leave-store-out stratified by region
    rng = np.random.default_rng(seed)
    by_region: dict[str, list[str]] = {}
    for s in sorted(stores, key=lambda x: x.store_id):
        by_region.setdefault(s.region, []).append(s.store_id)

    heldout_stores: set[str] = set()
    for _region, s_ids in sorted(by_region.items()):
        n_hold = max(1, int(round(len(s_ids) * leave_store_out_frac))) if len(s_ids) > 1 else 0
        if n_hold > 0:
            chosen = rng.choice(s_ids, size=n_hold, replace=False)
            heldout_stores.update(str(x) for x in chosen)

    all_store_ids = {s.store_id for s in stores}
    train_stores = all_store_ids - heldout_stores

    # Anchor every group to its canonical earliest record timestamp and origin store partition.
    # If a group bridges train_stores and heldout_stores (e.g. cross-store copy), drop only the
    # cross-partition bridge copy so neither group membership nor store partition ever leaks.
    rec_by_id = {r.record_id: r for r in ordered}
    group_min_ts: dict[str, Any] = {}
    group_origin_is_heldout: dict[str, bool] = {}
    for r in ordered:
        gid = eff_group[r.record_id]
        if gid not in group_min_ts:
            group_min_ts[gid] = r.timestamp
            canon_id = dedup_by_id[r.record_id].canonical_record_id
            origin_rec = rec_by_id.get(canon_id, r)
            group_origin_is_heldout[gid] = origin_rec.store_id in heldout_stores

    chrono_train, chrono_val, chrono_test = [], [], []
    heldout_warmup, heldout_test = [], []
    excluded_bridges: list[str] = []

    for r in ordered:
        gid = eff_group[r.record_id]
        anchor_ts = group_min_ts[gid]
        origin_heldout = group_origin_is_heldout[gid]
        rec_heldout = r.store_id in heldout_stores

        if rec_heldout != origin_heldout:
            excluded_bridges.append(r.record_id)
            continue

        if origin_heldout:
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
        excluded_cross_store_bridge_ids=tuple(excluded_bridges),
    )


def audit_split_integrity(
    splits: ValidationSplits,
    raw_records: list[RawRecord],
    dedup_results: list[DeduplicationResult],
    *,
    issue_labels: Mapping[str, str] | None = None,
    severity_labels: Mapping[str, Any] | None = None,
    actionable_labels: Mapping[str, int] | None = None,
    calibration_fraction: float = 0.20,
    extra_group_map: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Audit split date boundaries, store overlap, group overlap, calibration isolation, and class support."""
    rec_by_id = {r.record_id: r for r in raw_records}
    dedup_by_id = {d.record_id: d for d in dedup_results}

    def _eff_gid(rid: str) -> str:
        explicit = (extra_group_map or {}).get(rid) or (
            str(rec_by_id[rid].metadata.get("group_id")) if rec_by_id[rid].metadata.get("group_id") else None
        )
        return explicit or dedup_by_id[rid].dedup_group_id

    train_recs = [rec_by_id[i] for i in splits.chrono_train_ids]
    cal_base_ids, cal_tail_ids = split_chronological_calibration(train_recs, calibration_fraction=calibration_fraction)

    partitions: dict[str, list[str]] = {
        "chrono_train_base": cal_base_ids,
        "chrono_calibration": cal_tail_ids,
        "chrono_val": list(splits.chrono_val_ids),
        "chrono_test": list(splits.chrono_test_ids),
        "heldout_warmup": list(splits.heldout_warmup_ids),
        "heldout_test": list(splits.heldout_test_ids),
    }

    split_dates: dict[str, Any] = {}
    groups_by_split: dict[str, set[str]] = {}
    stores_by_split: dict[str, set[str]] = {}
    class_support: dict[str, Any] = {}

    for pname, rids in partitions.items():
        recs = [rec_by_id[i] for i in rids]
        groups_by_split[pname] = {_eff_gid(i) for i in rids}
        stores_by_split[pname] = {r.store_id for r in recs}
        if recs:
            tss = sorted(r.timestamp for r in recs)
            split_dates[pname] = {
                "count": len(recs),
                "min_timestamp": tss[0].isoformat(),
                "max_timestamp": tss[-1].isoformat(),
            }
        else:
            split_dates[pname] = {"count": 0, "min_timestamp": None, "max_timestamp": None}

        if issue_labels is not None or severity_labels is not None or actionable_labels is not None:
            class_support[pname] = {
                "issue_type": dict(sorted(Counter(issue_labels[i] for i in rids if i in (issue_labels or {})).items())),
                "severity": dict(
                    sorted(
                        Counter(
                            getattr(severity_labels[i], "value", severity_labels[i])
                            for i in rids
                            if i in (severity_labels or {})
                        ).items()
                    )
                ),
                "actionable": dict(
                    sorted(Counter(actionable_labels[i] for i in rids if i in (actionable_labels or {})).items())
                ),
            }

    # Check group overlaps across every distinct split pair
    pnames = list(partitions.keys())
    group_overlap_pairs: dict[str, list[str]] = {}
    for a_idx in range(len(pnames)):
        for b_idx in range(a_idx + 1, len(pnames)):
            pa, pb = pnames[a_idx], pnames[b_idx]
            inter = sorted(groups_by_split[pa] & groups_by_split[pb])
            if inter:
                group_overlap_pairs[f"{pa}__vs__{pb}"] = inter

    # Store overlap check (train/val/test seen splits vs heldout splits)
    seen_split_stores = (
        stores_by_split["chrono_train_base"]
        | stores_by_split["chrono_calibration"]
        | stores_by_split["chrono_val"]
        | stores_by_split["chrono_test"]
    )
    heldout_split_stores = stores_by_split["heldout_warmup"] | stores_by_split["heldout_test"]
    store_overlap_seen_vs_heldout = sorted(seen_split_stores & heldout_split_stores)

    # Calibration isolation check
    cal_set = set(cal_tail_ids)
    base_set = set(cal_base_ids)
    other_test_set = set(splits.chrono_val_ids) | set(splits.chrono_test_ids) | set(splits.heldout_test_ids)
    cal_chronological_ok = True
    if cal_base_ids and cal_tail_ids:
        max_base_ts = max(rec_by_id[i].timestamp for i in cal_base_ids)
        min_cal_ts = min(rec_by_id[i].timestamp for i in cal_tail_ids)
        cal_chronological_ok = max_base_ts <= min_cal_ts

    return {
        "split_dates": split_dates,
        "store_overlap": {
            "declared_train_vs_heldout_overlap": sorted(splits.train_store_ids & splits.heldout_store_ids),
            "observed_seen_vs_heldout_overlap": store_overlap_seen_vs_heldout,
            "zero_store_leakage": len(store_overlap_seen_vs_heldout) == 0
            and len(splits.train_store_ids & splits.heldout_store_ids) == 0,
        },
        "group_overlap": {
            "overlapping_pairs": group_overlap_pairs,
            "excluded_cross_store_bridge_ids": list(splits.excluded_cross_store_bridge_ids),
            "zero_group_leakage": len(group_overlap_pairs) == 0,
        },
        "calibration_separation": {
            "disjoint_from_base_train": cal_set.isdisjoint(base_set),
            "disjoint_from_val_and_test": cal_set.isdisjoint(other_test_set),
            "strictly_post_base_chronology": cal_chronological_ok,
        },
        "class_support": class_support,
    }
