#!/usr/bin/env python3
"""Deterministic SYNTHETIC_DEV_ONLY capacity & scaling dataset generator (Workstream 1).

Generates reproducible datasets (e.g., 1,000 / 10,000 / 40,000 records) across varying
store counts and configured category universes (10x10, 25x30 placeholder categories,
or larger stress sizes) without asserting organiser RT-05 ground-truth validity.

Every record is tagged `SYNTHETIC_DEV_ONLY`. Placeholder category IDs
(`Scale_Placeholder_Cat_01` ... `Scale_Placeholder_Cat_NN`) are explicitly labelled
so they are never mistaken for official organiser taxonomy categories.
"""

from __future__ import annotations

import argparse
import json
import random
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import yaml

from feedback_engine.config import EngineConfig, load_configs
from feedback_engine.contracts import RawRecord, SourceChannel, StoreMasterRecord

SCALE_SYNTHETIC_TAG = "SYNTHETIC_DEV_ONLY"

# Controlled multilingual/noisy phrase bank used only to populate synthetic load tests
_BASE_SNIPPETS: list[tuple[str, SourceChannel, str, str]] = [
    ("Freezer unit #2 running warm at +9C and milk spoiled", SourceChannel.STAFF_WHATSAPP, "en", "HIGH"),
    ("frzr #3 grm ho rha h 😡 ice cream melted fast", SourceChannel.ONLINE_REVIEW, "hi_en", "HIGH"),
    ("குளிர்சாதன பெட்டி வேலை செய்யவில்லை பால் கெட்டுவிட்டது", SourceChannel.APP_RATING, "ta", "HIGH"),
    (
        "Thank you for calling Retail Care. Caller: chiller temp high dairy soft",
        SourceChannel.CALL_TRANSCRIPT,
        "en",
        "HIGH",
    ),
    ("POS scanner failed twice on UPI QR checkout queue delayed", SourceChannel.APP_RATING, "en", "MEDIUM"),
    ("काउंटर पर यूपीआई पेमेंट बार बार फेल हो रहा है", SourceChannel.ONLINE_REVIEW, "hi", "MEDIUM"),
    ("pos machine hang hotoy card swipe fail zhala counter 1", SourceChannel.STAFF_WHATSAPP, "mr_en", "MEDIUM"),
    ("Staples flour & atta shelf empty before 11 AM stockout", SourceChannel.STAFF_WHATSAPP, "en", "MEDIUM"),
    ("Rice bags aur dal khali hai stock mismatch app pe dikh rha", SourceChannel.ONLINE_REVIEW, "hi_en", "MEDIUM"),
    ("Shelf price showed discount tag par counter billed full rate", SourceChannel.ONLINE_REVIEW, "hi_en", "MEDIUM"),
    ("Home delivery carton crushed eggs broken seal torn open", SourceChannel.ONLINE_REVIEW, "en", "MEDIUM"),
    ("App checkout screen crashing during payment retry", SourceChannel.APP_RATING, "en", "MEDIUM"),
    ("स्टोअरमध्ये रांग खूप मोठी आहे बिलिंग स्लो आहे", SourceChannel.ONLINE_REVIEW, "mr", "MEDIUM"),
    ("Quick checkout friendly staff nice store 👍", SourceChannel.ONLINE_REVIEW, "en", "LOW"),
    ("Sab badhiya hai clean store overall 😊", SourceChannel.APP_RATING, "hi_en", "LOW"),
]

_TYPO_SNIPPETS: list[str] = [
    "frezr tempreture very high dairy spoiling",
    "billng scannner hangg at countr 2 pls fixx",
    "packgng dmgd during delivry leaking box",
    "invetory mismatch shelf emtpy since morning",
]


def build_placeholder_taxonomy(
    base_taxonomy: dict[str, Any],
    n_categories: int,
    *,
    force_placeholder_ids: bool = False,
) -> dict[str, Any]:
    """Build a taxonomy mapping with N categories cleanly marked for synthetic scale testing."""
    if n_categories <= 0:
        raise ValueError(f"n_categories must be positive, got {n_categories}")

    if not force_placeholder_ids and n_categories == len(base_taxonomy.get("issue_types", [])):
        return base_taxonomy

    issue_types = [
        {
            "id": f"Scale_Placeholder_Cat_{i:02d}",
            "description": f"SYNTHETIC_PLACEHOLDER_ONLY operational category {i:02d} (NOT official RT-05 taxonomy)",
            "default_severity_prior": "HIGH" if i <= 3 else ("LOW" if i == n_categories else "MEDIUM"),
        }
        for i in range(1, n_categories + 1)
    ]
    return {
        **base_taxonomy,
        "schema_status": "SYNTHETIC_SCALE_PLACEHOLDER_TAXONOMY",
        "taxonomy_version": f"synthetic-scale-{n_categories}-v1",
        "issue_types": issue_types,
    }


