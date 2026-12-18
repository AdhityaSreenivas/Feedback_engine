"""Issue taxonomy reference: every IT/NI code with its name, owner team, severity floor and counts.

Everything comes from the organiser's issue_taxonomy.csv (through the taxonomy loader) and the data. The
grouping into families by code range is ours, for reading; the CSV has no family column.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ...taxonomy import SEVERITY_ORDER, Taxonomy
from . import theme as T
from .context import AppContext

FLOOR_TONE = {"low": "neutral", "medium": "p2", "high": "p1", "critical": "p1"}


def family(code: str, actionable: bool) -> str:
    """Reading group by code range (ours, not an organiser column)."""
    if not actionable:
        return "Non-issues"
    n = int("".join(ch for ch in code if ch.isdigit()) or 0)
    if n <= 13:
        return "Store operations and staff"
    if n <= 22:
        return "Supply chain and product"
    return "Digital and online orders"


FAMILIES = ["Store operations and staff", "Supply chain and product", "Digital and online orders", "Non-issues"]
FAMILY_NOTE = {
    "Store operations and staff": "Queues, staffing, conduct, hygiene, safety, upkeep and equipment in the store.",
    "Supply chain and product": "Stock, freshness, expiry, contamination, labels, prices and the range carried.",
    "Digital and online orders": "Delivery, missing or damaged items, app, payments, refunds, loyalty and billing.",
    "Non-issues": "Praise, general comments and spam: kept for counting, never routed or escalated.",
}


def taxonomy_table(ctx: AppContext) -> pd.DataFrame:
    """One row per code: name, family, owner, floor, actionable, reason, examples and counts."""
    raw = ctx.bundle.taxonomy.copy()
    tax = Taxonomy.from_frame(raw.astype(str))
    labels = ctx.bundle.labels["issue_type_id"].str.upper().value_counts()
    preds = (
        ctx.predictions["issue_type_id"].str.upper().value_counts()
        if ctx.predictions is not None
        else pd.Series(dtype=int)
    )
    rows = []
    for r in raw.astype(str).itertuples():
        code = r.issue_type_id.strip().upper()
        act = tax.is_operational(code)
        rows.append(
            {
                "code": code,
                "name": tax.names[code],
                "family": family(code, act),
                "owner": tax.owner(code),
                "floor": tax.floor(code),
                "actionable": act,
                "reason": getattr(r, "policy_reason", "").strip(),
                "description": getattr(r, "description", "").strip(),
                "examples": getattr(r, "examples", "").strip(),
                "labelled": int(labels.get(code, 0)),
                "predicted": int(preds.get(code, 0)),
            }
        )
    return pd.DataFrame(rows)


CSS = """
<style>
.tx-fam { display: flex; align-items: baseline; gap: 10px; margin: 18px 0 8px; }
.tx-fam b { font-size: var(--t20); color: var(--ink); }
.tx-fam span { color: var(--ink2); font-size: var(--t14); }
.tx-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(290px, 1fr)); gap: 12px; }
.tx-card { display: flex; flex-direction: column; background: #fff; border: 1px solid var(--line); border-radius: 12px; padding: 12px 14px; position: relative;
           box-shadow: 0 1px 2px rgba(28,27,25,.04), 0 8px 22px -16px rgba(28,27,25,.22);
           transition: transform 160ms var(--ease), box-shadow 160ms var(--ease); }
