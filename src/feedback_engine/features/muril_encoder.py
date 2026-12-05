"""Level 2 frozen MuRIL encoder interface (NOT enabled in Level 1)."""

from __future__ import annotations


def encode_with_frozen_muril(*args, **kwargs):
    """Placeholder interface for Level 2 attention-mask mean-pooled MuRIL embeddings."""
    raise RuntimeError(
        "Frozen MuRIL feature extraction belongs to Level 2. "
        "Complete Level 1 baseline and run CPU throughput benchmark first."
    )
