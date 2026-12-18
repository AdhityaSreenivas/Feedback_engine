"""Weekly causal emerging-issue detector.

One code path for every use (CLI, full-period file, injection bench, disguised rehearsal):

1. Drop every feedback row created after the as-of Sunday, before anything else.
2. Train the Phase 2 classifier on the public labels whose records are still present (so the hidden
   period trains on all public labels, and a public replay is automatically walk-forward).
3. Predict issue types for the remaining rows; attribute rows to stores with the evaluator-exact rule
   (so blank-store rows that name a locality count).
4. Count, per week, store and operational issue type; score the as-of week against a footfall-exposure
   baseline shrunk to the store's own history (Gamma-Poisson), plus a two-week ramp term, a soft
   chain-wide down-weight (computed without the store itself) and corroboration (distinct records,
   channels, days; no reporter identity exists, so none is claimed).
5. Select at most ``max_flags_per_week`` candidates with >= ``min_evidence`` confident records, applying
   repeat suppression for store x type pairs flagged in the last ``open_weeks`` weeks (recomputed in the
   same run with the same model, so the CLI needs no state file).
6. Cite every same-store, same-week record predicted as that type (most confident first) and run the
   evaluator-exact evidence check before returning a flag.

Nothing here contains a literal date, week number, store id, feedback id or issue id.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from ..attribution import official_candidate_stores
from ..heads import HeadConfig, R5Classifier
from ..io import R5Bundle, load_bundle
from ..model_configs import SELECTED
from ..submission import check_flag_evidence
from ..taxonomy import Taxonomy
from ..weeks import DateLike, as_of_window, filter_as_of, week_index_from_calendar
from .config import DetectorConfig

FLAG_COLS = ["as_of_week_start", "store_id", "issue_type_id", "confidence", "evidence_feedback_ids"]


# ------------------------------------------------------------------------------------------------ model
@dataclass
class ModelCache:
    """Reuses a fitted classifier when the training-label set is unchanged (e.g. every hidden week)."""

    models: dict = field(default_factory=dict)
    predictions: dict = field(default_factory=dict)

    def model(self, key, fit: Callable[[], R5Classifier]) -> R5Classifier:
        if key not in self.models:
            self.models.clear()
            self.predictions.clear()
            self.models[key] = fit()
        return self.models[key]


def _predict_rows(bundle: R5Bundle, rows: pd.DataFrame, clf_cfg: HeadConfig, cache: ModelCache | None) -> pd.DataFrame:
    """Train on the labels whose records are in ``rows`` and predict ``rows``."""
    tax = Taxonomy.from_frame(bundle.taxonomy)
    lab = bundle.labels.copy()
    lab["issue_type_id"] = lab["issue_type_id"].str.strip().str.upper()
    lab["severity"] = lab["severity"].str.strip().str.lower()
    train = rows.merge(lab, on="feedback_id", how="inner")
    # Canonical, disguise-invariant training order (ids are remapped and rows shuffled in a disguised copy;
    # the calibrated SVM's internal folds depend on row order).
    train = train.sort_values(
        ["created_at", "text", "channel", "issue_type_id", "severity", "actionable"], kind="mergesort"
    )
    train = train.reset_index(drop=True)
    key = (clf_cfg, tuple(sorted(train["feedback_id"])), len(bundle.stores))

    def fit() -> R5Classifier:
        return R5Classifier(tax, clf_cfg).fit(train)

    cache = cache or ModelCache()
    model = cache.model(key, fit)
    # Cache predictions by (feedback_id, text) so a changed or injected row is never served a stale value.
    keys = list(zip(rows["feedback_id"], rows["text"], strict=False))
    missing = [i for i, k in enumerate(keys) if k not in cache.predictions]
    if missing:
        need = rows.iloc[missing]
        p = model.predict(need)
        cache.predictions.update(
            zip(
                zip(need["feedback_id"], need["text"], strict=False),
                zip(p["issue_type_id"], p["issue_confidence"], strict=False),
                strict=False,
            )
        )
    got = [cache.predictions[k] for k in keys]
    return pd.DataFrame({"pred_issue": [g[0] for g in got], "pred_conf": [float(g[1]) for g in got]}, index=rows.index)


# ------------------------------------------------------------------------------------------------ counting
@dataclass
class WeekTable:
    """Per (store, type, week) counts over all weeks up to the as-of week."""

    records: pd.DataFrame  # one row per (record, attributed store): feedback_id, store, type, week, conf, channel, day
    counts: pd.DataFrame  # index (store, type, week): n, n_conf, channels, days
    footfall: pd.Series  # store -> avg weekly footfall
    store_names: pd.Series  # store -> name (for disguise-invariant tie-breaks)
    weeks: list[int]
    high_floor_types: frozenset = frozenset()  # taxonomy types with a high or critical severity floor


def build_week_table(
    rows: pd.DataFrame, preds: pd.DataFrame, bundle: R5Bundle, tax: Taxonomy, cfg: DetectorConfig
) -> WeekTable:
    """Count attributed, predicted records per (store, type, week) with confidence, channel and day detail."""
    r = rows[["feedback_id", "store_id", "text", "channel", "created_at"]].copy()
    r["stores"] = rows["official_stores"].to_numpy()
    r["type"] = preds["pred_issue"].to_numpy()
    r["conf"] = preds["pred_conf"].to_numpy()
    r["week"] = week_index_from_calendar(r["created_at"], bundle.calendar)
    r = r[r["type"].isin(tax.operational_ids) & r["week"].notna()]
    r = r.explode("stores").dropna(subset=["stores"]).rename(columns={"stores": "store"})
    r["week"] = r["week"].astype(int)
    r["day"] = r["created_at"].dt.normalize()
    r["confident"] = r["conf"] >= cfg.evidence_min_confidence
    g = r.groupby(["store", "type", "week"])
    counts = pd.DataFrame(
        {
            "n": g.size(),
            "n_conf": g["confident"].sum(),
            "channels": g["channel"].nunique(),
            "days": g["day"].nunique(),
        }
    )
    footfall = bundle.stores.set_index("store_id")["avg_weekly_footfall"].astype(float)
    names = bundle.stores.set_index("store_id")["store_name"]
    return WeekTable(
        records=r,
        counts=counts,
        footfall=footfall,
        store_names=names,
        high_floor_types=tax.high_floor_ids,
        weeks=sorted(bundle.calendar["week_index"].astype(int)),
    )


# ------------------------------------------------------------------------------------------------ scoring
def _nb_tail(n_obs: np.ndarray, alpha: np.ndarray, beta: np.ndarray, horizon: float) -> np.ndarray:
    """P(N >= n_obs) for a Gamma(alpha, beta)-Poisson predictive over ``horizon`` weeks (negative binomial)."""
    p = beta / (beta + horizon)
    return stats.nbinom.sf(n_obs - 1, alpha, p)


def score_week(table: WeekTable, week: int, cfg: DetectorConfig) -> pd.DataFrame:
    """Score every (store, type) with records in ``week``. Higher score = more surprising."""
    c = table.counts
    if c.empty:
        return pd.DataFrame()
    prior = [w for w in table.weeks if week - cfg.baseline_weeks <= w < week]
    if not prior:
        return pd.DataFrame()
    k = len(prior)
    cur = c.xs(week, level="week", drop_level=True) if week in c.index.get_level_values("week") else None
    if cur is None or cur.empty:
        return pd.DataFrame()
    cur = cur.reset_index()

    hist = c[c.index.get_level_values("week").isin(prior)].groupby(level=["store", "type"])["n"].sum()
    prev = (
        c.xs(week - 1, level="week", drop_level=True)["n"]
        if (week - 1) in c.index.get_level_values("week")
        else pd.Series(dtype=float)
    )
    hist_before_prev = (
        c[c.index.get_level_values("week").isin([w for w in prior if w < week - 1])]
        .groupby(level=["store", "type"])["n"]
        .sum()
    )
    type_prior = c[c.index.get_level_values("week").isin(prior)].groupby(level="type")["n"].sum()
    type_now = c.xs(week, level="week")["n"].groupby(level="type").sum()

    F = table.footfall
    F_total = float(F.sum())
    out = cur.copy()
    out["store_name"] = out["store"].map(table.store_names)
    key = list(zip(out["store"], out["type"], strict=False))
    fs = out["store"].map(F).astype(float).to_numpy()
    rate = out["type"].map(type_prior).fillna(0).to_numpy() / (F_total * k)  # records per footfall-week
    expected = np.maximum(fs * rate, cfg.min_expected)
    H = np.array([hist.get(x, 0) for x in key], dtype=float)
    H2 = np.array([hist_before_prev.get(x, 0) for x in key], dtype=float)
    n_prev = np.array([prev.get(x, 0) for x in key], dtype=float)
    n = out["n"].to_numpy(dtype=float)

    a0, b0 = cfg.prior_strength_weeks * expected, cfg.prior_strength_weeks
    alpha, beta = a0 + H, b0 + k
    s1 = -np.log10(np.clip(_nb_tail(n, alpha, beta, 1.0), 1e-300, 1.0))
    k2 = max(k - 1, 0)
    alpha2, beta2 = a0 + H2, b0 + k2
    s2 = -np.log10(np.clip(_nb_tail(n + n_prev, alpha2, beta2, 2.0), 1e-300, 1.0))
    base_mean = alpha / beta

    # Chain-wide movement of the type, excluding this store's own records and exposure.
    chain_obs = out["type"].map(type_now).fillna(0).to_numpy() - n
    chain_exp = rate * (F_total - fs)
    chain_ratio = (chain_obs + 1.0) / (chain_exp + 1.0)
    store_ratio = (n + 1.0) / (base_mean + 1.0)
    material = (store_ratio >= cfg.material_excess_ratio * np.maximum(chain_ratio, 1.0)) & (
        n - base_mean >= cfg.material_excess_min
    )
    downweight = np.where(material, 1.0, 1.0 / (1.0 + cfg.chain_downweight * np.log10(np.maximum(chain_ratio, 1.0))))

    corroboration = np.minimum(
        cfg.channel_bonus * (out["channels"].to_numpy() - 1) + cfg.day_spread_bonus * (out["days"].to_numpy() - 1),
        cfg.corroboration_cap,
    )
    out["expected"] = base_mean
    out["surprise"] = s1
    out["ramp"] = s2
    out["chain_ratio"] = chain_ratio
    out["downweight"] = downweight
    safety = np.where(out["type"].isin(table.high_floor_types), 1.0 + cfg.safety_boost, 1.0)
    out["score"] = ((s1 + cfg.cusum_weight * s2) * downweight + corroboration) * safety
    out["week"] = week
    return out


# ------------------------------------------------------------------------------------------------ selection
def _select(scored: pd.DataFrame, open_state: dict, week: int, cfg: DetectorConfig) -> pd.DataFrame:
    if scored.empty:
        return scored
    cand = scored[(scored["n_conf"] >= cfg.min_evidence) & (scored["score"] >= cfg.min_score)].copy()
    keep = []
    for r in cand.itertuples():
        last = open_state.get((r.store, r.type))
        stronger = last is not None and (
            r.n_conf >= cfg.repeat_strength_factor * last[1] and r.n_conf >= last[1] + cfg.repeat_min_increase
        )
        if last is not None and week - last[0] <= cfg.open_weeks and not stronger:
            continue
        keep.append(r.Index)
    # Tie-break on the store's name (disguise-invariant), never on its id.
    cand = cand.loc[keep].sort_values(["score", "n_conf", "store_name", "type"], ascending=[False, False, True, True])
    return cand.head(cfg.max_flags_per_week)


def select_with_history(table: WeekTable, week: int, cfg: DetectorConfig) -> pd.DataFrame:
    """Replay selection over the open window before ``week`` (same model, same data) to know open pairs."""
    start = max(min(table.weeks), week - 2 * cfg.open_weeks)
    open_state: dict = {}
    chosen = pd.DataFrame()
    for w in [x for x in table.weeks if start <= x <= week]:
        chosen = _select(score_week(table, w, cfg), open_state, w, cfg)
        for r in chosen.itertuples():
            open_state[(r.store, r.type)] = (w, r.n_conf)
    return chosen


# ------------------------------------------------------------------------------------------------ public API
@dataclass
class WeekResult:
    """Flags for one as-of week, the scored candidates behind them, and the run time."""

    flags: pd.DataFrame
    candidates: pd.DataFrame
    seconds: float
    n_rows_used: int
    n_training_labels: int


def run_week(
    bundle: R5Bundle,
    as_of: DateLike,
    cfg: DetectorConfig | None = None,
    clf_cfg: HeadConfig = SELECTED,
    cache: ModelCache | None = None,
) -> WeekResult:
    """Flags for the week containing ``as_of``, using only rows created up to that Sunday (causal)."""
    t0 = time.time()
    cfg = cfg or DetectorConfig()
    monday, _ = as_of_window(as_of)
    rows = filter_as_of(bundle.feedback, monday).reset_index(drop=True)  # step 1: nothing after the Sunday
    rows["official_stores"] = official_candidate_stores(rows, bundle.stores).to_numpy()
    rows["n_official_stores"] = rows["official_stores"].map(len).astype(int)
    tax = Taxonomy.from_frame(bundle.taxonomy)
    cal = bundle.calendar
    match = cal.loc[pd.to_datetime(cal["week_start"]).dt.normalize() == monday, "week_index"]
    if match.empty:
        raise ValueError(f"--as-of {as_of} is not inside week_calendar.csv")
    week = int(match.iloc[0])

    preds = _predict_rows(bundle, rows, clf_cfg, cache)
    n_labels = int(rows["feedback_id"].isin(bundle.labels["feedback_id"]).sum())
    table = build_week_table(rows, preds, bundle, tax, cfg)
    chosen = select_with_history(table, week, cfg)

    flags = []
    if not chosen.empty:
        rec = table.records[table.records["week"] == week]
        for r in chosen.itertuples():
            ev = rec[(rec["store"] == r.store) & (rec["type"] == r.type)].sort_values(
                ["conf", "created_at", "text", "feedback_id"], ascending=[False, True, True, True]
            )
            flags.append(
                {
                    "as_of_week_start": monday.strftime("%Y-%m-%d"),
                    "store_id": r.store,
                    "issue_type_id": r.type,
                    "confidence": round(float(r.score / (r.score + 3.0)), 4),
                    "evidence_feedback_ids": ";".join(ev["feedback_id"]),
                }
            )
    flags_df = pd.DataFrame(flags, columns=FLAG_COLS)
    if len(flags_df):
        own = pd.DataFrame({"feedback_id": rows["feedback_id"], "issue_type_id": preds["pred_issue"]})
        report = check_flag_evidence(flags_df, own, bundle)
        flags_df = flags_df[report.valid].reset_index(drop=True)
    return WeekResult(
        flags=flags_df,
        candidates=chosen,
        seconds=round(time.time() - t0, 2),
        n_rows_used=len(rows),
        n_training_labels=n_labels,
    )


def run_period(
    feedback_path: str | Path,
    as_ofs: Iterable[DateLike],
    cfg: DetectorConfig | None = None,
    clf_cfg: HeadConfig = SELECTED,
) -> tuple[pd.DataFrame, list[dict]]:
    """Call :func:`run_week` once per as-of date (sharing a model cache) and concatenate the flags."""
    bundle = load_bundle(feedback_path)
    cache = ModelCache()
    frames, log = [], []
    for a in as_ofs:
        res = run_week(bundle, a, cfg, clf_cfg, cache)
        frames.append(res.flags)
        log.append(
            {
                "as_of": str(pd.Timestamp(a).date()),
                "flags": len(res.flags),
                "seconds": res.seconds,
                "rows_used": res.n_rows_used,
                "training_labels": res.n_training_labels,
            }
        )
    flags = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=FLAG_COLS)
    return flags, log
