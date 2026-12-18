"""Test Suites 9 & 10: Identity-aware exact deduplication & identical independent report preservation."""

from datetime import datetime, timedelta

from feedback_engine.contracts import DedupStatus, RawRecord, SourceChannel
from feedback_engine.dedup import deduplicate_exact
from feedback_engine.normalisation import normalize_batch


def _rec(
    rid: str,
    text: str,
    ts: datetime,
    channel: SourceChannel = SourceChannel.ONLINE_REVIEW,
    store: str = "S-01",
    reporter: str | None = None,
    msg_id: str | None = None,
    src_id: str | None = None,
    ing_prov: str | None = None,
    copy_prov: str | None = None,
) -> RawRecord:
    return RawRecord(
        record_id=rid,
        source_record_id=src_id,
        source_channel=channel,
        store_id=store,
        timestamp=ts,
        raw_text=text,
        reporter_id=reporter,
        message_id=msg_id,
        ingestion_provenance=ing_prov,
        copy_provenance_id=copy_prov,
    )


def test_independent_customers_with_identical_text_are_both_preserved():
    t0 = datetime(2026, 11, 10, 10, 0)
    r1 = _rec("R1", "Ice cream melted", t0, reporter="CUST-A", msg_id="M1")
    r2 = _rec("R2", "Ice cream melted", t0 + timedelta(hours=2), reporter="CUST-B", msg_id="M2")
    norms = normalize_batch([r1, r2])
    res = {x.record_id: x for x in deduplicate_exact([r1, r2], norms)}

    assert res["R1"].dedup_status == DedupStatus.UNIQUE
    assert res["R1"].eligible_for_counting is True
    assert res["R2"].dedup_status == DedupStatus.INDEPENDENT_IDENTICAL
    assert res["R2"].eligible_for_counting is True
    assert res["R2"].duplicate_candidate_flag is False


def test_confirmed_duplicates_via_message_id_or_same_reporter_and_cross_channel_copy():
    t0 = datetime(2026, 11, 10, 10, 0)
    # Ingestion duplicate via message_id
    r1 = _rec("R1", "Freezer warm", t0, reporter="CUST-A", msg_id="MSG-99")
    r2 = _rec("R2", "Freezer warm", t0 + timedelta(minutes=5), reporter="CUST-A", msg_id="MSG-99")
    # Same reporter repeating within 72h with different msg_id
    r3 = _rec("R3", "Freezer warm", t0 + timedelta(hours=5), reporter="CUST-A", msg_id="MSG-100")
    # Explicit cross-channel forwarded copy
    r4 = _rec("R4", "Fwd: Freezer warm", t0 + timedelta(hours=6), channel=SourceChannel.STAFF_WHATSAPP, copy_prov="R1")

    recs = [r1, r2, r3, r4]
    res = {x.record_id: x for x in deduplicate_exact(recs, normalize_batch(recs))}

    assert res["R1"].eligible_for_counting is True
    assert res["R2"].dedup_status == DedupStatus.CONFIRMED_DUPLICATE
    assert res["R2"].eligible_for_counting is False
    assert res["R3"].dedup_status == DedupStatus.CONFIRMED_DUPLICATE
    assert res["R3"].eligible_for_counting is False
    assert res["R4"].dedup_status == DedupStatus.CROSS_CHANNEL_COPY
    assert res["R4"].eligible_for_counting is False
    assert set(res["R1"].source_record_ids) == {"R1", "R2", "R3", "R4"}


def test_ambiguous_identical_text_without_identity_flagged_as_candidate_not_dropped():
    t0 = datetime(2026, 11, 10, 10, 0)
    r1 = _rec("R1", "Milk spoiled", t0)
    r2 = _rec("R2", "Milk spoiled", t0 + timedelta(hours=3))
    res = {x.record_id: x for x in deduplicate_exact([r1, r2], normalize_batch([r1, r2]))}

    assert res["R2"].dedup_status == DedupStatus.DUPLICATE_CANDIDATE
    assert res["R2"].duplicate_candidate_flag is True
    assert res["R2"].eligible_for_counting is True


def test_cross_channel_unlinked_reports_are_not_merged():
    t0 = datetime(2026, 11, 10, 10, 0)
    r1 = _rec("R1", "Freezer broken", t0, channel=SourceChannel.APP_RATING)
    r2 = _rec("R2", "Freezer broken", t0 + timedelta(hours=1), channel=SourceChannel.STAFF_WHATSAPP)
    res = {x.record_id: x for x in deduplicate_exact([r1, r2], normalize_batch([r1, r2]))}

    assert res["R1"].eligible_for_counting is True
    assert res["R2"].eligible_for_counting is True
    assert res["R2"].dedup_status == DedupStatus.UNIQUE


def test_out_of_order_copy_provenance_links_cleanly():
    t0 = datetime(2026, 11, 10, 10, 0)
    # Copy has an earlier timestamp than original record R_ORIG
    r_copy = _rec("R_COPY", "Fwd: Freezer warm", t0, channel=SourceChannel.STAFF_WHATSAPP, copy_prov="R_ORIG")
    r_orig = _rec("R_ORIG", "Freezer warm", t0 + timedelta(minutes=10), channel=SourceChannel.ONLINE_REVIEW)
    res = {x.record_id: x for x in deduplicate_exact([r_copy, r_orig], normalize_batch([r_copy, r_orig]))}

    assert res["R_ORIG"].eligible_for_counting is True
    assert res["R_COPY"].dedup_status == DedupStatus.CROSS_CHANNEL_COPY
    assert res["R_COPY"].canonical_record_id == "R_ORIG"
    assert res["R_COPY"].eligible_for_counting is False
