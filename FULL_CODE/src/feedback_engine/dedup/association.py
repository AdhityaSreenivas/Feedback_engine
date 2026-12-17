"""Level 3 stretch module placeholder for semantic incident association.

Explicitly disabled in Level 1 so core deliverables do not depend on Level 3 features.
"""

from __future__ import annotations

from feedback_engine.contracts import NormalizedRecord


def associate_incidents_level3(
    records: list[NormalizedRecord],
    enabled: bool = False,
) -> None:
    """Disabled stub for Level 3 multilingual-e5-small semantic incident clustering."""
    if not enabled:
        raise RuntimeError(
            "Level 3 semantic incident association is disabled in Level 1. "
            "Complete and validate Levels 1 and 2 before enabling."
        )
    raise NotImplementedError("Level 3 semantic association is planned for a future milestone.")