def build_placeholder_routing(
    base_routing: dict[str, Any],
    taxonomy: dict[str, Any],
) -> dict[str, Any]:
    """Deterministically map all categories in `taxonomy` across the 5 owning functions."""
    owners = list(
        base_routing.get(
            "owning_functions",
            ["Store Ops", "Supply Chain", "Merchandising", "Digital", "HR"],
        )
    )
    existing = dict(base_routing.get("issue_to_owner", {}))
    mapped = {}
    for idx, item in enumerate(taxonomy["issue_types"]):
        cid = str(item["id"])
        mapped[cid] = existing.get(cid, owners[idx % len(owners)])
    return {**base_routing, "issue_to_owner": mapped}


def build_scale_config(
    base_cfg: EngineConfig,
    n_categories: int,
    *,
    force_placeholder_ids: bool = False,
) -> EngineConfig:
    """Create an isolated EngineConfig for store/category scaling without mutating YAML files."""
    tax = build_placeholder_taxonomy(
        base_cfg.taxonomy,
        n_categories,
        force_placeholder_ids=force_placeholder_ids,
    )
    routing = build_placeholder_routing(base_cfg.department_routing, tax)
    return EngineConfig(
        root_dir=base_cfg.root_dir,
        taxonomy=tax,
        department_routing=routing,
        safety_lexicons=base_cfg.safety_lexicons,
        exposure=base_cfg.exposure,
        model=base_cfg.model,
        stats=base_cfg.stats,
        eval=base_cfg.eval,
    )


def build_synthetic_stores(
    n_stores: int,
    *,
    seed: int = 42,
) -> list[StoreMasterRecord]:
    """Generate deterministic stores spanning express, standard, supermarket, and flagship formats."""
    if n_stores <= 0:
        raise ValueError(f"n_stores must be positive, got {n_stores}")
    rng = random.Random(seed + 101)
    regions = ["West", "South", "North", "East"]
    formats = [
        ("express", 420.0, 950.0, "tier_2"),
        ("standard", 2400.0, 4200.0, "tier_2"),
        ("supermarket", 5200.0, 7500.0, "tier_1"),
        ("flagship", 9000.0, 12500.0, "tier_1"),
    ]
    stores: list[StoreMasterRecord] = []
    for i in range(1, n_stores + 1):
        fmt, lo, hi, tier = formats[(i - 1) % len(formats)]
        size = round(rng.uniform(lo, hi), 1)
        stores.append(
            StoreMasterRecord(
                store_id=f"SCL-ST-{i:03d}",
                region=regions[(i - 1) % len(regions)],
                store_size=size,
                store_format=fmt,
                city_tier=tier,
            )
        )
    return stores


