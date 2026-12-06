"""Four-channel ingestion package."""

from .loader import (
    persist_raw_artifacts,
    read_tabular_file,
    validate_raw_records,
    validate_store_master,
)
from .readiness import (
    Round2ValidationResult,
    SYNTHETIC_PROVENANCE_TAGS,
    is_synthetic_provenance,
    validate_provenance_separation,
    validate_round2_dataset,
)

__all__ = [
    "Round2ValidationResult",
    "SYNTHETIC_PROVENANCE_TAGS",
    "is_synthetic_provenance",
    "persist_raw_artifacts",
    "read_tabular_file",
    "validate_provenance_separation",
    "validate_raw_records",
    "validate_round2_dataset",
    "validate_store_master",
]
