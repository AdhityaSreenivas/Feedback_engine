#!/usr/bin/env python3
"""Deterministic SYNTHETIC_DEMO_ONLY demonstration package generator & runner.

Creates fictional multilingual retail feedback across all 4 ingestion channels,
plants verifiable safety, burst, gradual drift, deduplication, and store-size
contrast scenarios, writes a transparent DEMO_MANIFEST.json, and optionally runs
the genuine Level 1 training/scoring/PDF pipeline (`--run-pipeline`).

Notice:
- Every record is explicitly tagged `SYNTHETIC_DEMO_ONLY`.
- Generated data is NEVER organiser Round 2 RT-05 ground truth and contains no
  real store identities or private customer records.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl

from feedback_engine.config import load_configs
from feedback_engine.contracts import RawRecord, SourceChannel, StoreMasterRecord
from feedback_engine.dedup import deduplicate_exact
from feedback_engine.evaluation import build_leakage_free_splits, run_level1_pipeline
from feedback_engine.logging_utils import get_logger
from feedback_engine.models import train_level1_baseline
from feedback_engine.normalisation import normalize_batch

logger = get_logger("generate_demo_data")

DEMO_SYNTHETIC_TAG = "SYNTHETIC_DEMO_ONLY"

DEMO_STORES: list[dict[str, Any]] = [
    {
        "store_id": "DEMO-ST-01",
        "region": "West",
        "store_size": 10000.0,
        "store_format": "flagship",
        "city_tier": "tier_1",
    },
    {
        "store_id": "DEMO-ST-02",
        "region": "West",
        "store_size": 3200.0,
        "store_format": "standard",
        "city_tier": "tier_1",
    },
    {
        "store_id": "DEMO-ST-03",
        "region": "West",
        "store_size": 2800.0,
        "store_format": "standard",
        "city_tier": "tier_2",
    },
    {"store_id": "DEMO-ST-04", "region": "West", "store_size": 450.0, "store_format": "express", "city_tier": "tier_2"},
    {
        "store_id": "DEMO-ST-05",
        "region": "South",
        "store_size": 9500.0,
        "store_format": "flagship",
        "city_tier": "tier_1",
    },
    {
        "store_id": "DEMO-ST-06",
        "region": "South",
        "store_size": 3000.0,
        "store_format": "standard",
        "city_tier": "tier_1",
    },
    {
        "store_id": "DEMO-ST-07",
        "region": "South",
        "store_size": 550.0,
        "store_format": "express",
        "city_tier": "tier_2",
    },
    {
        "store_id": "DEMO-ST-08",
        "region": "South",
        "store_size": 2600.0,
        "store_format": "standard",
        "city_tier": "tier_2",
    },
]

# Base issue templates across languages (en, hi_en/Hinglish, hi, ta/Tanglish, mr) & noise styles
_ISSUE_TEMPLATES: dict[str, list[tuple[str, str, int, SourceChannel, str]]] = {
    "Cold_Chain_Failure": [
        ("Freezer chiller #2 warm +9C dairy milk spoiling fast", "HIGH", 1, SourceChannel.STAFF_WHATSAPP, "en"),
        ("frzr #3 garam ho rha h 😡 ice cream melted completely", "HIGH", 1, SourceChannel.ONLINE_REVIEW, "hi_en"),
        ("குளிர்சாதன பெட்டி வேலை செய்யவில்லை பால் பாக்கெட்டுகள் கெட்டுவிட்டன", "HIGH", 1, SourceChannel.APP_RATING, "ta"),
        (
            "Thank you for calling Retail Care. Caller: chiller unit 1 not cooling yogurt warm",
            "HIGH",
            1,
            SourceChannel.CALL_TRANSCRIPT,
            "en",
        ),
    ],
    "Food_Safety_Allergen": [
        (
            "Biscuit box claimed nut free label par andar peanut trace mila allergy risk",
            "HIGH",
            1,
            SourceChannel.ONLINE_REVIEW,
            "hi_en",
        ),
        ("Expired paneer pack sold past expiry date sour smell ⚠️", "HIGH", 1, SourceChannel.APP_RATING, "en"),
    ],
    "Store_Hygiene_Pest": [
        ("Dirty washroom floor and foul odor near dairy rack", "HIGH", 1, SourceChannel.ONLINE_REVIEW, "en"),
        ("स्टोअरमध्ये स्वच्छता नाही आणि दुर्गंधी येत आहे", "HIGH", 1, SourceChannel.ONLINE_REVIEW, "mr"),
        ("Oil spill near vegetable crates and cockroach spotted", "HIGH", 1, SourceChannel.STAFF_WHATSAPP, "en"),
    ],
    "Staff_Misconduct": [
        (
            "Cashier shouted rude abuse at counter 2 and demanded cash extra",
            "HIGH",
            1,
            SourceChannel.CALL_TRANSCRIPT,
            "en",
        ),
        (
            "billing staff behaviour very rude aur badtameezi ki customer ke sath",
            "HIGH",
            1,
            SourceChannel.ONLINE_REVIEW,
            "hi_en",
        ),
    ],
    "Billing_POS_Failure": [
        ("POS terminal 2 stuck and UPI QR payment failed twice", "MEDIUM", 1, SourceChannel.APP_RATING, "en"),
        ("काउंटर पर यूपीआई पेमेंट बार बार फेल हो रहा है और बिलिंग बहुत धीमी है", "MEDIUM", 1, SourceChannel.ONLINE_REVIEW, "hi"),
        (
            "pos machine hang hotoy card swipe fail zhala counter 1 var",
            "MEDIUM",
            1,
            SourceChannel.STAFF_WHATSAPP,
            "mr_en",
        ),
    ],
    "Stock_Availability_Mismatch": [
        ("Staples flour & atta shelf empty before 11 AM stockout", "MEDIUM", 1, SourceChannel.STAFF_WHATSAPP, "en"),
        (
            "Rice bags aur dal shelf khali hai stock mismatch app pe dikh rha",
            "MEDIUM",
            1,
            SourceChannel.ONLINE_REVIEW,
            "hi_en",
        ),
    ],
    "Pricing_Promotion_Error": [
        (
            "Shelf tag showed 20 percent promo discount par billing counter pe full price charge kiya",
            "MEDIUM",
            1,
            SourceChannel.ONLINE_REVIEW,
            "hi_en",
        ),
        ("Promo banner expired price still displayed on biscuit aisle", "MEDIUM", 1, SourceChannel.APP_RATING, "en"),
    ],
    "App_Digital_Ordering": [
        ("Mobile app crash on checkout screen twice during UPI paymnt 😡", "MEDIUM", 1, SourceChannel.APP_RATING, "en"),
        ("App me item in stock dikhaya par order cancel ho gaya", "MEDIUM", 1, SourceChannel.ONLINE_REVIEW, "hi_en"),
    ],
    "Delivery_Packaging_Damage": [
        ("Home delivery carton crushed eggs broken seal open", "MEDIUM", 1, SourceChannel.ONLINE_REVIEW, "en"),
        ("packging torn leakage inside crate dairy box damaged", "MEDIUM", 1, SourceChannel.CALL_TRANSCRIPT, "en"),
    ],
    "General_Praise_Noise": [
        ("Quick checkout good friendly store 👍", "LOW", 0, SourceChannel.ONLINE_REVIEW, "en"),
        ("Sab theek hai nice clean store overall 😊", "LOW", 0, SourceChannel.APP_RATING, "hi_en"),
    ],
}


def build_demonstration_dataset(
    seed: int = 42,
    n_background: int = 320,
) -> tuple[list[StoreMasterRecord], list[RawRecord], list[dict[str, Any]], dict[str, Any]]:
    """Build deterministic SYNTHETIC_DEMO_ONLY records across all channels and scenarios."""
    rng = random.Random(seed)
    stores = [StoreMasterRecord(**s) for s in DEMO_STORES]
    base_ts = datetime(2026, 11, 1, 8, 0)
    horizon_end = datetime(2026, 11, 28, 22, 0)  # Clean 28-day span (Nov 1 .. Nov 28)

    records: list[RawRecord] = []
    labels: list[dict[str, Any]] = []
    seq_idx = 0

    def _add(
        *,
        store_id: str,
        channel: SourceChannel,
        ts: datetime,
        raw_text: str,
        issue_type: str,
        severity: str,
        actionable: int,
        rating: float | None = None,
        reporter_id: str | None = None,
        message_id: str | None = None,
        source_record_id: str | None = None,
        ingestion_provenance: str | None = None,
        copy_provenance_id: str | None = None,
        lang_hint: str = "en",
        scenario: str = "background",
        omit_source_record_id: bool = False,
    ) -> str:
        nonlocal seq_idx
        seq_idx += 1
        rid = f"DEMO-REC-{seq_idx:04d}"
        resolved_source_id = None if omit_source_record_id else (source_record_id or f"DEMO-SRC-{seq_idx:04d}")
        records.append(
            RawRecord(
                record_id=rid,
                source_record_id=resolved_source_id,
                source_channel=channel,
                store_id=store_id,
                timestamp=ts,
                raw_text=raw_text,
                rating=rating,
                reporter_id=reporter_id,
                message_id=message_id,
                ingestion_provenance=ingestion_provenance,
                copy_provenance_id=copy_provenance_id,
                provenance_tag=DEMO_SYNTHETIC_TAG,
                metadata={"demo_language_hint": lang_hint, "demo_scenario": scenario},
            )
        )
        labels.append(
            {
                "record_id": rid,
                "source_channel": channel.value,
                "store_id": store_id,
                "timestamp": ts.isoformat(),
                "issue_type": issue_type,
                "severity": severity,
                "actionable": actionable,
                "provenance_tag": DEMO_SYNTHETIC_TAG,
            }
        )
        return rid

    # 1. Historical & baseline background proportional roughly to store exposure across 28 days
    issue_names = list(_ISSUE_TEMPLATES.keys())
    # Ensure flagship stores generate steady non-anomalous background rate (~5x express stores)
    store_weights = [float(s["store_size"]) for s in DEMO_STORES]
    for i in range(n_background):
        day_off = (i * 27) // max(n_background - 1, 1)
        st_idx = rng.choices(range(len(DEMO_STORES)), weights=store_weights, k=1)[0]
        st = DEMO_STORES[st_idx]
        # Cycle issues balanced enough in early weeks so every head trains cleanly across all classes
        iss = issue_names[i % len(issue_names)]
        tpl_txt, sev, act, ch, lang = rng.choice(_ISSUE_TEMPLATES[iss])
        hour_off = (i * 7) % 13
        ts = base_ts + timedelta(days=day_off, hours=hour_off, minutes=(i * 11) % 60)
        rating = (
            (5.0 if iss == "General_Praise_Noise" else (1.0 if sev == "HIGH" else 2.5))
            if ch in {SourceChannel.ONLINE_REVIEW, SourceChannel.APP_RATING}
            else None
        )
        _add(
            store_id=st["store_id"],
            channel=ch,
            ts=ts,
            raw_text=f"{tpl_txt} [demo-ref #{seq_idx + 1}]",
            issue_type=iss,
            severity=sev,
            actionable=act,
            rating=rating,
            reporter_id=f"SYN-USER-{1000 + i}",
            message_id=f"SYN-MSG-{1000 + i}",
            lang_hint=lang,
            scenario="exposure_baseline_background",
        )

    # 2. Planted Scenario A: Sudden Cold-Chain burst on small express store DEMO-ST-04 (450 sq ft) in final 48h
    burst_msgs = [
        ("Freezer #2 subah se warm +9C hai doodh spoil ho raha", SourceChannel.STAFF_WHATSAPP, "hi_en"),
        ("Dairy chiller broken milk warm when picked up", SourceChannel.ONLINE_REVIEW, "en"),
        ("குளிர்சாதன பெட்டி சூடாக உள்ளது பால் கெட்டுவிட்டது", SourceChannel.APP_RATING, "ta"),
        (
            "Thank you for calling Retail Care. Caller: ice cream melted in freezer 2 at express store",
            SourceChannel.CALL_TRANSCRIPT,
            "en",
        ),
        ("Frzr #2 cooling band hai curds puffed up +10C", SourceChannel.STAFF_WHATSAPP, "hi_en"),
        ("Milk packets warm near back chiller 🥶", SourceChannel.APP_RATING, "en"),
        ("Yogurt cups bloated due to warm freezer temperature", SourceChannel.ONLINE_REVIEW, "en"),
        ("Chiller compressor humming hot +11C stock spoiling", SourceChannel.STAFF_WHATSAPP, "en"),
    ]
    for k, (txt, ch, lang) in enumerate(burst_msgs):
        _add(
            store_id="DEMO-ST-04",
            channel=ch,
            ts=horizon_end - timedelta(hours=36 - k * 4),
            raw_text=txt,
            issue_type="Cold_Chain_Failure",
            severity="HIGH",
            actionable=1,
            rating=1.0 if ch in {SourceChannel.ONLINE_REVIEW, SourceChannel.APP_RATING} else None,
            reporter_id=f"SYN-BURST-U-{k}",
            message_id=f"SYN-BURST-M-{k}",
            lang_hint=lang,
            scenario="small_store_sudden_burst",
        )

    # 3. Planted Scenario B: Gradual multi-day emerging POS/UPI failure drift on DEMO-ST-06 (South)
    drift_counts = [2, 2, 3, 3, 4, 4, 5]  # Days -6..0 ramping steadily inside final 7-day horizon
    drift_k = 0
    for d_back, cnt in enumerate(drift_counts):
        day_dt = horizon_end - timedelta(days=(6 - d_back))
        for j in range(cnt):
            drift_k += 1
            ch = [SourceChannel.APP_RATING, SourceChannel.ONLINE_REVIEW, SourceChannel.STAFF_WHATSAPP][drift_k % 3]
            txt = (
                f"POS counter {(j % 2) + 1} pe UPI QR fail aur card swipe timeout hua [drift-{drift_k}]"
                if drift_k % 2 == 0
                else f"Billing queue 25 mins slow because POS machine crashed again [drift-{drift_k}]"
            )
            _add(
                store_id="DEMO-ST-06",
                channel=ch,
                ts=day_dt.replace(hour=8 + j * 2, minute=15),
                raw_text=txt,
                issue_type="Billing_POS_Failure",
                severity="MEDIUM",
                actionable=1,
                rating=2.0 if ch in {SourceChannel.ONLINE_REVIEW, SourceChannel.APP_RATING} else None,
                reporter_id=f"SYN-DRIFT-U-{drift_k}",
                message_id=f"SYN-DRIFT-M-{drift_k}",
                lang_hint="hi_en" if drift_k % 2 == 0 else "en",
                scenario="gradual_emerging_cusum_drift",
            )

    # 4. Planted Scenario C: Vol=1 Policy-Sensitive Safety Triggers + Quoted/Denial + Clean Negation Guardrail
    _add(
        store_id="DEMO-ST-02",
        channel=SourceChannel.STAFF_WHATSAPP,
        ts=horizon_end - timedelta(hours=10),
        raw_text="Exposed live wire near chiller motor causing electric shock spark hazard ⚠️",
        issue_type="Cold_Chain_Failure",
        severity="HIGH",
        actionable=1,
        reporter_id="SYN-SAF-STAFF-1",
        message_id="SYN-SAF-M1",
        lang_hint="en",
        scenario="policy_physical_safety_vol1",
    )
    _add(
        store_id="DEMO-ST-03",
        channel=SourceChannel.ONLINE_REVIEW,
        ts=horizon_end - timedelta(hours=7),
        raw_text="Shop staff claimed no allergen risk, par biscuit pack had crushed peanuts inside causing reaction",
        issue_type="Food_Safety_Allergen",
        severity="HIGH",
        actionable=1,
        rating=1.0,
        reporter_id="SYN-SAF-CUST-2",
        message_id="SYN-SAF-M2",
        lang_hint="hi_en",
        scenario="policy_allergen_quoted_denial_vol1",
    )
    _add(
        store_id="DEMO-ST-07",
        channel=SourceChannel.CALL_TRANSCRIPT,
        ts=horizon_end - timedelta(hours=6),
        raw_text="Thank you for calling. Caller: Cashier shouted abuse and asked bribe at desk; customer felt unsafe",
        issue_type="Staff_Misconduct",
        severity="HIGH",
        actionable=1,
        reporter_id="SYN-SAF-CUST-3",
        message_id="SYN-SAF-M3",
        lang_hint="en",
        scenario="policy_staff_misconduct_hr_vol1",
    )
    # Clean negation -> must NOT trigger policy review
    _add(
        store_id="DEMO-ST-01",
        channel=SourceChannel.ONLINE_REVIEW,
        ts=horizon_end - timedelta(hours=5),
        raw_text="Store was spotless with no expired items and no allergen contamination anywhere 👍",
        issue_type="General_Praise_Noise",
        severity="LOW",
        actionable=0,
        rating=5.0,
        reporter_id="SYN-NEG-CLEAN",
        message_id="SYN-NEG-M4",
        lang_hint="en",
        scenario="policy_clean_negation_guardrail",
    )

    # 5. Planted Scenario D: Truncated long review (>400 chars triggers normalizer is_truncated)
    long_narrative = (
        "Long store visit log: "
        + " ".join(
            [
                "shelf price tag showed discount offer par billing counter pe full MRP laga aur customer care "
                "app bhi freeze ho gaya delivery crates aisle me pade the"
            ]
            * 4
        )
        + "..."
    )
    _add(
        store_id="DEMO-ST-08",
        channel=SourceChannel.ONLINE_REVIEW,
        ts=horizon_end - timedelta(hours=12),
        raw_text=long_narrative,
        issue_type="Pricing_Promotion_Error",
        severity="MEDIUM",
        actionable=1,
        rating=2.0,
        reporter_id="SYN-LONG-1",
        message_id="SYN-LONG-M1",
        lang_hint="hi_en",
        scenario="truncated_long_feedback",
    )

    # 6. Planted Scenario E: Confirmed Ingestion Duplicate, Cross-Channel Copy, Independent Identical & Duplicate Candidate
    orig_id = _add(
        store_id="DEMO-ST-05",
        channel=SourceChannel.CALL_TRANSCRIPT,
        ts=horizon_end - timedelta(hours=16),
        raw_text="Caller reported broken seal and leakage in dairy delivery box",
        issue_type="Delivery_Packaging_Damage",
        severity="MEDIUM",
        actionable=1,
        reporter_id="SYN-DUP-CALLER-1",
        message_id="SYN-CALL-ORIG",
        source_record_id="TICKET-DEMO-55",
        ingestion_provenance="demo_batch_a",
        lang_hint="en",
        scenario="dedup_origin_record",
    )
    # Confirmed duplicate (same source_record_id & ingestion_provenance)
    _add(
        store_id="DEMO-ST-05",
        channel=SourceChannel.CALL_TRANSCRIPT,
        ts=horizon_end - timedelta(hours=15, minutes=30),
        raw_text="Caller reported broken seal and leakage in dairy delivery box",
        issue_type="Delivery_Packaging_Damage",
        severity="MEDIUM",
        actionable=1,
        reporter_id="SYN-DUP-CALLER-1",
        message_id="SYN-CALL-REINGEST",
        source_record_id="TICKET-DEMO-55",
        ingestion_provenance="demo_batch_a",
        lang_hint="en",
        scenario="dedup_confirmed_ingestion_duplicate",
    )
    # Cross-channel copy referencing TICKET-DEMO-55
    _add(
        store_id="DEMO-ST-05",
        channel=SourceChannel.STAFF_WHATSAPP,
        ts=horizon_end - timedelta(hours=15),
        raw_text=f"Forwarded from ticket: Caller reported broken seal and leakage in dairy delivery box [ref {orig_id}]",
        issue_type="Delivery_Packaging_Damage",
        severity="MEDIUM",
        actionable=1,
        reporter_id="SYN-STAFF-FWD",
        message_id="SYN-WA-FWD",
        copy_provenance_id="TICKET-DEMO-55",
        lang_hint="en",
        scenario="dedup_cross_channel_copy",
    )
    # Two INDEPENDENT identical complaints (distinct reporter_id & message_id -> BOTH preserved!)
    _add(
        store_id="DEMO-ST-01",
        channel=SourceChannel.APP_RATING,
        ts=horizon_end - timedelta(hours=9),
        raw_text="Checkout coupon missing on app order",
        issue_type="App_Digital_Ordering",
        severity="MEDIUM",
        actionable=1,
        rating=2.0,
        reporter_id="SYN-IND-USER-A",
        message_id="SYN-IND-MSG-A",
        lang_hint="en",
        scenario="dedup_independent_identical_a",
    )
    _add(
        store_id="DEMO-ST-01",
        channel=SourceChannel.APP_RATING,
        ts=horizon_end - timedelta(hours=8, minutes=30),
        raw_text="Checkout coupon missing on app order",
        issue_type="App_Digital_Ordering",
        severity="MEDIUM",
        actionable=1,
        rating=2.0,
        reporter_id="SYN-IND-USER-B",
        message_id="SYN-IND-MSG-B",
        lang_hint="en",
        scenario="dedup_independent_identical_b",
    )
    # Two anonymous identical complaints WITHOUT reporter_id/message_id -> second becomes DUPLICATE_CANDIDATE
    _add(
        store_id="DEMO-ST-02",
        channel=SourceChannel.ONLINE_REVIEW,
        ts=horizon_end - timedelta(hours=4),
        raw_text="Flour packets out of stock on shelf 4",
        issue_type="Stock_Availability_Mismatch",
        severity="MEDIUM",
        actionable=1,
        rating=2.0,
        reporter_id=None,
        message_id=None,
        omit_source_record_id=True,
        lang_hint="en",
        scenario="dedup_anonymous_candidate_1",
    )
    _add(
        store_id="DEMO-ST-02",
        channel=SourceChannel.ONLINE_REVIEW,
        ts=horizon_end - timedelta(hours=3),
        raw_text="Flour packets out of stock on shelf 4",
        issue_type="Stock_Availability_Mismatch",
        severity="MEDIUM",
        actionable=1,
        rating=2.0,
        reporter_id=None,
        message_id=None,
        omit_source_record_id=True,
        lang_hint="en",
        scenario="dedup_anonymous_candidate_2",
    )

    ch_dist = dict(sorted(Counter(r.source_channel.value for r in records).items()))
    lang_dist = dict(sorted(Counter(str(r.metadata.get("demo_language_hint", "en")) for r in records).items()))
    scen_dist = dict(sorted(Counter(str(r.metadata.get("demo_scenario", "background")) for r in records).items()))

    manifest = {
        "provenance_tag": DEMO_SYNTHETIC_TAG,
        "synthetic_warning": (
            "SYNTHETIC_DEMO_ONLY: Fictional demonstration dataset generated deterministically for pipeline/UI testing. "
            "Does NOT represent real stores, real customers, or organiser Round 2 RT-05 evaluation ground truth."
        ),
        "intended_usage": "End-to-end local demonstration, automated CI verification, and UI control-room walkthroughs.",
        "seed": seed,
        "record_count": len(records),
        "store_count": len(stores),
        "date_range": {
            "start": min(r.timestamp for r in records).isoformat(),
            "end": max(r.timestamp for r in records).isoformat(),
        },
        "channel_distribution": ch_dist,
        "language_distribution": lang_dist,
        "planted_scenarios": scen_dist,
        "determinism_vs_statistical_simulation": {
            "deterministic_components": [
                "Fixture generation (`random.Random(seed)`), normalisation, exact deduplication, and safety policy rules",
                "TF-IDF + Logistic Regression feature extraction, chronological Platt calibration, and 5-team routing",
            ],
            "seeded_statistical_simulation": [
                "Horizon max-CUSUM p-values (`calibrate_horizon_pvalues_monte_carlo` with fixed `seed = cfg.eval['random_seed']`) and Negative Binomial rolling burst p-values",
            ],
        },
    }
    return stores, records, labels, manifest


def write_and_optionally_run_demo(
    output_dir: str | Path = "outputs/demo",
    *,
    seed: int = 42,
    n_background: int = 320,
    run_pipeline: bool = False,
    config_dir: str | Path = "configs",
) -> dict[str, Any]:
    """Write deterministic demo files cleanly into `output_dir` and optionally run Level 1 pipeline."""
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    stores, records, labels, manifest = build_demonstration_dataset(seed=seed, n_background=n_background)

    store_csv = out_dir / "demo_store_master.csv"
    with store_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["store_id", "region", "store_size", "store_format", "city_tier"])
        w.writeheader()
        for s in stores:
            w.writerow(
                {
                    "store_id": s.store_id,
                    "region": s.region,
                    "store_size": s.store_size,
                    "store_format": s.store_format,
                    "city_tier": s.city_tier,
                }
            )

    fb_rows = [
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
        for r in records
    ]
    fb_schema = {
        "record_id": pl.String,
        "source_record_id": pl.String,
        "source_channel": pl.String,
        "store_id": pl.String,
        "timestamp": pl.String,
        "raw_text": pl.String,
        "rating": pl.Float64,
        "reporter_id": pl.String,
        "message_id": pl.String,
        "ingestion_provenance": pl.String,
        "copy_provenance_id": pl.String,
        "provenance_tag": pl.String,
    }
    fb_pq = out_dir / "demo_feedback.parquet"
    fb_csv = out_dir / "demo_feedback.csv"
    fb_df = pl.DataFrame(fb_rows, schema=fb_schema)
    fb_df.write_parquet(fb_pq)
    fb_df.write_csv(fb_csv)

    lbl_csv = out_dir / "demo_integration_labels.csv"
    with lbl_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(
            fh,
            fieldnames=[
                "record_id",
                "source_channel",
                "store_id",
                "timestamp",
                "issue_type",
                "severity",
                "actionable",
                "provenance_tag",
            ],
        )
        w.writeheader()
        w.writerows(labels)

    pipeline_summary: dict[str, Any] | None = None
    if run_pipeline:
        cfg = load_configs(config_dir)
        norm_records = normalize_batch(records)
        dedups = deduplicate_exact(records, norm_records)
        splits = build_leakage_free_splits(
            records,
            dedups,
            stores,
            chrono_train_frac=float(cfg.eval["splits"]["chronological_train_fraction"]),
            chrono_val_frac=float(cfg.eval["splits"]["chronological_val_fraction"]),
            leave_store_out_frac=float(cfg.eval["splits"]["leave_store_out_fraction"]),
            seed=int(cfg.eval.get("random_seed", 42)),
        )
        train_ids = set(splits.chrono_train_ids)
        lbl_by_id = {x["record_id"]: x for x in labels}
        norm_by_id = {n.record_id: n for n in norm_records}
        train_raw = [r for r in records if r.record_id in train_ids]
        demo_model_path = out_dir / "demo_level1_model.joblib"

        bundle = train_level1_baseline(
            norm_records=[norm_by_id[r.record_id] for r in train_raw],
            raw_records=train_raw,
            issue_labels=[lbl_by_id[r.record_id]["issue_type"] for r in train_raw],
            severity_labels=[lbl_by_id[r.record_id]["severity"] for r in train_raw],
            actionable_labels=[lbl_by_id[r.record_id]["actionable"] for r in train_raw],
            taxonomy_cfg=cfg.taxonomy,
            model_cfg=cfg.model,
            heldout_store_ids=splits.heldout_store_ids,
            save_path=demo_model_path,
        )
        pipe_out_dir = out_dir / "pipeline_outputs"
        res = run_level1_pipeline(
            raw_records=records,
            stores=stores,
            cfg=cfg,
            model_bundle=bundle,
            heldout_store_ids=splits.heldout_store_ids,
            output_dir=pipe_out_dir,
        )
        pipeline_summary = {
            "provenance_tag": DEMO_SYNTHETIC_TAG,
            "model_artifact": str(demo_model_path),
            "n_raw_records": res["n_raw_records"],
            "n_normalized": res["n_normalized"],
            "n_dedup_eligible": res["n_dedup_eligible"],
            "n_policy_alerts": res["n_policy_alerts"],
            "n_anomaly_hypotheses": res["n_anomaly_hypotheses"],
            "n_escalations": res["n_escalations"],
            "brief_paths": res["brief_paths"],
            "total_runtime_seconds": round(float(res["total_runtime_seconds"]), 4),
        }
        (pipe_out_dir / "demo_pipeline_summary.json").write_text(
            json.dumps(pipeline_summary, indent=2), encoding="utf-8"
        )
        manifest["pipeline_run"] = pipeline_summary

    manifest_path = out_dir / "DEMO_MANIFEST.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    return {
        "output_dir": str(out_dir),
        "manifest_path": str(manifest_path),
        "feedback_parquet": str(fb_pq),
        "feedback_csv": str(fb_csv),
        "store_master_csv": str(store_csv),
        "labels_csv": str(lbl_csv),
        "manifest": manifest,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate SYNTHETIC_DEMO_ONLY retail feedback package.")
    parser.add_argument("--output-dir", default="outputs/demo")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--n-background", type=int, default=320)
    parser.add_argument("--config-dir", default="configs")
    parser.add_argument(
        "--run-pipeline",
        action="store_true",
        help="Also train synthetic demo baseline and run full Level 1 pipeline + PDF export.",
    )
    args = parser.parse_args()

    res = write_and_optionally_run_demo(
        output_dir=args.output_dir,
        seed=args.seed,
        n_background=args.n_background,
        run_pipeline=args.run_pipeline,
        config_dir=args.config_dir,
    )
    print(json.dumps(res["manifest"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