def build_scale_dataset(
    *,
    n_records: int = 40_000,
    n_stores: int = 25,
    n_categories: int = 30,
    seed: int = 42,
    inject_incidents: bool = False,
    include_invalid_rows: bool = False,
    force_placeholder_ids: bool = False,
    base_cfg: EngineConfig | None = None,
) -> dict[str, Any]:
    """Deterministically generate a scale dataset of `n_records` raw records plus config & labels.

    All generated rows are explicitly tagged `SYNTHETIC_DEV_ONLY`.
    """
    if n_records < 100:
        raise ValueError(f"n_records must be >= 100 for split & baseline coverage, got {n_records}")

    cfg0 = base_cfg or load_configs("configs")
    cfg = build_scale_config(cfg0, n_categories, force_placeholder_ids=force_placeholder_ids)
    cat_ids = [str(item["id"]) for item in cfg.taxonomy["issue_types"]]
    cat_sevs = {
        str(item["id"]): str(item.get("default_severity_prior", "MEDIUM")) for item in cfg.taxonomy["issue_types"]
    }

    rng = random.Random(seed)
    stores = build_synthetic_stores(n_stores, seed=seed)
    store_weights = [s.store_size for s in stores]

    start_ts = datetime(2026, 11, 1, 6, 0)
    total_days = 28
    horizon_days = int(cfg.stats.get("multiple_testing", {}).get("fixed_horizon_days", 14))
    horizon_start_day = total_days - horizon_days

    records: list[RawRecord] = []
    labels: list[dict[str, Any]] = []
    raw_dicts_with_invalids: list[dict[str, Any]] = []
    stats_counter: Counter[str] = Counter()

    # Reserve exact counts for controlled duplicates, copies, candidates, truncations, empties, typos
    n_confirmed_dups = max(1, int(n_records * 0.02))
    n_cross_copies = max(1, int(n_records * 0.02))
    n_dup_candidates = max(1, int(n_records * 0.02))
    n_indep_identical = max(1, int(n_records * 0.02))
    n_truncated = max(1, int(n_records * 0.02))
    n_empty = max(1, int(n_records * 0.005))
    n_policy_seeded = max(4, int(n_records * 0.005)) if inject_incidents else 0
    n_burst_seeded = max(8, min(40, int(n_records * 0.003))) if inject_incidents else 0

    special_total = (
        n_confirmed_dups + n_cross_copies + n_dup_candidates + n_indep_identical + n_policy_seeded + n_burst_seeded
    )
    n_base = max(1, n_records - special_total)

    idx_seq = 0

    def _emit_valid(
        *,
        store_id: str,
        channel: SourceChannel,
        ts: datetime,
        raw_text: str,
        issue_type: str,
        severity: str,
        actionable: int,
        rating: float | None,
        reporter_id: str | None,
        message_id: str | None,
        copy_provenance_id: str | None = None,
        category_tag: str = "background",
    ) -> RawRecord:
        nonlocal idx_seq
        idx_seq += 1
        rid = f"SCL-{seed}-{idx_seq:06d}"
        rec = RawRecord(
            record_id=rid,
            source_record_id=f"SRC-{rid}" if (reporter_id or message_id) else None,
            source_channel=channel,
            store_id=store_id,
            timestamp=ts,
            raw_text=raw_text,
            rating=rating,
            reporter_id=reporter_id,
            message_id=message_id,
            ingestion_provenance=f"scale_{category_tag}",
            copy_provenance_id=copy_provenance_id,
            provenance_tag=SCALE_SYNTHETIC_TAG,
            metadata={"synthetic_slice": category_tag},
        )
        records.append(rec)
        labels.append(
            {
                "record_id": rid,
                "issue_type": issue_type,
                "severity": severity,
                "actionable": actionable,
                "provenance_tag": SCALE_SYNTHETIC_TAG,
            }
        )
        stats_counter[category_tag] += 1
        stats_counter[f"channel:{channel.value}"] += 1
        return rec

    # 1. Diverse multilingual background stream scaled by store_size exposure
    for i in range(n_base):
        st = rng.choices(stores, weights=store_weights, k=1)[0]
        base_txt, default_ch, lang, _ = _BASE_SNIPPETS[i % len(_BASE_SNIPPETS)]
        ch = default_ch if (i % 5 != 0) else rng.choice(list(SourceChannel))
        day_off = rng.randint(0, total_days - 1)
        ts = start_ts + timedelta(days=day_off, minutes=rng.randint(0, 14 * 60))

        # Cycle across ALL configured categories so every class has training & eval presence
        iss = cat_ids[i % len(cat_ids)]
        sev = cat_sevs.get(iss, "MEDIUM")
        is_noise = (iss == cat_ids[-1]) and (len(cat_ids) >= 2)
        act = 0 if (is_noise or i % 7 == 0) else 1

        if i < n_empty:
            txt = "   " if i % 2 == 0 else ""
            act = 0
            sev = "LOW"
            stats_counter["empty_or_whitespace"] += 1
        elif i < n_empty + n_truncated:
            txt = (f"[{iss}] " + (base_txt + " ") * 12 + f"ref={i}")[:537] + "..."
            stats_counter["truncated_long_text"] += 1
        elif i % 9 == 0:
            typo = _TYPO_SNIPPETS[i % len(_TYPO_SNIPPETS)]
            txt = f"[{lang}] {typo} at bay {(i % 12) + 1} ref={i}"
            stats_counter["typo_messages"] += 1
        else:
            txt = f"[{iss}] {base_txt} (st={st.store_id}, seq={i})"

        if "😡" in txt or "👍" in txt or "😊" in txt:
            stats_counter["emoji_messages"] += 1

        rep_id = f"CUST-{i % max(200, n_records // 10)}" if (i % 4 != 0) else None
        msg_id = f"MSG-BASE-{i:06d}"
        rating = float((i % 5) + 1) if ch in (SourceChannel.APP_RATING, SourceChannel.ONLINE_REVIEW) else None
        _emit_valid(
            store_id=st.store_id,
            channel=ch,
            ts=ts,
            raw_text=txt,
            issue_type=iss,
            severity=sev,
            actionable=act,
            rating=rating,
            reporter_id=rep_id,
            message_id=msg_id,
            category_tag="background",
        )

    anchor_pool = [r for r in records if r.raw_text.strip()][: max(50, len(records) // 10)]

    # 2. Confirmed duplicates (matching reporter_id + identical text within window)
    for k in range(n_confirmed_dups):
        src = anchor_pool[k % len(anchor_pool)]
        src_lbl = labels[k % len(anchor_pool)]
        _emit_valid(
            store_id=src.store_id,
            channel=src.source_channel,
            ts=src.timestamp + timedelta(minutes=15 + (k % 90)),
            raw_text=src.raw_text,
            issue_type=src_lbl["issue_type"],
            severity=src_lbl["severity"],
            actionable=src_lbl["actionable"],
            rating=src.rating,
            reporter_id=src.reporter_id or f"DUP-REP-{k}",
            message_id=src.message_id,
            category_tag="confirmed_duplicate",
        )

    # 3. Cross-channel copies (explicit copy_provenance_id)
    for k in range(n_cross_copies):
        src = anchor_pool[(k * 3) % len(anchor_pool)]
        src_lbl = labels[(k * 3) % len(anchor_pool)]
        other_ch = (
            SourceChannel.CALL_TRANSCRIPT
            if src.source_channel != SourceChannel.CALL_TRANSCRIPT
            else SourceChannel.STAFF_WHATSAPP
        )
        _emit_valid(
            store_id=src.store_id,
            channel=other_ch,
            ts=src.timestamp + timedelta(hours=2),
            raw_text=f"Forwarded copy: {src.raw_text}",
            issue_type=src_lbl["issue_type"],
            severity=src_lbl["severity"],
            actionable=src_lbl["actionable"],
            rating=None,
            reporter_id=None,
            message_id=None,
            copy_provenance_id=src.record_id,
            category_tag="cross_channel_copy",
        )

    # 4. Ambiguous duplicate candidates (same store/channel, same text within 72h, missing IDs)
    for k in range(n_dup_candidates // 2):
        st = stores[k % len(stores)]
        ts0 = start_ts + timedelta(days=horizon_start_day + (k % max(horizon_days - 2, 1)), hours=9)
        cand_txt = f"Same-channel unattributed POS scanner slow at counter {(k % 4) + 1} [cand-grp-{k}]"
        iss = cat_ids[min(1, len(cat_ids) - 1)]
        for rep in range(2):
            _emit_valid(
                store_id=st.store_id,
                channel=SourceChannel.ONLINE_REVIEW,
                ts=ts0 + timedelta(hours=rep * 3),
                raw_text=cand_txt,
                issue_type=iss,
                severity="MEDIUM",
                actionable=1,
                rating=2.0,
                reporter_id=None,
                message_id=None,
                category_tag="duplicate_candidate",
            )

    # If n_dup_candidates was odd, add one final background record to hit exact target count cleanly
    while len(records) < n_base + n_confirmed_dups + n_cross_copies + n_dup_candidates:
        st = stores[0]
        _emit_valid(
            store_id=st.store_id,
            channel=SourceChannel.APP_RATING,
            ts=start_ts + timedelta(days=10),
            raw_text=f"Normal filler review #{len(records)}",
            issue_type=cat_ids[0],
            severity="MEDIUM",
            actionable=1,
            rating=3.0,
            reporter_id=f"FILL-{len(records)}",
            message_id=f"MSG-FILL-{len(records)}",
            category_tag="background",
        )

    # 5. Identical messages with distinct reporter identities (INDEPENDENT_IDENTICAL)
    for k in range(n_indep_identical // 2):
        st = stores[(k + 1) % len(stores)]
        ts0 = start_ts + timedelta(days=horizon_start_day + (k % max(horizon_days - 2, 1)), hours=11)
        shared_txt = f"Shelf tag discount mismatch at aisle {(k % 6) + 1} [indep-grp-{k}]"
        iss = cat_ids[min(2, len(cat_ids) - 1)]
        for rep in range(2):
            _emit_valid(
                store_id=st.store_id,
                channel=SourceChannel.APP_RATING,
                ts=ts0 + timedelta(hours=rep * 2),
                raw_text=shared_txt,
                issue_type=iss,
                severity="MEDIUM",
                actionable=1,
                rating=2.0,
                reporter_id=f"INDEP-U-{k}-{rep}",
                message_id=f"INDEP-M-{k}-{rep}",
                category_tag="independent_identical",
            )

    # 6. Optional configurable synthetic incident injections (disabled by default unless --inject-incidents)
    if inject_incidents:
        safety_texts = [
            "exposed wire near freezer 3 causing electric shock risk",
            "pack claimed nut free but contains peanuts allergen risk",
            "cockroach in dairy fridge and foul rotten smell",
            "cashier shouted abuse and asked bribe at counter",
        ]
        for k in range(n_policy_seeded):
            st = stores[k % len(stores)]
            _emit_valid(
                store_id=st.store_id,
                channel=SourceChannel.STAFF_WHATSAPP,
                ts=start_ts + timedelta(days=total_days - 2, minutes=k * 10),
                raw_text=f"{safety_texts[k % len(safety_texts)]} (ref={k})",
                issue_type=cat_ids[0],
                severity="HIGH",
                actionable=1,
                rating=None,
                reporter_id=f"POL-USER-{k}",
                message_id=f"POL-MSG-{k}",
                category_tag="injected_policy",
            )

        target_st = stores[-1]
        burst_iss = cat_ids[0]
        for k in range(n_burst_seeded):
            _emit_valid(
                store_id=target_st.store_id,
                channel=SourceChannel.STAFF_WHATSAPP if k % 2 == 0 else SourceChannel.ONLINE_REVIEW,
                ts=start_ts + timedelta(days=total_days - 2, minutes=k * 15),
                raw_text=f"Sudden injected chiller breakdown spike temperature +10C incident #{k}",
                issue_type=burst_iss,
                severity="HIGH",
                actionable=1,
                rating=1.0,
                reporter_id=f"BURST-U-{k}",
                message_id=f"BURST-MSG-{k}",
                category_tag="injected_burst",
            )

    # Exact record-count guarantee while preserving diversity
    while len(records) < n_records:
        k = len(records)
        st = stores[k % len(stores)]
        iss = cat_ids[k % len(cat_ids)]
        _emit_valid(
            store_id=st.store_id,
            channel=SourceChannel.ONLINE_REVIEW,
            ts=start_ts + timedelta(days=k % total_days, minutes=(k * 7) % 720),
            raw_text=f"[{iss}] Standard operational feedback item #{k}",
            issue_type=iss,
            severity=cat_sevs.get(iss, "MEDIUM"),
            actionable=1 if (iss != cat_ids[-1] or len(cat_ids) == 1) else 0,
            rating=3.0,
            reporter_id=f"TAIL-U-{k}",
            message_id=f"TAIL-M-{k}",
            category_tag="background",
        )
    if len(records) > n_records:
        records = records[:n_records]
        labels = labels[:n_records]

    invalid_rows: list[dict[str, Any]] = []
    if include_invalid_rows:
        invalid_rows = [
            {
                "record_id": "INV-BAD-CH",
                "source_channel": "carrier_pigeon",
                "store_id": stores[0].store_id,
                "timestamp": "2026-11-15T10:00:00",
                "raw_text": "Unsupported channel row",
                "provenance_tag": SCALE_SYNTHETIC_TAG,
            },
            {
                "record_id": "INV-BAD-TS",
                "source_channel": "online_review",
                "store_id": stores[0].store_id,
                "timestamp": "not-a-timestamp",
                "raw_text": "Broken timestamp row",
                "provenance_tag": SCALE_SYNTHETIC_TAG,
            },
            {
                "record_id": "INV-UNKNOWN-STORE",
                "source_channel": "app_rating",
                "store_id": "DOES-NOT-EXIST-ST",
                "timestamp": "2026-11-15T10:00:00",
                "raw_text": "Orphan store row",
                "provenance_tag": SCALE_SYNTHETIC_TAG,
            },
        ]

    for r in records:
        raw_dicts_with_invalids.append(
            {
                "record_id": r.record_id,
                "source_record_id": r.source_record_id,
                "source_channel": r.source_channel.value,
                "store_id": r.store_id,
                "timestamp": r.timestamp.isoformat(),
                "raw_text": r.raw_text,
                "rating": r.rating,
                "reporter_id": r.reporter_id,
                "message_id": r.message_id,
                "ingestion_provenance": r.ingestion_provenance,
                "copy_provenance_id": r.copy_provenance_id,
                "provenance_tag": r.provenance_tag,
            }
        )
    raw_dicts_with_invalids.extend(invalid_rows)

    manifest = {
        "provenance_tag": SCALE_SYNTHETIC_TAG,
        "seed": seed,
        "n_valid_records": len(records),
        "n_invalid_rows_injected": len(invalid_rows),
        "n_stores": len(stores),
        "n_categories": len(cat_ids),
        "n_hypotheses": len(stores) * len(cat_ids),
        "taxonomy_status": cfg.taxonomy.get("schema_status"),
        "inject_incidents": inject_incidents,
        "slice_counts": dict(stats_counter),
        "disclaimer": (
            "SYNTHETIC_DEV_ONLY stress/capacity fixture. Placeholder categories and timings "
            "do NOT represent hidden Round 2 RT-05 accuracy or organiser data."
        ),
    }
    return {
        "stores": stores,
        "records": records,
        "labels": labels,
        "raw_dicts_with_invalids": raw_dicts_with_invalids,
        "cfg": cfg,
        "manifest": manifest,
    }


def write_scale_dataset(bundle: dict[str, Any], output_dir: str | Path) -> dict[str, str]:
    """Persist a generated scale dataset bundle cleanly to Parquet/CSV/YAML."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    fb_pq = out / "scale_feedback.parquet"
    st_csv = out / "scale_store_master.csv"
    lbl_pq = out / "scale_labels.parquet"
    cfg_dir = out / "configs"
    cfg_dir.mkdir(parents=True, exist_ok=True)

    pl.DataFrame(bundle["raw_dicts_with_invalids"], infer_schema_length=None).write_parquet(fb_pq)
    pl.DataFrame([s.model_dump() for s in bundle["stores"]], infer_schema_length=None).write_csv(st_csv)
    pl.DataFrame(bundle["labels"], infer_schema_length=None).write_parquet(lbl_pq)

    cfg: EngineConfig = bundle["cfg"]
    for name, payload in (
        ("taxonomy.yaml", cfg.taxonomy),
        ("department_routing.yaml", cfg.department_routing),
        ("safety_lexicons.yaml", cfg.safety_lexicons),
        ("exposure.yaml", cfg.exposure),
        ("model.yaml", cfg.model),
        ("stats.yaml", cfg.stats),
        ("eval.yaml", cfg.eval),
    ):
        (cfg_dir / name).write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")

    manifest_path = out / "SCALE_MANIFEST.json"
    manifest_path.write_text(json.dumps(bundle["manifest"], indent=2), encoding="utf-8")
    return {
        "feedback_parquet": str(fb_pq),
        "store_master_csv": str(st_csv),
        "labels_parquet": str(lbl_pq),
        "config_dir": str(cfg_dir),
        "manifest_path": str(manifest_path),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate SYNTHETIC_DEV_ONLY scale benchmark data.")
    parser.add_argument("--n-records", type=int, default=40_000)
    parser.add_argument("--n-stores", type=int, default=25)
    parser.add_argument("--n-categories", type=int, default=30)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--inject-incidents", action="store_true")
    parser.add_argument("--include-invalid-rows", action="store_true")
    parser.add_argument("--output-dir", default="outputs/scale_data")
    args = parser.parse_args()

    bundle = build_scale_dataset(
        n_records=args.n_records,
        n_stores=args.n_stores,
        n_categories=args.n_categories,
        seed=args.seed,
        inject_incidents=args.inject_incidents,
        include_invalid_rows=args.include_invalid_rows,
    )
    paths = write_scale_dataset(bundle, args.output_dir)
    print(json.dumps({"manifest": bundle["manifest"], "paths": paths}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
