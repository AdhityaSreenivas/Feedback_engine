"""Whole-period records frame and the Operational Overview statistics.

The frame uses the same predictions, the same conservative product attribution and the same P1 rule as the
weekly view-model, so a one-week, one-region filter here reproduces the regional brief's headline numbers (a
test checks this).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from ..attribution import product_attribution
from ..io import R5Bundle
from ..lab.metrics import p1_mask
from ..taxonomy import SEVERITY_ORDER, SEVERITY_RANK, Taxonomy
from ..weeks import week_mondays


def period_records(bundle: R5Bundle, predictions: pd.DataFrame, wider_p1: bool = False) -> pd.DataFrame:
    """Every feedback row with its prediction, attribution, region, owner, P1 flag and week Monday.

    ``wider_p1`` applies the optional wider P1 rule (every predicted high-severity record).
    """
    tax = Taxonomy.from_frame(bundle.taxonomy)
    pred = predictions[["feedback_id", "issue_type_id", "severity", "actionable"]].copy()
    pred["actionable"] = pd.to_numeric(pred["actionable"]).astype(int)
    rows = bundle.feedback.merge(pred, on="feedback_id", how="inner").reset_index(drop=True)
    att = product_attribution(rows, bundle.stores).reset_index(drop=True)
    rows = pd.concat([rows, att], axis=1)
    st = bundle.stores.set_index("store_id")
    names = dict(
        zip(bundle.taxonomy["issue_type_id"].str.strip().str.upper(), bundle.taxonomy["issue_type"], strict=False)
    )
    rows["region"] = rows["attributed_store_id"].map(st["region"]).fillna("")
    rows["store_name"] = rows["attributed_store_id"].map(st["store_name"]).fillna("")
    rows["issue_type"] = rows["issue_type_id"].map(names)
    rows["owner"] = rows["issue_type_id"].map(tax.owner)
    rows["operational"] = rows["issue_type_id"].map(tax.is_operational)
    rows["severity_rank"] = rows["severity"].map(SEVERITY_RANK)
    rows["high_or_critical"] = rows["severity_rank"] >= SEVERITY_RANK["high"]
    rows["p1"] = p1_mask(rows, tax).to_numpy()
    if wider_p1:
        rows["p1"] = rows["p1"] | rows["high_or_critical"].to_numpy()
    rows["week_start"] = week_mondays(rows["created_at"])
    return rows


@dataclass
class Filters:
    """Overview filters; empty lists mean 'all'."""

    start: pd.Timestamp | None = None
    end: pd.Timestamp | None = None  # inclusive date
    regions: list = field(default_factory=list)
    stores: list = field(default_factory=list)
    channels: list = field(default_factory=list)
    severities: list = field(default_factory=list)
    issue_types: list = field(default_factory=list)


def apply_filters(df: pd.DataFrame, f: Filters) -> pd.DataFrame:
    """Rows matching every set filter."""
    m = np.ones(len(df), dtype=bool)
    if f.start is not None:
        m &= (df["created_at"] >= pd.Timestamp(f.start)).to_numpy()
    if f.end is not None:
        m &= (df["created_at"] < pd.Timestamp(f.end) + pd.Timedelta(days=1)).to_numpy()
    for col, vals in (
        ("region", f.regions),
        ("store_name", f.stores),
        ("channel", f.channels),
        ("severity", f.severities),
        ("issue_type_id", f.issue_types),
    ):
        if vals:
            m &= df[col].isin(vals).to_numpy()
    return df[m]


def flags_in(flags: pd.DataFrame, stores: pd.DataFrame, f: Filters) -> pd.DataFrame:
    """Submitted flags whose as-of week falls in the filter's date range and match region/store/issue filters."""
    fl = flags.copy()
    st = stores.set_index("store_id")
    fl["region"] = fl["store_id"].map(st["region"])
    fl["store_name"] = fl["store_id"].map(st["store_name"])
    wk = pd.to_datetime(fl["as_of_week_start"])
    m = np.ones(len(fl), dtype=bool)
    if f.start is not None:
        m &= (wk + pd.Timedelta(days=6) >= pd.Timestamp(f.start).normalize()).to_numpy()
    if f.end is not None:
        m &= (wk <= pd.Timestamp(f.end)).to_numpy()
    for col, vals in (("region", f.regions), ("store_name", f.stores), ("issue_type_id", f.issue_types)):
        if vals:
            m &= fl[col].isin(vals).to_numpy()
    return fl[m]


def kpis(df: pd.DataFrame, n_flags: int) -> dict:
    """Headline numbers for the filtered records."""
    act = df["actionable"].eq(1)
    return {
        "records": len(df),
        "actionable": int(act.sum()),
        "high_or_critical": int(df["high_or_critical"].sum()),
        "p1": int(df["p1"].sum()),
        "flags": int(n_flags),
        "affected_stores": int(df.loc[act & (df["attributed_store_id"] != ""), "attributed_store_id"].nunique()),
    }


def distribution(df: pd.DataFrame, col: str, order: list | None = None) -> pd.DataFrame:
    """Record counts by ``col`` (records and actionable records)."""
    g = df.groupby(col).agg(records=("feedback_id", "size"), actionable=("actionable", "sum")).reset_index()
    if order:
        g[col] = pd.Categorical(g[col], [o for o in order if o in set(g[col])], ordered=True)
        g = g.sort_values(col)
    else:
        g = g.sort_values("records", ascending=False)
    return g.reset_index(drop=True)


def severity_distribution(df: pd.DataFrame) -> pd.DataFrame:
    """Counts by predicted severity in severity order (most severe first)."""
    return distribution(df, "severity", list(reversed(SEVERITY_ORDER)))


def weekly_trend(df: pd.DataFrame) -> pd.DataFrame:
    """Per week: records, actionable, high/critical and P1."""
    g = (
        df.groupby("week_start")
        .agg(
            records=("feedback_id", "size"),
            actionable=("actionable", "sum"),
            high_or_critical=("high_or_critical", "sum"),
            p1=("p1", "sum"),
        )
        .reset_index()
    )
    g["week_start"] = pd.to_datetime(g["week_start"])
    return g


def team_workload(df: pd.DataFrame) -> pd.DataFrame:
    """Actionable operational records per owner team, split by P1 and other."""
    a = df[df["actionable"].eq(1) & df["operational"]]
    g = a.groupby("owner").agg(
        actionable=("feedback_id", "size"), p1=("p1", "sum"), stores=("attributed_store_id", "nunique")
    )
    g["other"] = g["actionable"] - g["p1"]
    return g.reset_index().sort_values("actionable", ascending=False).reset_index(drop=True)
