"""Four-channel ingestion package."""

from .loader import (
    persist_raw_artifacts,
    read_tabular_file,
    validate_raw_records,
    validate_store_master,
)
from .readiness import (
    SYNTHETIC_PROVENANCE_TAGS,
    Round2ValidationResult,
    is_synthetic_provenance,
    validate_provenance_separation,
    validate_round2_dataset,
)

__all__ = [
    "SYNTHETIC_PROVENANCE_TAGS",
    "Round2ValidationResult",
    "is_synthetic_provenance",
    "persist_raw_artifacts",
    "read_tabular_file",
    "validate_provenance_separation",
    "validate_raw_records",
    "validate_round2_dataset",
    "validate_store_master",
]
