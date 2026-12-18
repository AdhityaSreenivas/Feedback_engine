"""Hierarchical Gamma-Poisson exposure baseline, weekday adjustment, and cold-start priors."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import numpy as np

from feedback_engine.contracts import (
    DeduplicationResult,
    PredictionOutput,
    RawRecord,
    StoreMasterRecord,
)


@dataclass(frozen=True)
class GammaPosterior:
    store_id: str
    region: str
    issue_type: str
    alpha: float
    beta: float
    exposure_weight: float
    cold_start_status: bool
    baseline_source: str
    history_days: int


@dataclass(frozen=True)
class WarmupAuditRecord:
    record_id: str
    store_id: str
    issue_type: str
    issue_confidence: float
    actionability_prob: float
    actionability_threshold_used: float
    included_in_primary_baseline: bool
    is_heldout_store_warmup: bool


_ALLOWED_EXPOSURE_FIELDS = frozenset({"store_size", "transaction_count", "footfall_count", "exposure_weight"})


def resolve_exposure_weights_with_provenance(
    stores: list[StoreMasterRecord],
    exposure_cfg: dict[str, Any],
) -> tuple[dict[str, float], dict[str, Any]]:
    """Compute relative exposure weights w_s and return explicit exposure provenance.

    Rules enforcing operational rigor:
    - Never silently mix `exposure_weight` and raw proxy/metric fields across subsets of stores.
    - Never substitute missing or invalid values on one store with a different exposure metric
      without an explicit documented conversion.
    """
    if not stores:
        raise ValueError("store_master cannot be empty when computing exposure weights.")

    configured_field = str(exposure_cfg.get("exposure_field", "store_size") or "store_size").strip()
    if configured_field not in _ALLOWED_EXPOSURE_FIELDS:
        raise ValueError(
            f"Unsupported configured exposure_field {configured_field!r}. "
            f"Expected one of {sorted(_ALLOWED_EXPOSURE_FIELDS)}."
        )

    explicit_flags = [s.exposure_weight is not None for s in stores]
    if any(explicit_flags) and not all(explicit_flags):
        missing_exp = [s.store_id for s in stores if s.exposure_weight is None]
        raise ValueError(
            f"Inconsistent exposure_weight across store_master: missing on store(s) {missing_exp[:10]}. "
            "Refusing to mix direct exposure_weight with another exposure measure without explicit conversion."
        )

    if all(explicit_flags) or configured_field == "exposure_weight":
        raw_vals = [float(s.exposure_weight) if s.exposure_weight is not None else 0.0 for s in stores]
        if any(v <= 0.0 for v in raw_vals):
            raise ValueError("All exposure_weight values must be positive.")
        weights = {s.store_id: float(s.exposure_weight) for s in stores if s.exposure_weight is not None}
        w_vals = np.asarray(list(weights.values()), dtype=np.float64)
        provenance = {
            "exposure_variable_used": "exposure_weight",
            "configured_exposure_field": configured_field,
            "is_proxy": False,
            "exposure_units": str(exposure_cfg.get("exposure_units", "explicit_exposure_weight")),
            "normalization": "direct_supplied_weight",
            "store_count": len(stores),
            "min_raw_value": float(np.min(w_vals)),
            "max_raw_value": float(np.max(w_vals)),
            "min_weight": float(np.min(w_vals)),
            "max_weight": float(np.max(w_vals)),
            "mean_weight": float(np.mean(w_vals)),
        }
        return weights, provenance

    missing_or_invalid = [
        s.store_id
        for s in stores
        if getattr(s, configured_field, None) is None or float(getattr(s, configured_field)) <= 0.0
    ]
    if missing_or_invalid:
        raise ValueError(
            f"Configured exposure_field {configured_field!r} is missing or non-positive on store(s) "
            f"{missing_or_invalid[:10]}. Refusing to combine incomparable exposure fields."
        )

    raw_vals = np.asarray([float(getattr(s, configured_field)) for s in stores], dtype=np.float64)
    mean_val = float(np.mean(raw_vals))
    if mean_val <= 0.0:
        raise ValueError(f"Mean {configured_field!r} exposure value must be positive.")

    weights = {s.store_id: float(getattr(s, configured_field)) / mean_val for s in stores}
    w_vals = np.asarray(list(weights.values()), dtype=np.float64)
    is_proxy = (
        bool(exposure_cfg.get("is_proxy", configured_field == "store_size"))
        if configured_field == "store_size"
        else bool(exposure_cfg.get("is_proxy", False))
    )
    provenance = {
        "exposure_variable_used": configured_field,
        "configured_exposure_field": configured_field,
        "is_proxy": is_proxy,
        "exposure_units": str(
            exposure_cfg.get(
                "exposure_units",
                "relative_size_proxy" if configured_field == "store_size" else f"relative_{configured_field}",
            )
        ),
        "normalization": "relative_to_cohort_mean",
        "store_count": len(stores),
        "min_raw_value": float(np.min(raw_vals)),
        "max_raw_value": float(np.max(raw_vals)),
        "min_weight": float(np.min(w_vals)),
        "max_weight": float(np.max(w_vals)),
        "mean_weight": float(np.mean(w_vals)),
    }
    return weights, provenance


def compute_store_exposure_weights(
    stores: list[StoreMasterRecord],
    exposure_cfg: dict[str, Any],
) -> dict[str, float]:
    """Compute normalized exposure weight w_s = E_s / mean(E) from store_master."""
    weights, _ = resolve_exposure_weights_with_provenance(stores, exposure_cfg)
    return weights


def estimate_weekday_factors(
    records: Iterable[tuple[datetime, float]],
    min_factor: float = 0.25,
    max_factor: float = 3.0,
) -> dict[int, float]:
    """Estimate normalized day-of-week factors gamma_d with mean 1.0 over 7 weekdays."""
    totals = np.zeros(7, dtype=np.float64)
    day_counts = np.zeros(7, dtype=np.float64)
    seen_dates: dict[int, set] = {d: set() for d in range(7)}

    for ts, count in records:
        wd = ts.weekday()
        totals[wd] += float(count)
        seen_dates[wd].add(ts.date())

    for wd in range(7):
        day_counts[wd] = max(len(seen_dates[wd]), 1)

    rates = totals / day_counts
    if np.sum(rates) <= 0.0:
        return {d: 1.0 for d in range(7)}

    mean_rate = float(np.mean(rates))
    factors = np.clip(rates / mean_rate, min_factor, max_factor)
    # Re-normalize strictly so sum(gamma_d)/7 == 1.0
    factors = factors / float(np.mean(factors))
    return {d: float(factors[d]) for d in range(7)}


def estimate_empirical_bayes_priors(
    historical_store_issue_stats: dict[tuple[str, str], tuple[float, float]],
    stores_by_id: dict[str, StoreMasterRecord],
    default_alpha: float = 0.5,
    default_beta: float = 5.0,
    min_stratum_stores: int = 5,
) -> dict[tuple[str, str], tuple[float, float]]:
    """Estimate Gamma(alpha_0, beta_0) priors per (stratum, issue_type) via exposure-weighted moments.

    Strata hierarchy:
      1. (region_format, issue_type)
      2. (store_format, issue_type)
      3. (global, issue_type)

    Undersized finer strata (`< min_stratum_stores` positive-exposure cells) are omitted so
    `build_gamma_posterior` falls back cleanly through `store_format -> global` rather than
    being shadowed by `(default_alpha, default_beta)`. Both moment bounds preserve `alpha_0 / beta_0`.
    """
    grouped: dict[tuple[str, str], list[tuple[float, float]]] = {}
    for (store_id, issue_type), (y_sum, exp_sum) in historical_store_issue_stats.items():
        if exp_sum <= 0.0:
            continue
        st = stores_by_id.get(store_id)
        if st is not None:
            grouped.setdefault((f"rf:{st.region}:{st.store_format}", issue_type), []).append((y_sum, exp_sum))
            grouped.setdefault((f"fmt:{st.store_format}", issue_type), []).append((y_sum, exp_sum))
        grouped.setdefault(("global", issue_type), []).append((y_sum, exp_sum))

    priors: dict[tuple[str, str], tuple[float, float]] = {}
    for key, pairs in grouped.items():
        level = key[0]
        min_req = 2 if level == "global" else max(2, int(min_stratum_stores))
        if len(pairs) < min_req:
            if level == "global":
                priors[key] = (default_alpha, default_beta)
            continue

        ys = np.array([float(y) for y, _ in pairs], dtype=np.float64)
        es = np.array([float(e) for _, e in pairs], dtype=np.float64)
        e_tot = float(np.sum(es))
        mean_r = float(np.sum(ys) / e_tot)
        if mean_r <= 0.0:
            if level == "global":
                priors[key] = (default_alpha, default_beta)
            continue

        # Exposure-weighted between-cell rate variance subtracting expected Poisson sampling noise
        s2_w = float(np.sum(((ys - es * mean_r) ** 2) / es))
        denom = e_tot - float(np.sum(es**2)) / e_tot
        var_between = max(0.0, (s2_w - (len(pairs) - 1) * mean_r) / denom) if denom > 1e-12 else 0.0

        # Keep estimated prior effective exposure bounded so finite-sample zero-variance noise
        # never assigns 25-50 days of false certainty to cold-start or skewed baselines.
        max_beta = max(float(default_beta), 10.0)
        if var_between <= 1e-9:
            beta_0 = float(default_beta)
        else:
            beta_0 = float(np.clip(mean_r / var_between, 0.5, max_beta))

        # Mean-preserving bounds: never truncate alpha_0 independently of beta_0
        alpha_0 = mean_r * beta_0
        if alpha_0 > 25.0:
            alpha_0 = 25.0
            beta_0 = 25.0 / mean_r
        elif alpha_0 < 0.05 and level == "global":
            alpha_0 = 0.05
            beta_0 = min(100.0, max(beta_0, 0.05 / mean_r))

        priors[key] = (float(alpha_0), float(beta_0))
    return priors


def prepare_heldout_warmup_counts(
    records: list[RawRecord],
    predictions: list[PredictionOutput],
    dedup_results: list[DeduplicationResult],
    heldout_store_ids: set[str],
    actionability_threshold: float = 0.65,
    issue_confidence_threshold: float = 0.35,
) -> tuple[list[tuple[RawRecord, PredictionOutput]], list[WarmupAuditRecord]]:
    """Separate high-confidence vs low-confidence records for baseline warm-up.

    Strictly preserves provenance for held-out stores whose unlabelled history
    warms up statistical priors without exposing held-out labels to ML training.
    """
    pred_by_id = {p.record_id: p for p in predictions}
    dedup_by_id = {d.record_id: d for d in dedup_results}

    eligible_events: list[tuple[RawRecord, PredictionOutput]] = []
    audit_log: list[WarmupAuditRecord] = []

    for rec in records:
        dedup = dedup_by_id[rec.record_id]
        if not dedup.eligible_for_counting:
            continue
        pred = pred_by_id[rec.record_id]
        is_heldout = rec.store_id in heldout_store_ids
        high_conf = (
            pred.actionability_prob >= actionability_threshold and pred.issue_confidence >= issue_confidence_threshold
        )
        if high_conf:
            eligible_events.append((rec, pred))

        audit_log.append(
            WarmupAuditRecord(
                record_id=rec.record_id,
                store_id=rec.store_id,
                issue_type=pred.pred_issue,
                issue_confidence=pred.issue_confidence,
                actionability_prob=pred.actionability_prob,
                actionability_threshold_used=actionability_threshold,
                included_in_primary_baseline=high_conf,
                is_heldout_store_warmup=is_heldout,
            )
        )
    return eligible_events, audit_log


def build_gamma_posterior(
    store: StoreMasterRecord,
    issue_type: str,
    history_start: datetime,
    history_end_exclusive: datetime,
    daily_counts: dict[datetime.date, int],
    exposure_weights: dict[str, float],
    weekday_factors: dict[int, float],
    priors: dict[tuple[str, str], tuple[float, float]],
    exposure_cfg: dict[str, Any],
    stats_cfg: dict[str, Any],
) -> GammaPosterior:
    """Compute conjugate Gamma(alpha_{s,i,t}, beta_{s,i,t}) posterior with weekday denominator."""
    w_s = exposure_weights[store.store_id]
    min_days = int(exposure_cfg.get("cold_start", {}).get("min_history_days", 7))
    def_a = float(stats_cfg.get("baseline", {}).get("default_prior_alpha", 0.5))
    def_b = float(stats_cfg.get("baseline", {}).get("default_prior_beta", 5.0))

    # Select prior from region_format -> store_format -> global
    rf_key = (f"rf:{store.region}:{store.store_format}", issue_type)
    fmt_key = (f"fmt:{store.store_format}", issue_type)
    glb_key = ("global", issue_type)

    if rf_key in priors:
        alpha_0, beta_0 = priors[rf_key]
        prior_src = "prior_region_format_scaled"
    elif fmt_key in priors:
        alpha_0, beta_0 = priors[fmt_key]
        prior_src = "prior_format_scaled"
    elif glb_key in priors:
        alpha_0, beta_0 = priors[glb_key]
        prior_src = "prior_global_scaled"
    else:
        alpha_0, beta_0 = def_a, def_b
        prior_src = "prior_default_scaled"

    cur = history_start.date()
    end_d = history_end_exclusive.date()
    total_days = max((end_d - cur).days, 0)

    sum_y = 0.0
    sum_exposure = 0.0
    while cur < end_d:
        sum_y += float(daily_counts.get(cur, 0))
        sum_exposure += w_s * weekday_factors.get(cur.weekday(), 1.0)
        cur += timedelta(days=1)

    cold_start = total_days < min_days
    alpha_post = alpha_0 + sum_y
    beta_post = beta_0 + sum_exposure
    src = prior_src if cold_start else "posterior_gamma_poisson"

    return GammaPosterior(
        store_id=store.store_id,
        region=store.region,
        issue_type=issue_type,
        alpha=float(alpha_post),
        beta=float(beta_post),
        exposure_weight=float(w_s),
        cold_start_status=cold_start,
        baseline_source=src,
        history_days=total_days,
    )


def expected_daily_rate(
    posterior: GammaPosterior,
    day_date: datetime.date,
    weekday_factors: dict[int, float],
) -> float:
    """Compute posterior predictive daily mean lambda_{s,i,t} = w_s * gamma_{d(t)} * (alpha/beta)."""
    gamma_d = weekday_factors.get(day_date.weekday(), 1.0)
    return float(posterior.exposure_weight * gamma_d * (posterior.alpha / posterior.beta))


def validate_historical_baseline(
    observations: list[tuple[float, float]],
    *,
    overdispersion_fail_threshold: float = 1.25,
    overdispersion_warn_threshold: float = 1.15,
    min_obs_for_diagnostic: int = 20,
    min_expected_sum_for_diagnostic: float = 10.0,
) -> dict[str, Any]:
    """Compare predicted baseline rates vs actual observed non-outbreak store-day rates.

    Computes both mean Poisson deviance and ratio-of-sums Pearson dispersion
    (VMR = sum((y - mu)^2) / sum(mu)). When historical signal volume suffices
    (n_obs >= 20 and total_expected >= 10.0), flags extra-Poisson daily overdispersion
    explicitly against Quality Gate 2's VMR >= 1.25 failure boundary.

    Args:
        observations: list of (observed_count, expected_rate) pairs
    """
    if not observations:
        msg = (
            "Insufficient pre-horizon out-of-sample baseline observations (n_obs=0) "
            "to validate conditional-Poisson dispersion assumptions."
        )
        return {
            "n_obs": 0.0,
            "total_observed": 0.0,
            "total_expected": 0.0,
            "mean_observed": 0.0,
            "mean_predicted": 0.0,
            "mae": 0.0,
            "poisson_deviance": 0.0,
            "mean_poisson_deviance": 0.0,
            "pearson_dispersion": 0.0,
            "pearson_chi2_dispersion": 0.0,
            "dispersion_status": "INSUFFICIENT_HISTORY",
            "assumptions_valid": False,
            "dispersion_warning": msg,
        }

    obs = np.array([max(0.0, o) for o, _ in observations], dtype=np.float64)
    pred = np.array([max(1e-9, p) for _, p in observations], dtype=np.float64)
    mae = float(np.mean(np.abs(obs - pred)))
    # Standard Poisson deviance: 2 * sum( y*log(y/mu) - (y - mu) )
    safe_ratio = np.where(obs > 0.0, obs * np.log(np.maximum(obs, 1e-12) / pred), 0.0)
    deviance = max(0.0, float(2.0 * np.mean(safe_ratio - (obs - pred))))

    total_observed = float(np.sum(obs))
    total_expected = float(np.sum(pred))
    sq_err = (obs - pred) ** 2
    pearson_dispersion = float(np.sum(sq_err) / max(total_expected, 1e-9))
    pearson_chi2_dispersion = float(np.mean(sq_err / np.maximum(pred, 1e-6)))

    n_obs = len(obs)
    if n_obs < min_obs_for_diagnostic or total_expected < min_expected_sum_for_diagnostic:
        dispersion_status = "INSUFFICIENT_HISTORY"
        assumptions_valid = False
        dispersion_warning = (
            f"Insufficient pre-horizon OOS volume (n_obs={n_obs}, total_expected={total_expected:.2f}) "
            "to confirm conditional-Poisson daily dispersion."
        )
    elif pearson_dispersion >= overdispersion_fail_threshold:
        dispersion_status = "FAILED_OVERDISPERSION_ASSUMPTION"
        assumptions_valid = False
        dispersion_warning = (
            f"Historical baseline dispersion diagnostic FAILED (pearson_dispersion={pearson_dispersion:.3f} "
            f">= {overdispersion_fail_threshold:.2f}, mean_poisson_deviance={deviance:.4f}). "
            "Extra-Poisson daily overdispersion breaks nominal Gamma-Poisson q_BY <= 0.05 guarantees "
            "(Quality Gate 2); interpret statistical p/q values cautiously and verify raw counts manually."
        )
    elif pearson_dispersion >= overdispersion_warn_threshold:
        dispersion_status = "WARNING_ELEVATED_DISPERSION"
        assumptions_valid = True
        dispersion_warning = (
            f"Elevated historical baseline dispersion observed (pearson_dispersion={pearson_dispersion:.3f} "
            f"in [{overdispersion_warn_threshold:.2f}, {overdispersion_fail_threshold:.2f})). "
            "Monitor high-volume flagship cells closely for extra-Poisson clustering."
        )
    else:
        dispersion_status = "PASS_CONDITIONAL_POISSON"
        assumptions_valid = True
        dispersion_warning = ""

    return {
        "n_obs": float(n_obs),
        "total_observed": total_observed,
        "total_expected": total_expected,
        "mean_observed": float(np.mean(obs)),
        "mean_predicted": float(np.mean(pred)),
        "mae": mae,
        "mean_poisson_deviance": deviance,
        "pearson_dispersion": pearson_dispersion,
        "pearson_chi2_dispersion": pearson_chi2_dispersion,
        "dispersion_status": dispersion_status,
        "assumptions_valid": assumptions_valid,
        "dispersion_warning": dispersion_warning,
    }
