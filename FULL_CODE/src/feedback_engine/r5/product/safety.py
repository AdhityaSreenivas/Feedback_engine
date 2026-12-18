"""Second-opinion safety lexicon for the P1 queue.

The existing deterministic guardrail (``feedback_engine.policy.guardrail`` with ``configs/safety_lexicons.yaml``:
physical safety, allergens, hygiene, staff misconduct; negation, denial and hypothetical handling) is run on each
record's text. It never changes a prediction. It adds a ``lexicon_categories`` column to the P1 queue and surfaces
records the lexicon matches but the classifier did not put in P1, as *possible* items for a person to look at.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import pandas as pd
import yaml

from ...contracts.schemas import NormalizedRecord, SourceChannel
from ...policy.guardrail import evaluate_policy_batch

LEXICON_PATH = Path(__file__).resolve().parents[4] / "configs" / "safety_lexicons.yaml"
_CHANNEL = {
    "in_app": SourceChannel.APP_RATING,
    "online_review": SourceChannel.ONLINE_REVIEW,
    "call_centre_ticket": SourceChannel.CALL_TRANSCRIPT,
    "staff_shift_note": SourceChannel.STAFF_WHATSAPP,
}


@lru_cache(maxsize=1)
def _lexicon(path: str = str(LEXICON_PATH)) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def lexicon_categories(records: pd.DataFrame) -> pd.Series:
    """Matched guardrail categories per record (';'-joined; empty when none), aligned to ``records.index``."""
    if records.empty:
        return pd.Series([], index=records.index, dtype=str)
    norm = [
        NormalizedRecord(
            record_id=str(r.feedback_id),
            source_channel=_CHANNEL.get(r.channel, SourceChannel.ONLINE_REVIEW),
            store_id=str(r.store_id or "UNKNOWN"),
            timestamp=r.created_at,
            raw_text=str(r.text),
            norm_text=str(r.text).lower(),
            char_length=len(str(r.text)),
            token_length=len(str(r.text).split()),
        )
        for r in records.itertuples()
    ]
    alerts = evaluate_policy_batch(norm, _lexicon())
    return pd.Series(
        [";".join(a.matched_categories) if a.policy_flag else "" for a in alerts], index=records.index, dtype=str
    )
