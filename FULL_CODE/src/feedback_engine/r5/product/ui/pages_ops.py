"""Operations pages: Regional Brief, Emerging Issues, Safety Review, Team Queues, Incident Explorer, Store Network."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

from ...detector import run_week
from ...detector.core import ModelCache
from ...settings import detector_settings
from ..association import EXACT, PROBABLE
from ..pdf import region_history, render_region_pdf
from ..review_store import LINK_VERDICTS
from ..view_model import TREND_SYMBOL, escalation_rule
from . import theme as T
from . import viz as V
from .context import AppContext, read_json
from .flows import evidence_flow
from .review import review_panel, review_table, store

TREND_TONE = {"up": "p1", "new": "p2", "flat": "neutral", "down": "ok"}
ACTIONS = {
    "Store Ops": "Store manager to check the floor/process today and log the fix.",
    "HR": "HR business partner to speak with the store manager and staff involved.",
    "Supply Chain": "Replenishment team to check stock and delivery for the store and SKU.",
    "Merchandising": "Category team to check the product, label or price and pull stock if needed.",
    "Digital": "Digital team to check the order/app journey and contact the customer.",
}


def _match(df: pd.DataFrame, **filters: list) -> pd.DataFrame:
    """Rows whose columns are in the chosen values; an empty choice means all."""
    m = pd.Series(True, index=df.index)
    for col, vals in filters.items():
        if vals:
            m &= df[col].isin(vals)
    return df[m]


def _names(ctx: AppContext) -> dict:
    t = ctx.bundle.taxonomy
    return dict(zip(t["issue_type_id"].str.strip().str.upper(), t["issue_type"], strict=False))


def _week_caption(view) -> str:
    return f"Week of {view.week_start} (Monday–Sunday). Trend compares with the week of {view.prev_week_start}."


# ------------------------------------------------------------------------------------------------ regional brief
def render_brief(ctx: AppContext, week: str) -> None:
    view = ctx.view(week)
    regions = sorted(view.regions)
    c1, c2 = st.columns([1, 3])
    region = c1.selectbox("Region", regions, key="brief_region")
    rv = view.regions[region]
    c2.markdown(
        f"<div style='padding-top:30px' class='vs-meta'>{T.esc(_week_caption(view))}</div>", unsafe_allow_html=True
    )
    T.band_header(
        "Operations · P3 weekly",
        f"Regional brief: {region}",
        "The one-page brief each regional head receives; the PDF has the same numbers.",
        [
            ("Stores", rv.n_stores, f"{rv.footfall:,.0f} weekly footfall"),
            ("Records this week", T.fmt_int(rv.n_records), "attributed to the region"),
            ("Predicted actionable", T.fmt_int(rv.n_actionable), "AI prediction"),
            ("P1 safety items", len(rv.p1), "unverified until reviewed"),
            ("Emerging flags", len(rv.flags), "P2 this week"),
        ],
    )
    hist = region_history(ctx.records(), view.week_start)
    hr = hist[hist["region"] == region].sort_values("week_start")
    if len(hr) > 1:
        last, prev = hr.iloc[-1], hr.iloc[-2]
        delta = int(last["actionable"] - prev["actionable"])
        st.markdown(
            V.panel(
                1,
                "region trend",
                f"{region}: the last {len(hr)} weeks",
                "Records, predicted actionable and P1 items per week, up to this week (no later data).",
                V.area_chart(
                    hr.assign(week_start=pd.to_datetime(hr["week_start"])),
                    "week_start",
                    [("records", "Records", V.BLUE), ("actionable", "Actionable", V.RUST), ("p1", "P1", V.GREEN)],
                    "records per week",
                    width=1000,
                    height=230,
                ),
                (f"{delta:+,d}", "actionable vs last week"),
            ),
            unsafe_allow_html=True,
        )
    T.section(
        "Top issues",
        "Ranking: actionable records per 1,000 footfall × mean severity weight; ties by P1 count, stores, id.",
    )
    if not rv.top_issues:
        T.empty_state("No actionable operational issues in this region this week.")
    for x in rv.top_issues:
        mix = " ".join(f"{k[0].upper()}{v}" for k, v in x.severity_mix.items() if v)
        head = (
            f"#{x.rank}  {x.issue_type_id} {x.issue_type}  ·  {x.count} this week (last week {x.count_prev})  ·  "
            f"{TREND_SYMBOL[x.trend]}  ·  {len(x.affected_stores)} store(s)"
        )
        with st.expander(head, expanded=x.rank == 1):
            st.markdown(
                f"{T.badge_html(TREND_SYMBOL[x.trend], TREND_TONE[x.trend])} {T.badge_html(x.owner, 'info')} "
                f"{T.badge_html(f'{x.n_p1} P1', 'p1' if x.n_p1 else 'neutral')} "
                f"<span class='vs-meta'>rate {x.rate:.3f} /1k footfall (prev {x.rate_prev:.3f}) · severity {T.esc(mix)}</span>",
                unsafe_allow_html=True,
            )
            st.markdown(f"**Stores:** {T.esc(', '.join(x.affected_stores))}")
            st.markdown(
                f"**Recommended action:** {T.esc(ACTIONS.get(x.owner, 'Owner team to review the records and act.'))}"
            )
            for q in x.quotes:
                st.markdown(
                    f"<div class='vs-quote'>{T.esc(q.text)}<div class='vs-meta'>{T.esc(q.feedback_id)} · {T.esc(q.channel)} · "
                    f"{T.esc(q.date)} · attributed by {T.esc(q.attribution)}</div></div>",
                    unsafe_allow_html=True,
                )
    a, b = st.columns(2)
    with a:
        T.section(
            "P2 emerging store issues", "Detector flags for this region this week: candidates, not confirmed incidents."
        )
        if len(rv.flags):
            st.dataframe(
                rv.flags[["store_name", "issue_type_id", "issue_type", "owner", "n_evidence", "confidence"]],
                hide_index=True,
                width="stretch",
            )
        else:
            T.empty_state("No flags for this region this week.")
    with b:
        T.section("P1 safety items", "Unverified until a person confirms them (Safety Review Queue).")
        if len(rv.p1):
            st.dataframe(
                rv.p1[["feedback_id", "store_name", "issue_type_id", "severity", "text"]],
                hide_index=True,
                width="stretch",
                height=220,
            )
        else:
            T.empty_state("No P1 items in this region this week.")
    T.callout(
        escalation_rule(view.config["top_n"], view.config.get("p1_escalate_all_high", False)),
        "info",
        "Escalation rule.",
    )
    T.callout(view.precision_statement, "neutral", "Precision statement.")
    with tempfile.TemporaryDirectory() as tmp:
        pth = Path(tmp) / "brief.pdf"
        render_region_pdf(view, region, pth, hist)
        st.download_button(
            "Download one-page PDF",
            pth.read_bytes(),
            file_name=f"brief_{region}_{view.week_start}.pdf",
            mime="application/pdf",
            type="primary",
        )


# ------------------------------------------------------------------------------------------------ emerging issues
@st.cache_resource(show_spinner="Re-running the detector on data up to this Sunday", max_entries=6)
def _detect(_ctx: AppContext, week: str):
    return run_week(_ctx.bundle, week, cfg=detector_settings(), cache=ModelCache())


def render_emerging(ctx: AppContext, week: str) -> None:
    view = ctx.view(week)
    total = ctx.flags
    T.band_header(
        "Operations · P2 emerging",
        "Emerging store issues",
        "Flags raised by the weekly detector: a store and issue whose count this week is unusually high for that store. "
        "A flag is a candidate for investigation, not a confirmed incident.",
        [
            ("Flags this week", len(view.flags), view.week_start),
            ("Flags in the submission", len(total), f"{total['as_of_week_start'].nunique()} weeks with a flag"),
            ("Weekly budget", detector_settings().max_flags_per_week, "at most, never a quota"),
            ("Minimum score", f"{detector_settings().min_score:g}", "weaker candidates are never flagged"),
        ],
    )
    with st.expander("How the detector decides (plain language)", expanded=False):
        st.markdown(
            "1. **Only the past.** Rows created after this week's Sunday are dropped first; the classifier is retrained on "
            "the labels that exist by then.\n"
            "2. **Expected level.** For each store and issue, the expected weekly count comes from the store's footfall and "
            "its own last 8 weeks (shrunk toward the chain average, so a quiet store is not judged on two records).\n"
            "3. **Surprise.** A Gamma–Poisson tail probability asks: how unlikely is this week's count if nothing changed? "
            "The score is −log10 of that probability, plus a **ramp** term when the count has been rising for two weeks.\n"
            "4. **Not a chain-wide wave.** If the same issue rises across the whole chain, the store's score is down-weighted.\n"
            "5. **Evidence.** A flag needs at least 2 records predicted with confidence ≥ 0.5 and a score ≥ the minimum; at "
            "most 3 flags a week, highest score first.\n\n"
            "Confidence in the flags file = score / (score + 3)."
        )
    if view.flags.empty:
        T.empty_state("No flags were submitted for this week.")
        return
    res = _detect(ctx, week)
    cand = res.candidates.copy()
    flagged = set(zip(view.flags["store_id"], view.flags["issue_type_id"], strict=False))
    cand["flagged"] = [(s, t) in flagged for s, t in zip(cand["store"], cand["type"], strict=False)]
    stream = read_json("audit/stream.json")
    pub = {(f["as_of_week_start"], f["store_id"], f["issue_type_id"]) for f in stream.get("public_incident_flags", [])}
    inc = (read_json("phase3/score_public.json").get("incidents") or [{}])[0]
    names = _names(ctx)
    fb = ctx.bundle.feedback.set_index("feedback_id")
    for f in view.flags.itertuples():
        c = cand[(cand["store"] == f.store_id) & (cand["type"] == f.issue_type_id)]
        c = c.iloc[0] if len(c) else None
        ids = f.evidence_feedback_ids.split(";")
        tag = (
            T.badge_html("Public incident EX-1", "ok") if (view.week_start, f.store_id, f.issue_type_id) in pub else ""
        )
        with st.container(border=True):
            st.markdown(
                f"**{T.esc(f.store_name)}** · {T.code_html(f.issue_type_id, names.get(f.issue_type_id, ''))} "
                f"{T.esc(names.get(f.issue_type_id, ''))} &nbsp;"
                f"{T.badge_html('P2 candidate', 'p2')} {T.badge_html(f.owner, 'info')} {tag}",
                unsafe_allow_html=True,
            )
            if c is not None:
                T.kpi_row(
                    [
                        ("Observed this week", int(c["n"]), f"{int(c['n_conf'])} predicted with confidence ≥ 0.5"),
                        ("Expected", f"{c['expected']:.2f}", "from footfall and own history"),
                        ("Score", f"{c['score']:.2f}", f"confidence {float(f.confidence):.2f}"),
                        ("Ramp term", f"{c['ramp']:.2f}", "rising for two weeks" if c["ramp"] > 0 else "no ramp"),
                        ("Chain-wide ratio", f"{c['chain_ratio']:.2f}", f"down-weight ×{c['downweight']:.2f}"),
                    ]
                )
                st.markdown(
                    evidence_flow(
                        ids,
                        int(c["n"]),
                        float(c["expected"]),
                        f"{f.store_name} · {f.issue_type_id} {names.get(f.issue_type_id, '')}",
                        [
                            T.badge_html("P2 candidate", "p2"),
                            T.badge_html(f"score {c['score']:.2f}", "neutral"),
                            T.badge_html(f.owner, "info"),
                        ],
                    ),
                    unsafe_allow_html=True,
                )
                ratio = c["n"] / c["expected"] if c["expected"] else float("inf")
                st.markdown(
                    f"**Why:** {int(c['n'])} records against about {c['expected']:.1f} expected "
                    f"({'∞' if ratio == float('inf') else f'{ratio:.1f}×'}), corroborated by {len(ids)} cited records."
                )
            if tag and inc:
                st.caption(
                    f"Lead (measured on the one public incident): onset {inc.get('onset_week_start')}, naive detector "
                    f"{inc.get('naive_detect_week_start')}, ours {inc.get('your_first_matching_flag')} → +{inc.get('lead_weeks')} week."
                )
            else:
                st.caption("Lead cannot be measured for this flag: the public data labels only one incident.")
            with st.expander(f"{len(ids)} evidence records"):
                ev = fb.loc[[i for i in ids if i in fb.index], ["created_at", "channel", "text"]].reset_index()
                st.dataframe(ev, hide_index=True, width="stretch")
    T.section(
        "All candidates this week", "Every store/issue pair the detector scored; flagged rows are the submitted flags."
    )
    show = cand[
        [
            "flagged",
            "store_name",
            "type",
            "n",
            "n_conf",
            "expected",
            "surprise",
            "ramp",
            "chain_ratio",
            "downweight",
            "score",
        ]
    ]
    st.dataframe(
        show.rename(
            columns={"type": "issue", "n": "observed", "n_conf": "confident", "chain_ratio": "chain ratio"}
        ).round(3),
        hide_index=True,
        width="stretch",
        height=300,
    )
    st.caption("Corroboration counts distinct records, channels and days; the data has no reporter identity.")


# ------------------------------------------------------------------------------------------------ safety queue
def render_safety(ctx: AppContext, week: str) -> None:
    view = ctx.view(week)
    names = _names(ctx)
    T.page_header(
        "Operations · P1 safety",
        "Safety review queue",
        f"Records the escalation rule sends to a person. Review target: {view.config['safety_review_target']} "
        "(our recommendation, not an organiser SLA).",
    )
    sq = view.safety_queue.copy()
    sq["reason"] = [
        "predicted critical" if s == "critical" else f"{i} has a high severity floor and severity is {s}"
        for i, s in zip(sq["issue_type_id"], sq["severity"], strict=False)
    ]
    latest = store().latest()
    reviewed = int(sq["feedback_id"].isin(latest["feedback_id"]).sum()) if len(latest) else 0
    T.kpi_row(
        [
            ("P1 items this week", len(sq), view.week_start),
            ("Reviewed by a person", reviewed, f"{len(sq) - reviewed} still AI-only"),
            ("Critical", int((sq["severity"] == "critical").sum()), "predicted"),
            ("Lexicon second opinion", len(view.possible_safety), "possible items outside P1"),
        ]
    )
    T.callout(
        "Every item shows the model's prediction (AI) until a person records a decision. Decisions are stored with the "
        "prediction they reviewed; the prediction itself is never overwritten.",
        "ai",
        "AI prediction vs human decision.",
    )
    c = st.columns(3)
    reg = c[0].multiselect("Region", sorted(x for x in sq["region"].unique() if x), key="sq_region")
    sev = c[1].multiselect("Severity", ["critical", "high"], key="sq_sev")
    own = c[2].multiselect("Owner", sorted(sq["owner"].unique()), key="sq_owner")
    f = _match(sq, region=reg, severity=sev, owner=own)
    fid = review_table(
        f,
        f"sq-{week}",
        [
            "feedback_id",
            "created_at",
            "region",
            "store_name",
            "issue_type_id",
            "severity",
            "owner",
            "reason",
            "lexicon_categories",
            "text",
        ],
    )
    if fid:
        review_panel(f[f["feedback_id"] == fid].iloc[0], sorted(names), "safety", names)
    T.section(
        "Possible items (lexicon only)",
        "The deterministic safety word list matched these, but the classifier did not place them in P1. A second opinion; it never changes a prediction.",
    )
    fid2 = review_table(
        view.possible_safety,
        f"ps-{week}",
        [
            "feedback_id",
            "created_at",
            "region",
            "store_name",
            "issue_type_id",
            "severity",
            "lexicon_categories",
            "text",
        ],
        height=260,
    )
    if fid2:
        review_panel(
            view.possible_safety[view.possible_safety["feedback_id"] == fid2].iloc[0],
            sorted(names),
            "possible_safety",
            names,
        )
    T.callout(
        escalation_rule(view.config["top_n"], view.config.get("p1_escalate_all_high", False)),
        "info",
        "Escalation rule.",
    )


# ------------------------------------------------------------------------------------------------ team queues
def render_teams(ctx: AppContext, week: str) -> None:
    view = ctx.view(week)
    names = _names(ctx)
    T.page_header(
        "Operations · routing",
        "Team action queues",
        "Actionable operational records routed to the owner team from the taxonomy.",
    )
    allq = (
        pd.concat([q.assign(owner=o) for o, q in view.team_queues.items()], ignore_index=True)
        if view.team_queues
        else pd.DataFrame()
    )
    if allq.empty:
        T.empty_state("No actionable records this week.")
        return
    end = pd.Timestamp(view.week_start) + pd.Timedelta(days=7)
    allq["age (days)"] = ((end - pd.to_datetime(allq["created_at"])).dt.total_seconds() / 86400).round(1)
    allq["suggested next action"] = allq["owner"].map(ACTIONS).fillna("Owner team to review and act.")
    T.kpi_row(
        [
            (o, len(q), f"{int((q['priority'] == 'P1').sum())} P1 · {int((q['priority'] == 'P2').sum())} P2")
            for o, q in sorted(view.team_queues.items())
        ]
    )
    c = st.columns(3)
    team = c[0].multiselect("Team", sorted(view.team_queues), key="tq_team")
    reg = c[1].multiselect("Region", sorted(x for x in allq["region"].unique() if x), key="tq_region")
    pri = c[2].multiselect("Priority", ["P1", "P2", "P3"], key="tq_pri")
    f = _match(allq, owner=team, region=reg, priority=pri)
    st.caption(
        "P1 = safety rule; P2 = the record's store and issue were flagged this week; P3 = other actionable records (weekly top-issue work)."
    )
    fid = review_table(
        f,
        f"tq-{week}",
        [
            "feedback_id",
            "priority",
            "owner",
            "age (days)",
            "region",
            "store_name",
            "issue_type_id",
            "severity",
            "suggested next action",
            "text",
        ],
        height=380,
    )
    if fid:
        review_panel(f[f["feedback_id"] == fid].iloc[0], sorted(names), "team", names)
    T.section(
        "Chain-level records",
        "Actionable records with no attributable store: tracked for the owner team, not forced into a region.",
    )
    st.dataframe(view.chain_level, hide_index=True, width="stretch")


# ------------------------------------------------------------------------------------------------ incident explorer
def render_incidents(ctx: AppContext, week: str) -> None:
    view = ctx.view(week)
    a = view.association
    T.page_header(
        "Operations · stretch goal",
        "Incident explorer",
        "Records that look like the same incident are linked into one card, so a team sees the incident once. This is "
        "linking, not deletion: every record stays in the predictions, flags, counts and evidence.",
    )
    counts = a.record_state["association_state"].value_counts()
    n_rec = len(view.records)
    T.kpi_row(
        [
            ("Records this week", T.fmt_int(n_rec), "all kept"),
            (
                "Probable cards",
                int((a.cards["label"] == "probable").sum()) if len(a.cards) else 0,
                "strong cross-channel links",
            ),
            ("Possible cards", int((a.cards["label"] == "possible").sum()) if len(a.cards) else 0, "weaker links"),
            (
                "Records in a card",
                int(a.record_state["card_id"].astype(str).str.len().gt(0).sum()) if "card_id" in a.record_state else 0,
                "still counted individually",
            ),
        ]
    )
    T.callout(
        f"Proof of no deletion: this week has {n_rec} records in the view and {len(a.record_state)} records in the link "
        f"table; the flags file and predictions are untouched. Links are 'probable' or 'possible', never confirmed: the data "
        "has no reporter identity.",
        "ok",
        "Linking, not deletion.",
    )
    st.dataframe(counts.rename("records").rename_axis("association state"), width="stretch")
    sample = read_json("phase4/association_manual_sample.json").get("by_state", {})
    pr = sample.get("PROBABLE_CROSS_CHANNEL_COPY", {})
    po = sample.get("POSSIBLE_SAME_INCIDENT", {})
    hs = store().link_summary()
    c1, c2 = st.columns(2)
    with c1:
        st.markdown(
            f"{T.badge_html('AI-judged sample', 'ai')} probable links judged the same incident in {pr.get('yes')} of {pr.get('n')} "
            f"sampled pairs; possible links in {po.get('yes')} of {po.get('n')}. Judged by an AI assistant blinded to the link state, not by a person.",
            unsafe_allow_html=True,
        )
    with c2:
        if len(hs):
            st.markdown(T.badge_html("Human-reviewed in this dashboard", "human"), unsafe_allow_html=True)
            st.dataframe(hs, hide_index=True, width="stretch")
        else:
            st.markdown(
                f"{T.badge_html('Human review', 'unknown')} no link has been reviewed by a person yet; use the verdict buttons in a card below.",
                unsafe_allow_html=True,
            )
    show_possible = st.toggle("Also show possible (low-confidence) cards", value=False)
    cards = a.cards if show_possible else a.cards[a.cards["label"] == "probable"]
    if cards.empty:
        T.empty_state("No incident cards for this week.")
        return
    fb_idx = ctx.bundle.feedback.set_index("feedback_id")
    names = _names(ctx)
    st.caption(f"{len(cards)} cards.")
    for c in cards.head(40).itertuples():
        ids = c.feedback_ids.split(";")
        with st.expander(
            f"{c.label.upper()} · {c.issue_type_id} {names.get(c.issue_type_id, '')} · {c.store or 'unattributed'} · {c.n_records} records ({c.channels})"
        ):
            st.dataframe(
                fb_idx.loc[ids, ["created_at", "channel", "text"]].reset_index(),
                hide_index=True,
                width="stretch",
            )
            links = a.links[a.links["feedback_id_a"].isin(ids) | a.links["feedback_id_b"].isin(ids)]
            for ln in links.head(6).itertuples():
                label = "probable" if ln.state in (EXACT, PROBABLE) else "possible"
                cols = st.columns([3, 1, 1, 1])
                cols[0].markdown(
                    f"<span class='vs-meta'>{T.esc(ln.feedback_id_a)} ↔ {T.esc(ln.feedback_id_b)} · {T.esc(ln.state.lower())} · similarity {ln.similarity:.2f} · {ln.hours_apart:.0f} h apart</span>",
                    unsafe_allow_html=True,
                )
                for col, verdict in zip(cols[1:], LINK_VERDICTS, strict=False):
                    if col.button(verdict.capitalize(), key=f"lv-{ln.feedback_id_a}-{ln.feedback_id_b}-{verdict}"):
                        store().link_decision(ln.feedback_id_a, ln.feedback_id_b, label, verdict)
                        st.toast(f"Saved: {verdict}")
                        st.rerun()


# ------------------------------------------------------------------------------------------------ store network
def render_stores(ctx: AppContext, week: str) -> None:
    view = ctx.view(week)
    T.page_header(
        "Operations · network", "Store network", "Every store this week, and any store's history across all weeks."
    )
    net = view.store_network
    T.section("This week", "Actionable records per 1,000 weekly footfall, highest first.")
    T.show(
        T.bar(
            net.head(20),
            "store_name",
            "actionable_per_1000_footfall",
            title_val="Actionable per 1,000 footfall",
            height=420,
        )
    )
    st.dataframe(net, hide_index=True, width="stretch", height=280)
    T.section("Store history")
    recs = ctx.records()
    name = st.selectbox("Store", sorted(ctx.bundle.stores["store_name"]), key="store_hist")
    r = recs[recs["store_name"] == name]
    wk = (
        r.groupby("week_start")
        .agg(records=("feedback_id", "size"), actionable=("actionable", "sum"), p1=("p1", "sum"))
        .reset_index()
    )
    sid = ctx.bundle.stores.loc[ctx.bundle.stores["store_name"] == name, "store_id"].iloc[0]
    fl = ctx.flags[ctx.flags["store_id"] == sid]
    T.kpi_row(
        [
            ("Records", T.fmt_int(len(r)), "all weeks"),
            ("Actionable", T.fmt_int(r["actionable"].sum()), "predicted"),
            ("P1", int(r["p1"].sum()), "safety items"),
            ("Flags", len(fl), "submitted"),
        ]
    )
    if len(wk):
        T.show(
            T.lines(
                wk,
                "week_start",
                ["records", "actionable"],
                labels={"records": "Records", "actionable": "Actionable"},
                height=220,
            )
        )
        top = (
            r[r["actionable"].eq(1)]
            .groupby(["issue_type_id", "issue_type"])
            .size()
            .rename("actionable")
            .reset_index()
            .sort_values("actionable", ascending=False)
            .head(8)
        )
        st.dataframe(top, hide_index=True, width="stretch")
    if len(fl):
        st.dataframe(fl[["as_of_week_start", "issue_type_id", "confidence"]], hide_index=True, width="stretch")
