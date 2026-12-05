"""Training entry points enforcing strict RT-05 label validation and split hygiene."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from feedback_engine.annotation import validate_not_sentiment_label
from feedback_engine.contracts import NormalizedRecord, RawRecord
from feedback_engine.logging_utils import set_global_seed
from feedback_engine.models.classifier import Level1ClassifierBundle


def train_level1_baseline(
    norm_records: list[NormalizedRecord],
    raw_records: list[RawRecord],
    issue_labels: list[str],
    severity_labels: list[str],
    actionable_labels: list[int],
    taxonomy_cfg: dict[str, Any],
    model_cfg: dict[str, Any],
    heldout_store_ids: Optional[set[str]] = None,
    save_path: Optional[str | Path] = None,
) -> Level1ClassifierBundle:
    """Validate operational labels against taxonomy config and train Level 1 baseline."""
    set_global_seed(int(model_cfg.get("random_seed", 42)))

    valid_issues = {item["id"] for item in taxonomy_cfg.get("issue_types", [])}
    sev_encoding = taxonomy_cfg.get("severity_encoding", {})
    valid_severities = set(taxonomy_cfg.get("severity_levels", ["LOW", "MEDIUM", "HIGH"]))

    mapped_severities: list[str] = []
    for i_lbl, s_lbl, a_lbl in zip(issue_labels, severity_labels, actionable_labels):
        validate_not_sentiment_label(i_lbl, "issue_type")
        if valid_issues and i_lbl not in valid_issues:
            raise ValueError(f"Issue label {i_lbl!r} not in configured taxonomy.")
        s_key = str(s_lbl).strip().lower()
        s_mapped = sev_encoding.get(s_key, str(s_lbl).strip().upper())
        if s_mapped not in valid_severities:
            raise ValueError(f"Severity label {s_lbl!r} not valid under taxonomy severity_levels.")
        mapped_severities.append(s_mapped)
        if int(a_lbl) not in (0, 1):
            raise ValueError(f"Actionable label must be 0 or 1, got {a_lbl!r}.")

    bundle = Level1ClassifierBundle(model_cfg=model_cfg)
    bundle.fit(
        norm_records=norm_records,
        raw_records=raw_records,
        issue_labels=issue_labels,
        severity_labels=mapped_severities,
        actionable_labels=[int(a) for a in actionable_labels],
        heldout_store_ids=heldout_store_ids,
    )
    if save_path is not None:
        bundle.save(save_path)
    return bundle
