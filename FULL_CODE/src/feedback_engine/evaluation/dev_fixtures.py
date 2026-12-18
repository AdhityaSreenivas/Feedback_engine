"""Explicitly tagged SYNTHETIC_DEV_ONLY fixtures for local integration testing only.

NEVER mix records produced here into real-world or organiser validation metrics.
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta

from feedback_engine.contracts import RawRecord, SourceChannel, StoreMasterRecord


def build_synthetic_dev_fixture(seed: int = 42) -> tuple[list[StoreMasterRecord], list[RawRecord], list[dict]]:
    """Generate a tiny deterministic synthetic fixture spanning 4 channels and 4 languages.

    Returns:
        (stores, raw_records, dev_fixture_labels)
        All records carry provenance_tag="SYNTHETIC_DEV_ONLY".
    """
    rng = random.Random(seed)
    stores = [
        StoreMasterRecord(
            store_id="S-01", region="West", store_size=10000.0, store_format="flagship", city_tier="tier_1"
        ),
        StoreMasterRecord(
            store_id="S-02", region="West", store_size=6000.0, store_format="supermarket", city_tier="tier_1"
        ),
        StoreMasterRecord(
            store_id="S-03", region="West", store_size=1200.0, store_format="express", city_tier="tier_2"
        ),
        StoreMasterRecord(
            store_id="S-04", region="West", store_size=1000.0, store_format="express", city_tier="tier_3"
        ),
        StoreMasterRecord(
            store_id="S-05", region="South", store_size=8000.0, store_format="flagship", city_tier="tier_1"
        ),
        StoreMasterRecord(
            store_id="S-06", region="South", store_size=1500.0, store_format="express", city_tier="tier_2"
        ),
    ]

    templates = [
        (
            "Billing_POS_Failure",
            "MEDIUM",
            1,
            SourceChannel.ONLINE_REVIEW,
            "UPI scanner failed twice at billing counter 2",
            2.0,
        ),
        ("Billing_POS_Failure", "MEDIUM", 1, SourceChannel.APP_RATING, "billing queue took 25 mins, pos hang", 2.0),
        ("Stock_Availability_Mismatch", "MEDIUM", 1, SourceChannel.STAFF_WHATSAPP, "chlr milk oot on shelf B1", None),
        (
            "Stock_Availability_Mismatch",
            "MEDIUM",
            1,
            SourceChannel.CALL_TRANSCRIPT,
            "Thank you for calling support. Customer: shelf empty for butter.",
            None,
        ),
        ("Cold_Chain_Failure", "MEDIUM", 1, SourceChannel.STAFF_WHATSAPP, "chlr #1 temp slightly warm 6C", None),
        ("Cold_Chain_Failure", "HIGH", 1, SourceChannel.APP_RATING, "ice cream melted inside box", 1.0),
        (
            "Pricing_Promotion_Error",
            "MEDIUM",
            1,
            SourceChannel.ONLINE_REVIEW,
            "shelf price Rs 120 billed Rs 150 at checkout",
            2.0,
        ),
        ("App_Digital_Ordering", "MEDIUM", 1, SourceChannel.APP_RATING, "app checkout crashing on payment screen", 1.0),
        (
            "Delivery_Packaging_Damage",
            "MEDIUM",
            1,
            SourceChannel.CALL_TRANSCRIPT,
            "Caller: curd packet leaked inside delivery bag.",
            None,
        ),
        (
            "General_Praise_Noise",
            "LOW",
            0,
            SourceChannel.ONLINE_REVIEW,
            "good store polite billing overall happy 👍",
            5.0,
        ),
        ("General_Praise_Noise", "LOW", 0, SourceChannel.APP_RATING, "worst experience ever", 1.0),
    ]

    base_dt = datetime(2026, 11, 1, 9, 0, 0)
    raw_records: list[RawRecord] = []
    labels: list[dict] = []
    idx = 0

    # 21 days of sparse historical background chatter scaled roughly by store size
    for day in range(21):
        day_dt = base_dt + timedelta(days=day)
        for st in stores:
            n_msgs = max(1, int(round((st.store_size / 4000.0) * rng.uniform(0.8, 1.8))))
            for _ in range(n_msgs):
                iss, sev, act, ch, txt, rating = rng.choice(templates)
                idx += 1
                rid = f"DEV-{idx:05d}"
                ts = day_dt + timedelta(hours=rng.randint(1, 11), minutes=rng.randint(0, 59))
                raw_records.append(
                    RawRecord(
                        record_id=rid,
                        source_record_id=f"SRC-{idx:05d}",
                        source_channel=ch,
                        store_id=st.store_id,
                        timestamp=ts,
                        raw_text=txt,
                        rating=rating,
                        reporter_id=f"REP-{rng.randint(100, 999)}",
                        message_id=f"MSG-{idx:05d}",
                        provenance_tag="SYNTHETIC_DEV_ONLY",
                    )
                )
                labels.append(
                    {
                        "record_id": rid,
                        "issue_type": iss,
                        "severity": sev,
                        "actionable": act,
                        "policy_expected": False,
                    }
                )

    # Inject a synthetic emerging small-store Cold_Chain spike at S-04 over last 3 days (code-mixed)
    spike_msgs = [
        (SourceChannel.STAFF_WHATSAPP, "frzr #2 garam ho raha h temp +9C", "REP-STAFF-04"),
        (SourceChannel.APP_RATING, "ice cream melted completely inside pack 😡", "REP-CUST-401"),
        (
            SourceChannel.CALL_TRANSCRIPT,
            "Thank you for calling. Caller: doodh packet kharab nikla from S-04.",
            "REP-CUST-402",
        ),
        (SourceChannel.ONLINE_REVIEW, "paal keduthu pochu freezer warm at store", "REP-CUST-403"),
    ]
    for offset_h, (ch, txt, rep_id) in enumerate(spike_msgs):
        idx += 1
        rid = f"DEV-{idx:05d}"
        ts = base_dt + timedelta(days=19, hours=offset_h * 8 + 2)
        raw_records.append(
            RawRecord(
                record_id=rid,
                source_record_id=f"SRC-{idx:05d}",
                source_channel=ch,
                store_id="S-04",
                timestamp=ts,
                raw_text=txt,
                rating=1.0 if ch in {SourceChannel.APP_RATING, SourceChannel.ONLINE_REVIEW} else None,
                reporter_id=rep_id,
                message_id=f"MSG-{idx:05d}",
                provenance_tag="SYNTHETIC_DEV_ONLY",
            )
        )
        labels.append(
            {
                "record_id": rid,
                "issue_type": "Cold_Chain_Failure",
                "severity": "HIGH",
                "actionable": 1,
                "policy_expected": False,
            }
        )

    # Inject a volume=1 allergen policy trigger at S-06 (South)
    idx += 1
    rid = f"DEV-{idx:05d}"
    raw_records.append(
        RawRecord(
            record_id=rid,
            source_record_id=f"SRC-{idx:05d}",
            source_channel=SourceChannel.ONLINE_REVIEW,
            store_id="S-06",
            timestamp=base_dt + timedelta(days=20, hours=10),
            raw_text="Shop claimed no allergen risk, but pack contains peanuts without label",
            rating=1.0,
            reporter_id="REP-CUST-601",
            message_id=f"MSG-{idx:05d}",
            provenance_tag="SYNTHETIC_DEV_ONLY",
        )
    )
    labels.append(
        {
            "record_id": rid,
            "issue_type": "Food_Safety_Allergen",
            "severity": "HIGH",
            "actionable": 1,
            "policy_expected": True,
        }
    )

    return stores, raw_records, labels
