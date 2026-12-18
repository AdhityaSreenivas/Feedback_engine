"""Product settings. Every threshold the briefs and queues use lives here, with its default."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass(frozen=True)
class ProductConfig:
    """Brief and queue settings: severity weights, trend thresholds, top-N, quotes, safety review target."""

    severity_weights: dict = field(default_factory=lambda: {"low": 1.0, "medium": 2.0, "high": 4.0, "critical": 8.0})
    trend_up: float = 0.20  # rate rose by more than this share -> up arrow
    trend_down: float = 0.20  # rate fell by more than this share -> down arrow
    top_n: int = 5
    quotes_per_issue: int = 2
    quote_chars: int = 150
    # Our configurable product recommendation, NOT an organiser SLA.
    safety_review_target: str = "same day"

    def to_dict(self) -> dict:
        return asdict(self)
