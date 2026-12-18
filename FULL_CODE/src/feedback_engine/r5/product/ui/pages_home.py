"""Landing page and Operational Overview."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ...taxonomy import SEVERITY_ORDER
from ..overview import (
    Filters,
    apply_filters,
    distribution,
    flags_in,
    kpis,
    severity_distribution,
    team_workload,
    weekly_trend,
)
from . import theme as T
from . import viz as V
from .context import AppContext, read_json
from .hero import hero_html


def _highlights() -> list[tuple]:
    cls = read_json("audit/classifier.json").get("folds", {}).get("locked", {})
    sel, base, p1 = cls.get("selected", {}), cls.get("baseline", {}), cls.get("p1", {})
    bench = read_json("audit/min_score_confirm.json").get("summary", {}).get("min_score_4", {})
    inc = (read_json("phase3/score_public.json").get("incidents") or [{}])[0]
    prec = p1.get("queue_precision_vs_true_high_or_critical", {})
    return [
        (
            "Classification (locked weeks)",
            f"{sel.get('classification_score', 0):.3f}",
            f"organiser baseline {base.get('classification_score', 0):.3f} on the same rows",
            T.basis_badge("Estimated"),
        ),
        (
            "P1 safety precision",
            T.fmt_pct(prec.get("value")),
            f"{prec.get('num')} of {prec.get('den')} queued were truly high/critical",
            T.basis_badge("Estimated"),
        ),
        (
            "Detector vs naive rule",
            f"{bench.get('mean_incident_score', 0):.3f}",
            f"naive = 0.333; fresh synthetic incidents, {bench.get('detected')}/{bench.get('n')} detected",
            T.basis_badge("Estimated"),
        ),
        (
            "Public incident EX-1",
            f"+{inc.get('lead_weeks', 0)} week",
            f"flagged {inc.get('your_first_matching_flag', '')}, before the naive rule",
            T.basis_badge("Measured"),
        ),
        ("Hidden-split score", "Unknown", "scored by the organisers after submission", T.basis_badge("Unknown")),
    ]


def taxonomy_link(where, key: str) -> None:
    """A small button to the Issue taxonomy page, for readers who meet an IT or NI code."""
    if where.button("What do IT / NI codes mean?", key=f"tx_link_{key}", width="stretch", icon=":material/menu_book:"):
        st.session_state["_goto"] = "taxonomy"
        st.rerun()


def render_home(ctx: AppContext, start_demo) -> None:
    """Landing: one promise, proof near the top, three steps, the rules, the trust model, then the CTA."""
    b = ctx.bundle
    fb = b.feedback
    weeks = len(b.calendar)
    st.markdown(hero_html(b), unsafe_allow_html=True)
    c1, c2, c3, _ = st.columns([1.1, 1.1, 1.3, 1.9])
    c1.button("Start the judge demo", type="primary", width="stretch", on_click=start_demo)
    if c2.button("Open the overview", width="stretch"):
        st.session_state["_goto"] = "overview"
        st.rerun()
    taxonomy_link(c3, "home")
    st.markdown(
        "<div class='vs-marquee-head'><div class='vs-section-title'>Proof</div><div class='vs-meta'>Each number says "
        "how it was measured. Estimated: out-of-fold or held-out. Measured: counted directly. Unknown: not measurable "
        "before the organisers score the hidden split. Hover or tab to a card to pause.</div></div>"
        + T.marquee_html(_highlights()),
        unsafe_allow_html=True,
    )

    T.section("How it works", "Three steps every week, using only data up to that Sunday.")
    steps = [
        (
            "Read and classify",
            "Every record gets an issue type (33 types), a severity with the policy floor applied, and an actionable "
            "flag. The model is trained on the public labels and runs offline.",
        ),
        (
            "Route and escalate",
            "The owner team comes from the taxonomy. Safety risks go to a person for review (our target: same day); "
            "everything else goes to the owner's queue with a suggested next action.",
        ),
        (
            "Detect and brief",
            "Per store and issue, this week's count is compared with what that store normally sees. At most three flags "
            "a week. Each region gets a one-page brief.",
        ),
    ]
    cols = st.columns(3)
    for i, (col, (t, d)) in enumerate(zip(cols, steps, strict=False), 1):
        col.markdown(
            f'<div class="vs-card"><div class="vs-step"><div class="vs-step-n">{i}</div><div><b>{T.esc(t)}</b>'
            f'<div class="vs-meta" style="margin-top:6px;font-size:0.85rem;line-height:1.5">{T.esc(d)}</div></div></div></div>',
            unsafe_allow_html=True,
        )

    T.section("Routing and severity rules", "The same rules drive the queues, the briefs and the PDF.")
    r1, r2, r3 = st.columns(3)
    r1.markdown(
        f"{T.badge_html('P1 safety review', 'p1')}<div class='vs-rule' style='margin-top:8px'>type floor ≥ high AND "
        "severity ≥ high<br>OR severity = critical<br>one record is enough</div>",
        unsafe_allow_html=True,
    )
    r2.markdown(
        f"{T.badge_html('P2 emerging store issue', 'p2')}<div class='vs-rule' style='margin-top:8px'>detector flag<br>"
        "≥ 2 records at confidence ≥ 0.5<br>score ≥ minimum · ≤ 3 per week</div>",
        unsafe_allow_html=True,
    )
    r3.markdown(
        f"{T.badge_html('P3 weekly operational', 'p3')}<div class='vs-rule' style='margin-top:8px'>regional top 5<br>"
        "actionable per 1,000 footfall<br>× mean severity weight</div>",
        unsafe_allow_html=True,
    )

    T.section("Why you can trust what you see")
    t1, t2, t3 = st.columns(3)
    for col, (title, body) in zip(
        (t1, t2, t3),
        (
            (
                "Evidence, not anecdotes",
                "A flag cites at least two records from the same store, issue and week, with channels and days. One post "
                "is never presented as a systemic problem.",
            ),
            (
                "Unverified until a person says so",
                "Labels are AI predictions. Safety items stay unverified until reviewed; decisions are saved next to the "
                "prediction, which is never overwritten.",
            ),
            (
                "Honest numbers",
                "In-sample scores are never shown as accuracy. The hidden-split score is shown as unknown. Every rate "
                "states its week and its normalisation.",
            ),
        ),
        strict=False,
    ):
        col.markdown(
            f'<div class="vs-card"><b>{T.esc(title)}</b><div class="vs-meta" style="margin-top:6px;font-size:0.85rem;'
            f'line-height:1.5">{T.esc(body)}</div></div>',
            unsafe_allow_html=True,
        )

    T.section("The data in this session", "Counted from the organiser files at start-up.")
    T.kpi_row(
        [
            ("Records", T.fmt_int(len(fb)), f"{fb['created_at'].min():%d %b} to {fb['created_at'].max():%d %b %Y}"),
            ("Stores", T.fmt_int(len(b.stores)), f"{b.stores['region'].nunique()} regions"),
            ("Weeks", T.fmt_int(weeks), f"{len(ctx.flags)} detector flags submitted"),
            ("Labelled records", T.fmt_int(len(b.labels)), "public training labels"),
        ]
    )
    T.section("Explore")
    caps = [
        ("Regional briefs", "One-page PDF per region, same numbers as the dashboard.", "brief"),
        ("Emerging issues", "Detector flags with evidence and a plain explanation.", "emerging"),
        ("Safety review", "P1 queue with saved human decisions.", "safety"),
        ("Incident linking", "Cross-channel records linked into cards; nothing deleted.", "incidents"),
        ("Model credibility", "Six questions, each measured, estimated or unknown.", "credibility"),
        ("Custom dataset lab", "Validate and score your own data in a separate workspace.", "lab"),
    ]
    for row in (caps[:3], caps[3:]):
        cols = st.columns(3)
        for col, (t, d, key) in zip(cols, row, strict=False):
            with col:
                st.markdown(
                    f'<div class="vs-card"><b>{T.esc(t)}</b><div class="vs-meta">{T.esc(d)}</div></div>',
                    unsafe_allow_html=True,
                )
                if st.button(f"Open {t.lower()}", key=f"cap-{key}", width="stretch"):
                    st.session_state["_goto"] = key
                    st.rerun()
    T.callout(
        "The public-data score from evaluate.py (0.800) is not shown as accuracy: its classification part is "
        "measured on the labels the model was trained on.",
        "neutral",
        "Not an estimate.",
    )


def render_overview(ctx: AppContext) -> None:
    """Operational Overview with filters; every number is computed from the predictions and data."""
    T.page_header(
        "Operations",
        "Operational overview",
        "All records with their predicted issue, severity and route. Filter by period, place, channel, severity or issue.",
    )
    recs = ctx.records()
    lo, hi = recs["created_at"].min().date(), recs["created_at"].max().date()
    keys = ["ov_period", "ov_region", "ov_store", "ov_channel", "ov_sev", "ov_issue"]

    def _clear() -> None:
        for k in keys:
            st.session_state.pop(k, None)

    names = recs.drop_duplicates("issue_type_id").set_index("issue_type_id")["issue_type"].to_dict()
    with st.container(border=True):
        c = st.columns([1.3, 2.2, 1.6, 0.7])
        rng = c[0].date_input("Period", (lo, hi), min_value=lo, max_value=hi, key="ov_period")
        stores = c[1].multiselect(
            "Store", sorted(ctx.bundle.stores["store_name"]), key="ov_store", placeholder="All stores"
        )
        issues = c[2].multiselect(
            "Issue type",
            sorted(names),
            format_func=lambda i: f"{i} {names.get(i, '')}",
            key="ov_issue",
            placeholder="All issue types",
        )
        c[3].markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
        c[3].button("Clear all", on_click=_clear, width="stretch", help="Reset every filter")
        start0, end0 = (rng[0], rng[1]) if isinstance(rng, tuple | list) and len(rng) == 2 else (lo, hi)
        base = apply_filters(recs, Filters(pd.Timestamp(start0), pd.Timestamp(end0), stores=stores, issue_types=issues))
        # live facet counts: each facet's count reflects every other active filter, not its own
        sel_r = st.session_state.get("ov_region") or []
        sel_c = st.session_state.get("ov_channel") or []
        sel_s = st.session_state.get("ov_sev") or []
        in_r = base["region"].isin(sel_r) if sel_r else True
        in_c = base["channel"].isin(sel_c) if sel_c else True
        in_s = base["severity"].isin(sel_s) if sel_s else True
        reg_n = base.loc[in_c & in_s if sel_c or sel_s else base.index, "region"].value_counts()
        ch_n = base.loc[in_r & in_s if sel_r or sel_s else base.index, "channel"].value_counts()
        sev_n = base.loc[in_r & in_c if sel_r or sel_c else base.index, "severity"].value_counts()
        regions = st.pills(
            "Region",
            [r for r in sorted(ctx.bundle.stores["region"].unique())],
            selection_mode="multi",
            key="ov_region",
            format_func=lambda r: f"{r} {reg_n.get(r, 0):,}",
        )
        p = st.columns([1.5, 1])
        channels = p[0].pills(
            "Channel",
            sorted(recs["channel"].unique()),
            selection_mode="multi",
            key="ov_channel",
            format_func=lambda x: f"{x.replace('_', ' ')} {ch_n.get(x, 0):,}",
        )
        sevs = p[1].pills(
            "Severity",
            list(reversed(SEVERITY_ORDER)),
            selection_mode="multi",
            key="ov_sev",
            format_func=lambda x: f"{x} {sev_n.get(x, 0):,}",
        )
    regions, channels, sevs = regions or [], channels or [], sevs or []
    start, end = start0, end0
    f = Filters(pd.Timestamp(start), pd.Timestamp(end), regions, stores, channels, sevs, issues)
    df = apply_filters(recs, f)
    fl = flags_in(ctx.flags, ctx.bundle.stores, f)
    k = kpis(df, len(fl))
    T.kpi_row(
        [
            ("Records", T.fmt_int(k["records"]), f"{start:%d %b} – {end:%d %b %Y}"),
            (
                "Predicted actionable",
                T.fmt_int(k["actionable"]),
                T.fmt_pct(k["actionable"] / k["records"]) + " of records" if k["records"] else "",
            ),
            ("High / critical", T.fmt_int(k["high_or_critical"]), "predicted severity"),
            ("P1 safety items", T.fmt_int(k["p1"]), "escalation rule"),
            ("Emerging flags", T.fmt_int(k["flags"]), "submitted P2 flags in period"),
            ("Affected stores", T.fmt_int(k["affected_stores"]), "with an actionable record"),
        ]
    )
    if df.empty:
        T.empty_state("No records match these filters.")
        return
    st.caption(
        "Labels are model predictions (AI), not confirmed facts. Store-level filters use conservative attribution; records with no attributable store are counted only when no region or store filter is set."
    )

    tr = weekly_trend(df)
    peak = tr.loc[tr["records"].idxmax()]
    hc_share = tr["high_or_critical"].sum() / max(int(tr["records"].sum()), 1)
    a, b_ = st.columns(2)
    with a:
        st.markdown(
            V.panel(
                1,
                "volume",
                "Weekly volume",
                "Records and predicted-actionable records per week. Hover a week for exact counts.",
                V.area_chart(
                    tr, "week_start", [("records", "Records", V.BLUE), ("actionable", "Actionable", V.RUST)], "records"
                ),
                (f"{int(peak['records']):,}", f"peak week, {pd.Timestamp(peak['week_start']):%d %b}"),
            ),
            unsafe_allow_html=True,
        )
    with b_:
        st.markdown(
            V.panel(
                2,
                "risk",
                "Weekly risk",
                "High/critical records and P1 safety items per week.",
                V.area_chart(
                    tr,
                    "week_start",
                    [("high_or_critical", "High/critical", V.RUST), ("p1", "P1", V.SEV["critical"])],
                    "records",
                ),
                (T.fmt_pct(hc_share), "of records high/critical"),
            ),
            unsafe_allow_html=True,
        )

    # region x week skyline: share of records predicted high/critical (a rate, so busy regions do not dominate)
    rw = df.assign(region=df["region"].replace("", "Unattributed"))
    rw = rw[rw["region"] != "Unattributed"]
    if rw["week_start"].nunique() > 1 and len(rw):
        g = rw.groupby(["region", "week_start"]).agg(n=("feedback_id", "size"), hc=("high_or_critical", "sum"))
        mat = (100 * g["hc"] / g["n"]).unstack("week_start").sort_index()
        mat.columns = pd.to_datetime(mat.columns)
        mat = mat[sorted(mat.columns)[-16:]]
        by_r = (100 * rw.groupby("region")["high_or_critical"].mean()).sort_values(ascending=False)
        top_cell = mat.stack().idxmax()
        stats = V.side_stats(
            [
                ("Highest region", by_r.index[0], f"{by_r.iloc[0]:.1f}% high/critical over the period"),
                ("Lowest region", by_r.index[-1], f"{by_r.iloc[-1]:.1f}%"),
                ("Hottest bar shown", f"{mat.stack().max():.1f}%", f"{top_cell[0]}, week of {top_cell[1]:%d %b %Y}"),
            ]
        )
        st.markdown(
            V.panel(
                3,
                "risk skyline",
                "High/critical share by region and week",
                f"Each bar is one region in one week (last {mat.shape[1]} weeks shown); height and shade = % of that "
                "week's records predicted high or critical. Hover a bar for its value.",
                f'<div class="vz-side"><div>{V.skyline(mat, "High/critical", "% of records")}</div><div>{stats}</div></div>',
            ),
            unsafe_allow_html=True,
        )

    a, b_ = st.columns(2)
    with a:
        sv = severity_distribution(df)
        items = [(str(r.severity), float(r.records), V.SEV.get(str(r.severity), V.INK3)) for r in sv.itertuples()]
        st.markdown(
            V.panel(
                4,
                "severity mix",
                "By severity",
                "Predicted severity after the policy floor.",
                V.donut(items, f"{int(sv['records'].sum()):,}", "records"),
            ),
            unsafe_allow_html=True,
        )
    with b_:
        ch = distribution(df, "channel")
        cols = [V.BLUE, V.RUST, V.GREEN, "#f2a600", "#6a4ce2"]
        items = [
            (str(r.channel).replace("_", " "), float(r.records), cols[i % len(cols)])
            for i, r in enumerate(ch.itertuples())
        ]
        st.markdown(
            V.panel(
                5,
                "channels",
                "By channel",
                "Where the records came from.",
                V.donut(items, str(len(ch)), "channels"),
            ),
            unsafe_allow_html=True,
        )

    a, b_ = st.columns(2)
    with a:
        h1, h2 = st.columns([3, 1.6])
        with h1:
            T.section("Top issue types", "15 most frequent predicted issue types.")
        taxonomy_link(h2, "overview")
        it = distribution(df, "issue_type_id").head(15)
        it["issue"] = it["issue_type_id"] + " " + it["issue_type_id"].map(names).fillna("").str.slice(0, 38)
        T.show(T.bar(it, "issue", "records", title_val="Records", height=380))
    with b_:
        T.section("Team workload", "Actionable operational records per owner team.")
        tw = team_workload(df)
        st.dataframe(
            tw.rename(
                columns={
                    "owner": "Owner team",
                    "actionable": "Actionable",
                    "p1": "of which P1",
                    "other": "P2/P3",
                    "stores": "Stores",
                }
            ),
            hide_index=True,
            width="stretch",
        )
