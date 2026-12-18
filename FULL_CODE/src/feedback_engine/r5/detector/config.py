"""Detector parameters. Every threshold lives here with a default; nothing is tuned on the public incident."""

from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class DetectorConfig:
    """Every detector setting; defaults are the bench-selected, held-out-confirmed configuration.

    On site, change a value in ``FULL_CODE/configs/r5/detector.json`` (read by ``detect.py`` and the dashboard)
    rather than here; a test keeps that file equal to these defaults until someone edits it.
    """

    # Budget and evidence
    max_flags_per_week: int = 3  # organiser budget: <= 3 per week on average keeps the flood factor at 1
    min_evidence: int = 2  # cited records needed (organiser rule)
    # Issue-type probability for a record to count as evidence (Phase 3.1, novel-text bench).
    evidence_min_confidence: float = 0.5
    # Candidates below this score are never flagged. 4.0 since the final audit: tied on tuning seeds 1-36 and on
    # fresh seeds 3001-3036 with fewer flags (experiments/r5/audit/min_score_*.json).
    min_score: float = 4.0

    # Expected counts: footfall exposure x chain rate of the type, shrunk to the store's own history
    baseline_weeks: int = 8  # prior weeks used for rates and history (as the organiser's naive rule)
    prior_strength_weeks: float = 4.0  # Gamma prior weight, in weeks of evidence, toward the chain expectation
    min_expected: float = 0.05  # floor on a store's expected weekly count

    # Signal mix
    cusum_weight: float = 0.5  # weight of the two-week ramp term
    chain_downweight: float = 1.0  # soft down-weight per log10 unit of chain-wide excess (never zeroes a score)
    material_excess_ratio: float = 3.0  # store excess (vs own baseline) this many times the chain-wide ratio...
    material_excess_min: float = 2.0  # ...and at least this many records above baseline -> no chain down-weight
    channel_bonus: float = 0.3  # per extra distinct channel among the week's records
    day_spread_bonus: float = 0.15  # per extra distinct day among the week's records
    corroboration_cap: float = 1.0
    safety_boost: float = 0.0  # score multiplier bonus for types whose taxonomy severity floor is high or critical

    # Repeat flags for an already-flagged store x type
    open_weeks: int = 4  # a store x type flagged within this many weeks counts as open
    # A repeat needs at least this multiple of the evidence count at the last flag...
    repeat_strength_factor: float = 1.5
    repeat_min_increase: int = 2  # ...and at least this many more records

    def to_dict(self) -> dict:
        """All settings as a plain dict."""
        return asdict(self)
