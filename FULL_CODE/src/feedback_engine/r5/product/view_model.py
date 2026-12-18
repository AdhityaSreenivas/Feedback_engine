"""One weekly view-model for the RT-05 product.

The five regional PDFs and every dashboard page are rendered from :class:`WeekView`, so their numbers cannot
diverge (a reconciliation test checks the PDFs against it).

Rules (see the build plan, section 7):

* **Week window.** Only records created in the as-of week (Monday-Sunday) and the week before are used; nothing
  after the as-of Sunday is ever read.
* **Regional attribution.** A record belongs to a region when the conservative product attribution resolves it
  to exactly one store (its ``store_id``, or a unique whole-word locality in the text). Unresolved operational
  records go to the chain-level section instead of being forced into a region.
* **Top-5 ranking.** For region R and operational type i, over actionable records:
  ``rate_i = 1000 x count / sum(avg_weekly_footfall of R's stores)`` and
  ``priority_i = rate_i x mean severity weight``. Ties: more P1 records, then more affected stores, then
  issue_type_id ascending.
* **Trend.** ``rate_i`` this week against last week: up if it rose more than ``trend_up``, down if it fell more
  than ``trend_down``, flat otherwise, NEW if last week had none.
* **Escalation.** P1 safety review: a record predicted in a type whose taxonomy floor is high or above, with
  severity at least high, or any record predicted critical. A single record is enough; status stays
  Unverified until a person confirms. P2: detector flags. P3: the regional top 5.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from ..attribution import METHOD_STORE_ID, product_attribution
from ..io import R5Bundle
from ..taxonomy import SEVERITY_RANK, Taxonomy
from ..weeks import DateLike, as_of_window
from .association import Association, associate
from .config import ProductConfig
from .pii import mask_pii
from .safety import lexicon_categories


def escalation_rule(top_n: int = 5, wider_p1: bool = False) -> str:
    """The escalation rule as the briefs and dashboard state it, for a brief of ``top_n`` issues."""
    p1 = (
        "P1 safety review (wider rule, optional setting on): any record predicted high or critical, whatever its type."
        if wider_p1
        else "P1 safety review: any record predicted in a type whose taxonomy severity floor is high or above (with "
        "severity at least high), or any record predicted critical."
    )
    return (
        f"{p1} One record is enough; it stays Unverified "
        "until a person confirms it. P2 emerging store issue: a detector flag with at least 2 same-week evidence "
        f"records, routed to the owner function. P3 weekly operational: the regional top {top_n}."
    )


ESCALATION_RULE = escalation_rule()
SYNTHETIC_NOTICE = (
    "RT-05 data is synthetic (organiser-generated). Labels shown are model predictions, not confirmed facts."
)
TREND_SYMBOL = {
    "up": "UP",
    "down": "DOWN",
    "flat": "FLAT",
    "new": "NEW",
}  # plain text: renders identically in PDF fonts


@dataclass
class Quote:
    """A verbatim (PII-masked) quote shown under an issue, with its id, channel, date and attribution."""

    feedback_id: str
    channel: str
    date: str
    attribution: str
    text: str


@dataclass
class IssueRow:
    """One ranked issue of a regional brief: rates, trend, severity mix, owner, stores and quotes."""

    rank: int
    issue_type_id: str
    issue_type: str
    owner: str
    count: int
    count_prev: int
    rate: float
    rate_prev: float
    trend: str  # up | down | flat | new
    priority: float
    severity_mix: dict
    n_p1: int
    affected_stores: list
    quotes: list = field(default_factory=list)


@dataclass
class RegionView:
    """Everything one regional brief shows for the week."""

    region: str
    n_stores: int
    footfall: float
    n_records: int
    n_actionable: int
    top_issues: list
    flags: pd.DataFrame
    p1: pd.DataFrame


@dataclass
class WeekView:
    """The single weekly view-model rendered by both the PDFs and the dashboard."""

    as_of: str
    week_start: str
    prev_week_start: str
    regions: dict
    chain_level: pd.DataFrame
    flags: pd.DataFrame
    safety_queue: pd.DataFrame
    possible_safety: pd.DataFrame  # lexicon matches outside P1 (second opinion; never changes a prediction)
    team_queues: dict
    store_network: pd.DataFrame
    records: pd.DataFrame
    config: dict
    association: Association | None = None
    precision_statement: str = ""

    @property
    def week_end(self) -> str:
        """The Sunday of the week: the last day whose feedback the view uses."""
        return (pd.Timestamp(self.week_start) + pd.Timedelta(days=6)).strftime("%Y-%m-%d")

    @property
    def coverage(self) -> str:
        """The data window in words, for the PDF and the screen."""
        return f"Data through {self.week_end} (week {self.week_start} to {self.week_end})"


def trend_of(rate: float, rate_prev: float, cfg: ProductConfig) -> str:
    """Trend label of a rate against last week: up / down beyond the configured change, new if last week was 0."""
    if rate_prev == 0:
        return "new" if rate > 0 else "flat"
    change = (rate - rate_prev) / rate_prev
    if change > cfg.trend_up:
        return "up"
    if change < -cfg.trend_down:
        return "down"
    return "flat"


def _prepare_records(
    bundle: R5Bundle,
    predictions: pd.DataFrame,
    start: pd.Timestamp,
    end: pd.Timestamp,
    tax: Taxonomy,
    wider_p1: bool = False,
) -> pd.DataFrame:
    fb = bundle.feedback
    rows = fb[(fb["created_at"] >= start) & (fb["created_at"] < end)].copy()
    pred = predictions[["feedback_id", "issue_type_id", "severity", "actionable"]].copy()
    pred["actionable"] = pd.to_numeric(pred["actionable"]).astype(int)
    rows = rows.merge(pred, on="feedback_id", how="inner")
    att = product_attribution(rows, bundle.stores)
    rows = pd.concat([rows.reset_index(drop=True), att.reset_index(drop=True)], axis=1)
    stores = bundle.stores.set_index("store_id")
    rows["region"] = rows["attributed_store_id"].map(stores["region"]).fillna("")
    rows["store_name"] = rows["attributed_store_id"].map(stores["store_name"]).fillna("")
    rows["owner"] = rows["issue_type_id"].map(lambda i: tax.owner(i))
    rows["operational"] = rows["issue_type_id"].map(lambda i: tax.is_operational(i))
    high_floor = tax.high_floor_ids
    sev_rank = rows["severity"].map(SEVERITY_RANK)
    rows["p1"] = (rows["issue_type_id"].isin(high_floor) & (sev_rank >= SEVERITY_RANK["high"])) | (
        sev_rank >= SEVERITY_RANK["critical"]
    )
    if wider_p1:
        rows["p1"] = rows["p1"] | (sev_rank >= SEVERITY_RANK["high"])
    monday = start + pd.Timedelta(days=7)
    rows["this_week"] = rows["created_at"] >= monday
    return rows


def _quotes(recs: pd.DataFrame, cfg: ProductConfig) -> list:
    r = recs.sort_values(["p1", "severity_rank", "created_at", "feedback_id"], ascending=[False, False, True, True])
    out = []
    for x in r.head(cfg.quotes_per_issue).itertuples():
        text = mask_pii(" ".join(str(x.text).split()))
        if len(text) > cfg.quote_chars:
            text = text[: cfg.quote_chars - 1].rstrip() + "\u2026"
        method = "store id" if x.attribution_method == METHOD_STORE_ID else "locality named in text"
        out.append(Quote(x.feedback_id, x.channel, x.created_at.strftime("%Y-%m-%d"), method, text))
    return out


def build_week_view(
    bundle: R5Bundle,
    predictions: pd.DataFrame,
    flags: pd.DataFrame,
    as_of: DateLike,
    cfg: ProductConfig | None = None,
    precision_statement: str = "",
) -> WeekView:
    """Build the single weekly view-model that both the PDFs and the dashboard render."""
    cfg = cfg or ProductConfig()
    tax = Taxonomy.from_frame(bundle.taxonomy)
    monday, next_monday = as_of_window(as_of)
    prev_monday = monday - pd.Timedelta(days=7)
    recs = _prepare_records(bundle, predictions, prev_monday, next_monday, tax, cfg.p1_escalate_all_high)
    recs["severity_rank"] = recs["severity"].map(SEVERITY_RANK)
    names = dict(
        zip(bundle.taxonomy["issue_type_id"].str.strip().str.upper(), bundle.taxonomy["issue_type"], strict=False)
    )
    stores = bundle.stores.copy()
    stores["avg_weekly_footfall"] = stores["avg_weekly_footfall"].astype(float)

    fl = flags.copy()
    if len(fl):
        fl = fl[fl["as_of_week_start"] == monday.strftime("%Y-%m-%d")].copy()
    fl["region"] = fl["store_id"].map(stores.set_index("store_id")["region"]) if len(fl) else pd.Series(dtype=str)
    fl["store_name"] = (
        fl["store_id"].map(stores.set_index("store_id")["store_name"]) if len(fl) else pd.Series(dtype=str)
    )
    if len(fl):
        fl["issue_type"] = fl["issue_type_id"].map(names)
        fl["owner"] = fl["issue_type_id"].map(lambda i: tax.owner(i))
        fl["n_evidence"] = fl["evidence_feedback_ids"].str.split(";").map(len)

    assoc = associate(recs, monday)
    recs = recs.merge(assoc.record_state, on="feedback_id", how="left")
    cur = recs[recs["this_week"]].copy()
    cur["lexicon_categories"] = lexicon_categories(cur).to_numpy()
    regions = {}
    for region, st in stores.groupby("region"):
        foot = float(st["avg_weekly_footfall"].sum())
        r_all = recs[recs["region"] == region]
        act = r_all[r_all["actionable"].eq(1) & r_all["operational"]]
        rows = []
        for itype, g in act.groupby("issue_type_id"):
            now, prev = g[g["this_week"]], g[~g["this_week"]]
            if now.empty:
                continue
            rate, rate_prev = 1000 * len(now) / foot, 1000 * len(prev) / foot
            weight = float(now["severity"].map(cfg.severity_weights).mean())
            mix = {s: int((now["severity"] == s).sum()) for s in ("critical", "high", "medium", "low")}
            rows.append(
                IssueRow(
                    rank=0,
                    issue_type_id=itype,
                    issue_type=names.get(itype, itype),
                    owner=tax.owner(itype),
                    count=len(now),
                    count_prev=len(prev),
                    rate=round(rate, 3),
                    rate_prev=round(rate_prev, 3),
                    trend=trend_of(rate, rate_prev, cfg),
                    priority=round(rate * weight, 3),
                    severity_mix=mix,
                    n_p1=int(now["p1"].sum()),
                    affected_stores=sorted(now["store_name"].unique()),
                    quotes=_quotes(now, cfg),
                )
            )
        rows.sort(key=lambda x: (-x.priority, -x.n_p1, -len(x.affected_stores), x.issue_type_id))
        top = rows[: cfg.top_n]
        for i, x in enumerate(top, 1):
            x.rank = i
        rc = cur[cur["region"] == region]
        p1 = rc[rc["p1"]].sort_values(["severity_rank", "created_at"], ascending=[False, True])
        regions[region] = RegionView(
            region=region,
            n_stores=len(st),
            footfall=foot,
            n_records=len(rc),
            n_actionable=int(rc["actionable"].sum()),
            top_issues=top,
            flags=fl[fl["region"] == region].reset_index(drop=True) if len(fl) else fl,
            p1=p1[
                ["feedback_id", "created_at", "store_name", "channel", "issue_type_id", "severity", "text"]
            ].reset_index(drop=True),
        )

    unresolved = cur[(cur["attributed_store_id"] == "") & cur["operational"] & cur["actionable"].eq(1)]
    chain_level = (
        unresolved.groupby("issue_type_id")
        .agg(count=("feedback_id", "size"), p1=("p1", "sum"))
        .reset_index()
        .assign(
            issue_type=lambda d: d["issue_type_id"].map(names),
            owner=lambda d: d["issue_type_id"].map(lambda i: tax.owner(i)),
        )
        .sort_values(["count", "issue_type_id"], ascending=[False, True])
        .reset_index(drop=True)
    )

    ps = cur[~cur["p1"] & (cur["lexicon_categories"] != "")].copy()
    ps["issue_type"] = ps["issue_type_id"].map(names)
    ps["status"] = "Possible (lexicon only)"
    ps["text"] = ps["text"].map(mask_pii)
    possible_safety = ps.sort_values(["created_at", "feedback_id"])[
        [
            "feedback_id",
            "created_at",
            "region",
            "store_name",
            "channel",
            "issue_type_id",
            "issue_type",
            "severity",
            "lexicon_categories",
            "status",
            "text",
        ]
    ].reset_index(drop=True)

    sq = cur[cur["p1"]].copy()
    sq["issue_type"] = sq["issue_type_id"].map(names)
    sq["status"] = "Unverified"
    sq["review_target"] = cfg.safety_review_target + " (our recommendation, not an organiser SLA)"
    sq["text"] = sq["text"].map(mask_pii)
    safety_queue = sq.sort_values(["severity_rank", "created_at"], ascending=[False, True])[
        [
            "feedback_id",
            "created_at",
            "region",
            "store_name",
            "attribution_method",
            "channel",
            "issue_type_id",
            "issue_type",
            "owner",
            "severity",
            "lexicon_categories",
            "status",
            "review_target",
            "text",
        ]
    ].reset_index(drop=True)

    act_now = cur[cur["actionable"].eq(1) & cur["operational"]].copy()
    act_now["issue_type"] = act_now["issue_type_id"].map(names)
    act_now["text"] = act_now["text"].map(mask_pii)
    act_now["priority"] = np.where(act_now["p1"], "P1", "P3")
    flagged = set(zip(fl["store_id"], fl["issue_type_id"], strict=False)) if len(fl) else set()
    act_now.loc[
        [(s, t) in flagged for s, t in zip(act_now["attributed_store_id"], act_now["issue_type_id"], strict=False)],
        "priority",
    ] = "P2"
    act_now.loc[act_now["p1"], "priority"] = "P1"
    act_now["status"] = "Open"
    team_queues = {
        owner: g.sort_values(["priority", "severity_rank", "created_at"], ascending=[True, False, True])[
            [
                "feedback_id",
                "created_at",
                "priority",
                "region",
                "store_name",
                "channel",
                "issue_type_id",
                "issue_type",
                "severity",
                "status",
                "text",
            ]
        ].reset_index(drop=True)
        for owner, g in act_now.groupby("owner")
    }

    per_store = (
        cur[cur["attributed_store_id"] != ""]
        .groupby("attributed_store_id")
        .agg(records=("feedback_id", "size"), actionable=("actionable", "sum"), p1=("p1", "sum"))
    )
    net = (
        stores.set_index("store_id")[["store_name", "region", "format", "avg_weekly_footfall"]]
        .join(per_store)
        .fillna({"records": 0, "actionable": 0, "p1": 0})
    )
    net[["records", "actionable", "p1"]] = net[["records", "actionable", "p1"]].astype(int)
    net["actionable_per_1000_footfall"] = (1000 * net["actionable"] / net["avg_weekly_footfall"]).round(3)
    net["flags_this_week"] = [sum(1 for s, _ in flagged if s == sid) for sid in net.index]
    store_network = (
        net.reset_index()
        .sort_values(["actionable_per_1000_footfall", "store_id"], ascending=[False, True])
        .reset_index(drop=True)
    )

    return WeekView(
        as_of=str(pd.Timestamp(as_of).date()),
        week_start=monday.strftime("%Y-%m-%d"),
        prev_week_start=prev_monday.strftime("%Y-%m-%d"),
        regions=regions,
        chain_level=chain_level,
        flags=fl.reset_index(drop=True),
        safety_queue=safety_queue,
        possible_safety=possible_safety,
        team_queues=team_queues,
        store_network=store_network,
        records=cur.reset_index(drop=True),
        config=cfg.to_dict(),
        precision_statement=precision_statement,
        association=assoc,
    )


def top_issue_table(region: RegionView) -> pd.DataFrame:
    """The brief's top-issue table exactly as both the PDF and the dashboard show it."""
    return pd.DataFrame(
        [
            {
                "Rank": x.rank,
                "Issue": f"{x.issue_type_id} {x.issue_type}",
                "Owner": x.owner,
                "This week": x.count,
                "Last week": x.count_prev,
                "Rate /1k footfall": f"{x.rate:.3f}",
                "Prev rate": f"{x.rate_prev:.3f}",
                "Trend": TREND_SYMBOL[x.trend],
                "Severity mix": " ".join(f"{k[0].upper()}{v}" for k, v in x.severity_mix.items() if v),
                "P1": x.n_p1,
                "Stores": len(x.affected_stores),
            }
            for x in region.top_issues
        ]
    )


def precision_statement_from(locked_fold: dict) -> str:
    """Precision statement text from the locked-fold JSON (out-of-fold, run once), as the evaluator reports it."""
    p = (locked_fold.get("result", {}).get("official", {}) or {}).get("precision_statement") or {}
    if "escalated_records" not in p:
        return ""
    return (
        f"Precision (locked out-of-fold weeks, scored once): of {p['escalated_records']} records marked actionable, "
        f"{100 * p['escalated_truly_actionable']:.1f}% truly were; of {p['escalated_high_or_critical']} also marked "
        f"high/critical, {100 * p['escalated_high_or_critical_truly_actionable']:.1f}% were truly actionable."
    )
