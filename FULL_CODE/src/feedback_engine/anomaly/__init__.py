"""Statistical anomaly baseline, detectors, and multiple-testing package."""

from .baseline import (
    GammaPosterior,
    WarmupAuditRecord,
    build_gamma_posterior,
    compute_store_exposure_weights,
    estimate_empirical_bayes_priors,
    estimate_weekday_factors,
    expected_daily_rate,
    prepare_heldout_warmup_counts,
    resolve_exposure_weights_with_provenance,
    validate_historical_baseline,
)
from .detectors import (
    compute_poisson_cusum_series,
    negbin_burst_p_value,
    negbin_posterior_predictive_params,
    plugin_poisson_burst_p_value_approximate,
    rolling_window_burst_series,
)
from .multiple_testing import (
    apply_by_fdr,
    calibrate_horizon_pvalues_monte_carlo,
    calibrate_horizon_pvalues_with_details,
    combine_dependent_pvalues,
    compute_adaptive_mc_budget,
    simulate_in_control_false_alarm_rate,
)

__all__ = [
    "GammaPosterior",
    "WarmupAuditRecord",
    "apply_by_fdr",
    "build_gamma_posterior",
    "calibrate_horizon_pvalues_monte_carlo",
    "calibrate_horizon_pvalues_with_details",
    "combine_dependent_pvalues",
    "compute_adaptive_mc_budget",
    "compute_poisson_cusum_series",
    "compute_store_exposure_weights",
    "estimate_empirical_bayes_priors",
    "estimate_weekday_factors",
    "expected_daily_rate",
    "negbin_burst_p_value",
    "negbin_posterior_predictive_params",
    "plugin_poisson_burst_p_value_approximate",
    "prepare_heldout_warmup_counts",
    "resolve_exposure_weights_with_provenance",
    "rolling_window_burst_series",
    "simulate_in_control_false_alarm_rate",
    "validate_historical_baseline",
]
