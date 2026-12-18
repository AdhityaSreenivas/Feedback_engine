"""Named classifier configurations: the base and the single-change challengers tried on the dev folds."""

from __future__ import annotations

from dataclasses import replace

from .heads import HeadConfig

BASE = HeadConfig(name="lr_base")

CHALLENGERS: dict[str, HeadConfig] = {
    c.name: c
    for c in [
        replace(BASE, name="no_customer_turns", use_customer_turns=False),
        replace(BASE, name="no_exact_text_propagation", exact_text_propagation=False),
        replace(BASE, name="issue_C_3", issue_C=3.0),
        replace(BASE, name="issue_C_30", issue_C=30.0),
        replace(BASE, name="sev_balanced", sev_balanced=True),
        replace(BASE, name="sev_without_issue", sev_use_issue=False),
        replace(BASE, name="sev_C_1", sev_C=1.0),
        replace(BASE, name="sev_C_16", sev_C=16.0),
        replace(BASE, name="act_threshold_0.4", act_threshold=0.4),
        replace(BASE, name="act_threshold_0.6", act_threshold=0.6),
        replace(BASE, name="issue_svm_calibrated", issue_model="svm"),
        replace(BASE, name="issue_complement_nb", issue_model="cnb"),
        replace(BASE, name="issue_ensemble_lr_svm_cnb", issue_model="ensemble"),
        replace(BASE, name="self_training_0.9", self_training=True, self_training_threshold=0.9),
        replace(BASE, name="min_df_2", min_df=2),
    ]
}


# Field changes each challenger makes relative to BASE (used to build a combined config).
def diff_from_base(cfg: HeadConfig) -> dict:
    """The settings in which ``cfg`` differs from the base configuration."""
    b, c = BASE.to_dict(), cfg.to_dict()
    return {k: v for k, v in c.items() if k != "name" and b[k] != v}


ALL = {BASE.name: BASE, **CHALLENGERS}


# The configuration selected on the development folds (experiments/r5/phase2/dev_summary.json).
# Pinned here so runtime code (the weekly detector) never reads experiment files; a test checks they match.
SELECTED = HeadConfig(
    name="combined[act_threshold=0.4+issue_C=30.0+issue_model=ensemble+sev_C=16.0+sev_balanced=True+sev_use_issue=False]",
    issue_model="ensemble",
    issue_C=30.0,
    sev_C=16.0,
    sev_balanced=True,
    sev_use_issue=False,
    act_C=4.0,
    act_threshold=0.4,
    use_customer_turns=True,
    exact_text_propagation=True,
    self_training=False,
    self_training_threshold=0.9,
    min_df=1,
)