.tx-card:hover { transform: translateY(-3px); box-shadow: 0 2px 4px rgba(28,27,25,.05), 0 16px 30px -18px rgba(28,27,25,.32); }
.tx-card.hi { border-left: 3px solid #a3271a; }
.tx-card.med { border-left: 3px solid #94520a; }
.tx-top { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.tx-code { font-family: var(--mono); font-size: 13px; font-weight: 500; color: #fff; background: #1c1b19; border-radius: 6px; padding: 2px 7px; }
.tx-name { font-weight: 600; color: var(--ink); margin: 8px 0 4px; line-height: 1.35; }
.tx-desc { font-size: 12.5px; color: var(--ink2); line-height: 1.45; }
.tx-tags { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 8px; }
.tx-ex { font-size: 12px; color: var(--ink2); margin: 8px 0 10px; border-left: 2px solid var(--line2); padding-left: 8px; font-style: italic; }
.tx-n { margin-top: auto !important; display: grid; grid-template-columns: 1fr 1fr; gap: 6px; margin-top: 10px; border-top: 1px solid var(--line); padding-top: 8px; }
.tx-n div { font-size: 11px; color: var(--ink3); text-transform: uppercase; letter-spacing: .06em; }
.tx-n b { display: block; font-family: var(--mono); font-size: 16px; color: var(--ink); font-weight: 500; text-transform: none; letter-spacing: 0; }
@media (prefers-reduced-motion: no-preference) { .tx-card { animation: vsUp 420ms var(--ease) both; } }
</style>
"""


def _card(r) -> str:
    cls = "hi" if r.floor in ("high", "critical") else ("med" if r.floor == "medium" else "")
    floor = T.badge_html(f"floor: {r.floor}", FLOOR_TONE.get(r.floor, "neutral"))
    act = T.badge_html("actionable", "ok") if r.actionable else T.badge_html("not actionable", "neutral")
    owner = T.badge_html(r.owner, "info") if r.actionable else ""
    reason = T.badge_html(f"why: {r.reason}", "warn") if r.reason else ""
    ex = r.examples.split(" | ")[0] if r.examples else ""
    exh = f'<div class="tx-ex">"{T.esc(ex)}"</div>' if ex else ""
    return (
        f'<div class="tx-card {cls}" id="tx-{T.esc(r.code)}"><div class="tx-top"><span class="tx-code">{T.esc(r.code)}</span>'
        f"{floor}</div><div class='tx-name'>{T.esc(r.name)}</div><div class='tx-desc'>{T.esc(r.description)}</div>"
        f"<div class='tx-tags'>{owner}{act}{reason}</div>{exh}"
        f"<div class='tx-n'><div>labelled (training)<b>{r.labelled:,}</b></div>"
        f"<div>predicted (all records)<b>{r.predicted:,}</b></div></div></div>"
    )


def render_taxonomy(ctx: AppContext) -> None:
    """The reference page: search, filters, family groups of code cards, and a plain table."""
    df = taxonomy_table(ctx)
    n_act = int(df["actionable"].sum())
    it, ni = df[df["actionable"]]["code"], df[~df["actionable"]]["code"]
    it_rng, ni_rng = f"{it.iloc[0]}-{it.iloc[-1]}", f"{ni.iloc[0]}-{ni.iloc[-1]}" if len(ni) else ""
    safety = df[df["floor"].isin(["high", "critical"]) & df["reason"].eq("safety")]
    ex_code = safety["code"].iloc[0] if len(safety) else df["code"].iloc[0]
    T.band_header(
        "Reference",
        "Issue taxonomy: what the IT and NI codes mean",
        f"Every record gets one of these codes. {it_rng} are issues routed to an owner team; {ni_rng} are non-issues "
        "(not actionable). Names, owners, severity floors and reasons come from the organiser's issue_taxonomy.csv.",
        [
            ("Codes", len(df), f"{n_act} issue types + {len(df) - n_act} non-issues"),
            ("Owner teams", df.loc[df["actionable"], "owner"].nunique(), "who acts on a routed record"),
            (
                "High severity floor",
                int(df["floor"].isin(["high", "critical"]).sum()),
                "one record can reach P1 safety review",
            ),
            ("Labelled records", T.fmt_int(df["labelled"].sum()), "training labels from the organisers"),
        ],
    )
    st.markdown(CSS, unsafe_allow_html=True)
    T.callout(
        f"A severity floor is the lowest severity a record of that type can have: a {ex_code} record "
        f"({df.set_index('code').loc[ex_code, 'name']}) is at least {df.set_index('code').loc[ex_code, 'floor']} "
        "even if worded mildly. P1 safety review takes high-floor types at high severity, or anything "
        "critical. The four family groups below are ours, by code range, for reading; the CSV has no family column.",
        "info",
        "How to read it.",
    )
    with st.container(border=True):
        c = st.columns([2, 1.4, 1.4, 1])
        q = c[0].text_input("Search", key="tx_q", placeholder="Code, name, description or example")
        owners = c[1].multiselect("Owner team", sorted(df["owner"].unique()), key="tx_owner", placeholder="All")
        floors = c[2].multiselect(
            "Severity floor", [s for s in SEVERITY_ORDER if s in set(df["floor"])], key="tx_floor", placeholder="All"
        )
        view = c[3].radio("View", ["Cards", "Table"], key="tx_view", horizontal=True)
    m = pd.Series(True, index=df.index)
    if q.strip():
        hay = (df["code"] + " " + df["name"] + " " + df["description"] + " " + df["examples"]).str.lower()
        m &= hay.str.contains(q.strip().lower(), regex=False)
    if owners:
        m &= df["owner"].isin(owners)
    if floors:
        m &= df["floor"].isin(floors)
    sub = df[m]
    if sub.empty:
        T.empty_state("No code matches these filters.")
        return
    if view == "Table":
        st.dataframe(
            sub[["code", "name", "family", "owner", "floor", "actionable", "reason", "labelled", "predicted"]].rename(
                columns={
                    "code": "Code",
                    "name": "Issue type",
                    "family": "Group (ours)",
                    "owner": "Owner team",
                    "floor": "Severity floor",
                    "actionable": "Actionable",
                    "reason": "Floor reason",
                    "labelled": "Labelled",
                    "predicted": "Predicted",
                }
            ),
            hide_index=True,
            width="stretch",
            height=min(38 + 35 * len(sub), 900),
        )
        return
    for fam in FAMILIES:
        g = sub[sub["family"] == fam]
        if g.empty:
            continue
        rng = f"{g['code'].iloc[0]}-{g['code'].iloc[-1]}" if len(g) > 1 else g["code"].iloc[0]
        st.markdown(
            f"<div class='tx-fam'><b>{T.esc(fam)}</b><span>{T.esc(rng)} · {T.esc(FAMILY_NOTE[fam])}</span></div>"
            f"<div class='tx-grid'>{''.join(_card(r) for r in g.itertuples())}</div>",
            unsafe_allow_html=True,
        )
