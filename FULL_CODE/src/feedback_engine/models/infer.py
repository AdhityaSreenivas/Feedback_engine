"""Batched CPU inference wrapper with measured throughput telemetry."""

from __future__ import annotations

import time
from typing import Optional

from feedback_engine.contracts import NormalizedRecord, PredictionOutput, RawRecord
from feedback_engine.models.classifier import Level1ClassifierBundle


def run_level1_inference(
    bundle: Level1ClassifierBundle,
    norm_records: list[NormalizedRecord],
    raw_records: list[RawRecord],
    actionability_threshold: float = 0.65,
    heldout_store_ids: Optional[set[str]] = None,
) -> tuple[list[PredictionOutput], dict[str, float]]:
    """Predict three outputs and return measured CPU runtime & throughput."""
    t0 = time.perf_counter()
    preds = bundle.predict(
        norm_records=norm_records,
        raw_records=raw_records,
        actionability_threshold=actionability_threshold,
        heldout_store_ids=heldout_store_ids,
    )
    elapsed = max(time.perf_counter() - t0, 1e-6)
    metrics = {
        "n_records": float(len(preds)),
        "inference_seconds": float(elapsed),
        "records_per_second": float(len(preds) / elapsed),
    }
    return preds, metrics
