"""Identity-aware exact deduplication module (Level 1 core).

Rules:
1. Never automatically merge two independent customers/reporters merely because
   their text matches.
2. Confirmed duplicate removal requires reliable source/message/reporter identity
   or explicit copy/forwarding provenance.
3. Same-channel identical text within 72h lacking reporter/message identity is flagged
   as DUPLICATE_CANDIDATE (duplicate_candidate_flag=True) and kept eligible for counting
   so genuine independent complaints are not silently dropped.
4. Preserve all original source records and record_id -> canonical_record_id mappings.
"""

from __future__ import annotations

import hashlib
from datetime import timedelta
from feedback_engine.contracts import (
    DeduplicationResult,
    DedupStatus,
    NormalizedRecord,
    RawRecord,
)


def _text_hash(text: str) -> str:
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()


def deduplicate_exact(
    raw_records: list[RawRecord],
    normalized_records: list[NormalizedRecord],
    window_hours: int = 72,
) -> list[DeduplicationResult]:
    """Run identity-aware exact duplicate and cross-channel copy checks."""
    norm_by_id = {n.record_id: n for n in normalized_records}
    ordered = sorted(raw_records, key=lambda r: (r.timestamp, r.record_id))
    window = timedelta(hours=window_hours)

    # Pre-index all known primary identifiers so explicit copy_provenance_id links
    # resolve regardless of timestamp ordering.
    known_primary_ids: set[str] = set()
    for r in ordered:
        known_primary_ids.add(r.record_id)
        if r.source_record_id:
            known_primary_ids.add(r.source_record_id)
        if r.message_id:
            known_primary_ids.add(r.message_id)

    # First pass registers primary non-copy records if a copy precedes them chronologically
    id_to_canonical: dict[str, str] = {}
    for r in ordered:
        if not (r.copy_provenance_id and r.copy_provenance_id in known_primary_ids):
            id_to_canonical.setdefault(r.record_id, r.record_id)
            if r.source_record_id:
                id_to_canonical.setdefault(r.source_record_id, r.record_id)
            if r.message_id:
                id_to_canonical.setdefault(r.message_id, r.record_id)

    # Indexes for provenance and identity matching
    seen_msg_key: dict[tuple[str, str, str], str] = {}
    seen_prov_key: dict[tuple[str, str], str] = {}
    # Store recent records by (store_id, channel, text_hash)
    recent_by_text: dict[tuple[str, str, str], list[RawRecord]] = {}
    group_members: dict[str, list[str]] = {}
    interim: list[dict] = []

    for rec in ordered:
        norm = norm_by_id[rec.record_id]
        thash = _text_hash(norm.norm_text)
        ch = rec.source_channel.value

        # 1. Cross-channel or ingestion confirmed copy via explicit copy_provenance_id
        if rec.copy_provenance_id and rec.copy_provenance_id in id_to_canonical:
            canon = id_to_canonical[rec.copy_provenance_id]
            status = DedupStatus.CROSS_CHANNEL_COPY
            eligible = False
            cand_flag = False
            reason = f"Explicit copy_provenance_id links to {rec.copy_provenance_id}"
        # 2. Confirmed ingestion duplicate via same (store, channel, message_id)
        elif rec.message_id and (rec.store_id, ch, rec.message_id) in seen_msg_key:
            canon = seen_msg_key[(rec.store_id, ch, rec.message_id)]
            status = DedupStatus.CONFIRMED_DUPLICATE
            eligible = False
            cand_flag = False
            reason = f"Matching message_id={rec.message_id} in same store & channel"
        # 3. Confirmed ingestion duplicate via same (source_record_id, ingestion_provenance)
        elif (
            rec.source_record_id
            and rec.ingestion_provenance
            and (rec.source_record_id, rec.ingestion_provenance) in seen_prov_key
        ):
            canon = seen_prov_key[(rec.source_record_id, rec.ingestion_provenance)]
            status = DedupStatus.CONFIRMED_DUPLICATE
            eligible = False
            cand_flag = False
            reason = "Matching source_record_id and ingestion_provenance"
        else:
            # 4. Check same-store, same-channel identical normalized text within window
            bucket_key = (rec.store_id, ch, thash)
            prior_matches = [
                p for p in recent_by_text.get(bucket_key, [])
                if (rec.timestamp - p.timestamp) <= window
            ]

            matched_same_reporter = None
            has_distinct_identity = False
            for prior in prior_matches:
                if rec.reporter_id and prior.reporter_id:
                    if rec.reporter_id == prior.reporter_id:
                        matched_same_reporter = prior
                        break
                    else:
                        has_distinct_identity = True
                elif rec.message_id and prior.message_id and rec.message_id != prior.message_id:
                    has_distinct_identity = True
                elif rec.source_record_id and prior.source_record_id and rec.source_record_id != prior.source_record_id:
                    has_distinct_identity = True

            if matched_same_reporter is not None:
                canon = id_to_canonical[matched_same_reporter.record_id]
                status = DedupStatus.CONFIRMED_DUPLICATE
                eligible = False
                cand_flag = False
                reason = f"Same reporter_id={rec.reporter_id} repeated identical text within {window_hours}h"
            elif prior_matches and has_distinct_identity:
                canon = rec.record_id
                status = DedupStatus.INDEPENDENT_IDENTICAL
                eligible = True
                cand_flag = False
                reason = "Identical text from distinct reporter/message identity; preserved as independent report"
            elif prior_matches:
                # Lacks reporter_id & message_id verification -> flag candidate, do NOT auto-drop
                canon = rec.record_id
                status = DedupStatus.DUPLICATE_CANDIDATE
                eligible = True
                cand_flag = True
                reason = (
                    f"Same-channel identical text within {window_hours}h without verifying "
                    "reporter_id/message_id; flagged as candidate and kept eligible"
                )
            else:
                canon = rec.record_id
                status = DedupStatus.UNIQUE
                eligible = True
                cand_flag = False
                reason = "Unique record"

        # Register provenance & lookups for canonical or original record
        id_to_canonical[rec.record_id] = canon
        if rec.source_record_id:
            id_to_canonical.setdefault(rec.source_record_id, canon)
        if rec.message_id:
            seen_msg_key.setdefault((rec.store_id, ch, rec.message_id), canon)
            id_to_canonical.setdefault(rec.message_id, canon)
        if rec.source_record_id and rec.ingestion_provenance:
            seen_prov_key.setdefault((rec.source_record_id, rec.ingestion_provenance), canon)

        recent_by_text.setdefault((rec.store_id, ch, thash), []).append(rec)
        group_members.setdefault(canon, []).append(rec.record_id)

        interim.append(
            {
                "record_id": rec.record_id,
                "canonical_record_id": canon,
                "dedup_group_id": f"DG-{canon}",
                "dedup_status": status,
                "duplicate_candidate_flag": cand_flag,
                "eligible_for_counting": eligible,
                "reason": reason,
            }
        )

    results = [
        DeduplicationResult(
            record_id=item["record_id"],
            canonical_record_id=item["canonical_record_id"],
            dedup_group_id=item["dedup_group_id"],
            source_record_ids=list(group_members[item["canonical_record_id"]]),
            dedup_status=item["dedup_status"],
            duplicate_candidate_flag=item["duplicate_candidate_flag"],
            eligible_for_counting=item["eligible_for_counting"],
            reason=item["reason"],
        )
        for item in interim
    ]
    return results
