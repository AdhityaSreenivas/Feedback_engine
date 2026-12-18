"""Run detector configurations against injected incidents and score them with the organiser's lead rule."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace

import numpy as np
import pandas as pd

from ..detector import DetectorConfig, run_week
from ..detector.core import ModelCache, _predict_rows
from ..io import R5Bundle
from ..model_configs import SELECTED
from ..taxonomy import Taxonomy
from ..weeks import week_index_from_calendar
from .inject import Scenario, inject

LEAD_MIN, LEAD_MAX = -2, 4
KINDS = ["burst", "ramp", "spread", "cross_channel", "express", "hyper"]


def organic_context(bundle: R5Bundle, cache: ModelCache) -> dict:
    """Full-label model predictions for every organic row (proxy truth for unlabelled rows) and weekly type counts."""
    rows = bundle.feedback.copy()
    from ..attribution import official_candidate_stores

    rows["n_official_stores"] = official_candidate_stores(rows, bundle.stores).map(len).astype(int).to_numpy()
    preds = _predict_rows(bundle, rows, SELECTED, cache)
    week = week_index_from_calendar(rows["created_at"], bundle.calendar)
    truth = dict(zip(rows["feedback_id"], preds["pred_issue"], strict=False))
    lab = bundle.labels
    truth.update(zip(lab["feedback_id"], lab["issue_type_id"].str.strip().str.upper(), strict=False))
    t = pd.DataFrame({"type": rows["feedback_id"].map(truth), "week": week}).dropna()
    weekly = {k: g.groupby("week").size() for k, g in t.groupby("type")}
    return {"truth": truth, "weekly": weekly}


def make_scenarios(bundle: R5Bundle, seeds: Iterable[int], organic: dict) -> list[Scenario]:
    """One injected incident per seed, kind cycling, magnitude scaled so the naive rule fires 1-6 weeks after onset."""
    tax = Taxonomy.from_frame(bundle.taxonomy)
    cal = bundle.calendar
    hidden = sorted(cal.loc[cal["labelled_period"] == "test", "week_index"].astype(int))
    lab_counts = bundle.labels["issue_type_id"].str.strip().str.upper().value_counts()
    types = sorted(t for t in tax.operational_ids if lab_counts.get(t, 0) >= 15)
    stores = bundle.stores
    by_format = {f: sorted(g["store_id"]) for f, g in stores.groupby("format")}
    fmt_small = min(by_format, key=lambda f: stores.loc[stores["format"] == f, "avg_weekly_footfall"].mean())
    fmt_large = max(by_format, key=lambda f: stores.loc[stores["format"] == f, "avg_weekly_footfall"].mean())
    out = []
    for seed in seeds:
        rng = np.random.default_rng(seed)
        kind = KINDS[seed % len(KINDS)]
        itype = types[int(rng.integers(len(types)))]
        onset = int(rng.choice(hidden[: len(hidden) - 4]))
        pool = (
            by_format[fmt_small]
            if kind == "express"
            else by_format[fmt_large]
            if kind == "hyper"
            else sorted(stores["store_id"])
        )
        n_st = 3 if kind == "spread" else 1
        chosen = tuple(str(s) for s in rng.choice(pool, n_st, replace=False))
        # Shapes; magnitudes are then scaled until the organiser's naive rule fires 1-6 weeks after onset,
        # so every injected incident is one the naive detector would eventually catch (as the scored ones are).
        if kind == "burst":
            shape = [(1.0, 3.0, 4.0, 3.0)]
        elif kind == "spread":
            shape = [(1.0, 2.0, 3.0, 3.0)] * n_st
        elif kind == "cross_channel":
            shape = [(1.0, 1.0, 2.0, 2.0, 3.0)]
        else:  # ramp, express, hyper
            shape = [(1.0, 1.0, 2.0, 3.0, 4.0, 5.0)]
        lags_ = (0, 1, 2)[:n_st] if kind == "spread" else (0,)
        target = int(rng.integers(1, 7))
        mult = 1.0
        for _ in range(40):
            counts = tuple(tuple(round(x * mult) for x in sh) for sh in shape)
            if (
                _naive_after_onset(counts, lags_, onset, organic["weekly"].get(itype), cal, kind == "cross_channel")
                <= target
            ):
                break
            mult *= 1.25
        lags = (0, 1, 2)[:n_st] if kind == "spread" else (0,)
        decoy = rng.random() < 0.5
        dtype = None
        if decoy:
            others = [t for t in types if t != itype]
            dtype = others[int(rng.integers(len(others)))]
        out.append(
            Scenario(
                name=f"INJ-{seed}",
                kind=kind,
                issue_type=itype,
                stores=chosen,
                onset_week=onset,
                weekly_counts=counts,
                store_lags=lags,
                cross_channel=kind == "cross_channel",
                decoy_type=dtype,
                decoy_week=onset + int(rng.integers(0, 2)) if decoy else None,
                decoy_size=int(rng.integers(60, 121)) if decoy else 0,
                seed=seed,
            )
        )
    return out


def _naive_after_onset(counts, lags, onset, organic_type_weekly, cal, doubled: bool) -> int:
    from .inject import naive_week

    weeks = sorted(cal["week_index"].astype(int))
    chain = (
        (organic_type_weekly if organic_type_weekly is not None else pd.Series(dtype=float))
        .reindex(weeks, fill_value=0)
        .astype(float)
    )
    for c, lag in zip(counts, lags, strict=False):
        for i, n in enumerate(c):
            w = onset + lag + i
            if w in chain.index:
                chain[w] += n * (2 if doubled else 1)
    nw = naive_week(chain, onset)
    fired = chain[nw] > 0 and nw >= onset and (nw < max(weeks) or _fires(chain, nw))
    return nw - onset if fired else 99


def _fires(chain, w, history=8):
    prev = chain[[x for x in chain.index if w - history <= x < w]]
    mean, sd = float(prev.mean()), float(prev.std(ddof=0))
    return chain[w] > mean + 3 * max(sd, np.sqrt(mean), 1.0)


def evaluate(
    bundle: R5Bundle,
    scenario: Scenario,
    cfgs: dict[str, DetectorConfig],
    organic: dict,
    cache: ModelCache,
    holdout_frac: float = 0.0,
) -> list[dict]:
    """Inject ``scenario``, run every detector config over its weeks, and score each with the organiser lead rule."""
    inj = inject(bundle, scenario, organic["weekly"], holdout_frac)
    truth = {**organic["truth"], **inj.truth_types}
    inc = inj.incident.iloc[0]
    cal = bundle.calendar
    widx = dict(zip(cal["week_start"].dt.strftime("%Y-%m-%d"), cal["week_index"].astype(int), strict=False))
    onset, naive = widx[inc.onset_week_start], widx[inc.naive_detect_week_start]
    first = dict(zip(inc.store_ids.split(";"), [widx[x] for x in inc.store_first_week_starts.split(";")], strict=False))
    last_w = min(max(widx.values()), naive + 1)
    rows = []
    for name, cfg in cfgs.items():
        team, decoy_flags, flags_seen, other_flags, weeks_run = None, 0, 0, 0, 0
        for w in range(onset, last_w + 1):
            weeks_run += 1
            monday = cal.loc[cal["week_index"] == w, "week_start"].iloc[0]
            f = run_week(inj.bundle, monday, cfg, cache=cache).flags
            flags_seen += len(f)
            if scenario.decoy_type and w == scenario.decoy_week:
                decoy_flags = int((f["issue_type_id"] == scenario.decoy_type).sum())
            other_flags += int(((f["issue_type_id"] != scenario.issue_type) | ~f["store_id"].isin(first)).sum())
            for r in f.itertuples():
                good = sum(truth.get(x) == r.issue_type_id for x in r.evidence_feedback_ids.split(";"))
                if (
                    r.issue_type_id == scenario.issue_type
                    and r.store_id in first
                    and w >= first[r.store_id]
                    and good >= 2
                ):
                    team = w
                    break
            if team is not None:
                break
        lead = LEAD_MIN if team is None else int(np.clip(naive - team, LEAD_MIN, LEAD_MAX))
        rows.append(
            {
                "scenario": scenario.name,
                "seed": scenario.seed,
                "kind": scenario.kind,
                "issue_type": scenario.issue_type,
                "decoy": bool(scenario.decoy_type),
                "config": name,
                "onset_week": onset,
                "naive_week": naive,
                "naive_minus_onset": naive - onset,
                "detect_week": team,
                "lead_weeks": lead,
                "incident_score": (lead - LEAD_MIN) / (LEAD_MAX - LEAD_MIN),
                "decoy_flags": decoy_flags,
                "weeks_run": weeks_run,
                "flags_emitted": flags_seen,
                "flags_not_on_incident": other_flags,
            }
        )
    return rows


def grid(base: DetectorConfig) -> dict[str, DetectorConfig]:
    """A small, pre-declared tuning grid around the defaults."""
    out = {"default": base}
    for k, vals in {
        "evidence_min_confidence": [0.3, 0.7],
        "prior_strength_weeks": [2.0, 8.0],
        "cusum_weight": [0.0, 1.0],
        "chain_downweight": [0.0, 3.0],
        "channel_bonus": [0.0, 0.6],
        "repeat_strength_factor": [1.0, 3.0],
        "open_weeks": [2, 8, 13],
        "baseline_weeks": [4],
    }.items():
        for v in vals:
            out[f"{k}={v}"] = replace(base, **{k: v})
    return out
