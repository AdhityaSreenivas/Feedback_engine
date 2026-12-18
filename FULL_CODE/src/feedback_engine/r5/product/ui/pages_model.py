"""Model pages: Model & Evaluation Lab, Model Credibility, As-of Replay, Requirement Coverage."""

from __future__ import annotations

import io
from dataclasses import replace
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from ...attribution import official_candidate_stores
from ...detector import FLAG_COLS, run_week
from ...detector.core import ModelCache
from ...settings import detector_settings
from ...taxonomy import SEVERITY_ORDER
from ...weeks import as_of_window
from ..credibility import build_dimensions
from ..requirements import LIMITED, PENDING, VERIFIED, coverage_table
from . import theme as T
from .context import FULL_CODE, AppContext, data_dir, read_json
from .flows import classify_flow
from .pages_home import taxonomy_link
from .review import store

SEV = list(SEVERITY_ORDER)


@st.cache_resource(show_spinner="Training the submitted classifier on the public labels (about 10 s, once)")
def official_model():
    """The submitted configuration trained on all public labels (as the predictions file was made)."""
    from ...lab.runner import train_official

    return train_official(data_dir())


def _conf_long(d: dict) -> pd.DataFrame:
    """Evaluator crosstab dict {predicted: {true: n}} -> long frame."""
    df = pd.DataFrame(d).reindex(index=SEV, columns=SEV).fillna(0).astype(int)
    long = df.rename_axis("true").reset_index().melt(id_vars="true", var_name="predicted", value_name="count")
    return long


def _fold_table() -> pd.DataFrame:
    cls = read_json("audit/classifier.json").get("folds", {})
    label = {
        "dev_a": "Dev A (weeks 1–7 → 8–9)",
        "dev_b": "Dev B (weeks 1–9 → 10–11)",
        "locked": "Locked (1–11 → 12–13, run once)",
    }
    rows = [
        {
            "evaluation": "Training (in-sample)",
            "basis": "Not an estimate",
            "ours": "not shown",
            "organiser baseline": "not shown",
            "note": "Scored on the labels it was trained on (1.0 = memorisation); never shown as accuracy.",
        }
    ]
    for k in ("dev_a", "dev_b", "locked"):
        f = cls.get(k, {})
        rows.append(
            {
                "evaluation": label[k],
                "basis": "Estimated (out-of-fold)",
                "ours": f"{f.get('selected', {}).get('classification_score', 0):.4f}",
                "organiser baseline": f"{f.get('baseline', {}).get('classification_score', 0):.4f}",
                "note": f"{f.get('n_test')} test rows"
                + ("; used for selection" if k != "locked" else "; nothing tuned after"),
            }
        )
    rows.append(
        {
            "evaluation": "Hidden split",
            "basis": "Unknown",
            "ours": "Unknown",
            "organiser baseline": "Unknown",
            "note": "Scored by the organisers after submission.",
        }
    )
    return pd.DataFrame(rows)


def _baseline_chart() -> alt.Chart:
    cls = read_json("audit/classifier.json").get("folds", {})
    rows = []
    for k, name in (("dev_a", "Dev A"), ("dev_b", "Dev B"), ("locked", "Locked")):
        f = cls.get(k, {})
        for who, key in (("Our model", "selected"), ("Organiser baseline", "baseline")):
            for m, lab in (
                ("classification_score", "Composite"),
                ("issue_type_macro_f1", "Issue F1"),
                ("severity_weighted_f1", "Severity F1"),
                ("actionable_f1", "Actionable F1"),
            ):
                rows.append({"fold": name, "model": who, "metric": lab, "value": f.get(key, {}).get(m, 0)})
    df = pd.DataFrame(rows)
    df = df[df["fold"] == "Locked"]
    color = alt.Color(
        "model:N",
        scale=alt.Scale(domain=["Our model", "Organiser baseline"], range=[T.SERIES[0], T.SERIES[1]]),
        title=None,
    )
    ch = (
        alt.Chart(df)
        .mark_bar(cornerRadiusEnd=4)
        .encode(
            x=alt.X("metric:N", sort=["Composite", "Issue F1", "Severity F1", "Actionable F1"], title=None),
            xOffset="model:N",
            y=alt.Y("value:Q", scale=alt.Scale(domain=[0, 1]), title="Score (locked fold)"),
            color=color,
            tooltip=["model", "metric", alt.Tooltip("value:Q", format=".4f")],
        )
    )
    return T._base(ch, 260)


def _render_official_lab(ctx: AppContext) -> None:
    locked = read_json("phase2/locked_fold.json").get("result", {})
    cls = read_json("audit/classifier.json").get("folds", {}).get("locked", {})
    p1 = cls.get("p1", {})
    off = locked.get("official", {})
    tabs = st.tabs(
        ["Evaluation", "Safety", "Per class", "Detector", "Evidence", "Try the classifier", "Method & limits"]
    )
    with tabs[0]:
        T.kpi_row(
            [
                (
                    "Locked composite",
                    f"{off.get('classification_score', 0):.4f}",
                    "out-of-fold, run once",
                    T.basis_badge("Estimated"),
                ),
                ("Issue macro-F1", f"{off.get('issue_type_macro_f1', 0):.4f}", "33 classes"),
                ("Severity weighted F1", f"{off.get('severity_weighted_f1', 0):.4f}", "after policy floors"),
                (
                    "Actionable F1",
                    f"{off.get('actionable_f1', 0):.4f}",
                    f"precision {T.fmt_pct(cls.get('selected', {}).get('precision_statement', {}).get('escalated_truly_actionable'), 2)}",
                ),
                ("Hidden split", "Unknown", "not measurable yet", T.basis_badge("Unknown")),
            ]
        )
        T.section(
            "Training vs development vs locked vs hidden",
            "The organiser baseline is rule-based (no training), scored on the same rows with the evaluator's own metric code.",
        )
        st.dataframe(_fold_table(), hide_index=True, width="stretch")
        T.section("Locked fold: ours vs organiser baseline")
        T.show(_baseline_chart())
    with tabs[1]:
        T.callout(
            "Three different questions: does P1 hold the right records (precision), does it catch them (recall), and does "
            "the classifier name the exact severity. They give different numbers and all are shown.",
            "info",
        )
        rows = [
            (
                "P1 queue precision",
                p1.get("queue_precision_vs_true_high_or_critical"),
                "queued records truly high or critical",
            ),
            ("P1 recall: true critical", p1.get("queue_recall_of_true_critical"), "every true critical reaches P1"),
            (
                "P1 recall: true high/critical",
                p1.get("queue_recall_of_true_high_or_critical"),
                "lower-floor types go to owner queues by design",
            ),
            (
                "P1 recall vs same rule on true labels",
                p1.get("queue_recall_vs_same_rule_on_true_labels"),
                "misses caused by the classifier",
            ),
            ("Exact critical recall", p1.get("exact_critical_recall"), "true critical predicted exactly 'critical'"),
            ("Actionable precision", p1.get("actionable_precision"), "the precision statement"),
        ]
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "measure": n,
                        "value": T.fmt_pct((d or {}).get("value")),
                        "count": f"{(d or {}).get('num')} of {(d or {}).get('den')}",
                        "meaning": m,
                    }
                    for n, d, m in rows
                ]
            ),
            hide_index=True,
            width="stretch",
        )
        miss = p1.get("missed_true_high_or_critical_by_true_type", {})
        if miss:
            T.section("True high/critical records P1 missed, by true issue type")
            m = pd.DataFrame({"issue": list(miss), "missed": list(miss.values())})
            T.show(T.bar(m, "issue", "missed", title_val="Missed records", height=280))
        base = read_json("audit/classifier.json").get("folds", {}).get("locked", {}).get("p1_baseline", {})
        if base:
            st.caption(
                f"Organiser baseline on the same rows: P1 precision {T.fmt_pct(base.get('queue_precision_vs_true_high_or_critical', {}).get('value'))}, "
                f"recall {T.fmt_pct(base.get('queue_recall_of_true_high_or_critical', {}).get('value'))}."
            )
        if locked.get("severity_confusion"):
            T.section("Severity confusion (locked fold)", "Rows: true severity; columns: predicted.")
            T.show(
                T.heatmap(
                    _conf_long(locked["severity_confusion"]),
                    "predicted",
                    "true",
                    "count",
                    x_order=SEV,
                    y_order=SEV,
                    title_x="Predicted",
                    title_y="True",
                    height=230,
                )
            )
    with tabs[2]:
        f1 = locked.get("issue_per_class_f1", {})
        if f1:
            names = dict(zip(ctx.bundle.taxonomy["issue_type_id"], ctx.bundle.taxonomy["issue_type"], strict=False))
            df = pd.DataFrame({"issue_type_id": list(f1), "f1": list(f1.values())})
            df["issue"] = df["issue_type_id"] + " " + df["issue_type_id"].map(names).fillna("").str.slice(0, 34)
            T.section("Issue-type F1 per class (locked fold)")
            T.show(
                T.bar(
                    df, "issue", "f1", title_val="F1", height=620, tooltip=["issue", alt.Tooltip("f1:Q", format=".3f")]
                )
            )
        top = locked.get("issue_confusion_offdiag_top", [])
        if top:
            T.section("Most frequent confusions")
            st.dataframe(pd.DataFrame(top), hide_index=True, width="stretch")
    with tabs[3]:
        conf = read_json("audit/min_score_confirm.json").get("summary", {})
        held = read_json("phase3/heldout_v2.json").get("summary", {})
        rows = []
        for name, d, seeds in (
            ("Adopted (min score 4.0)", conf.get("min_score_4", {}), "fresh 3001–3036, run once"),
            ("Before audit (min score 0)", conf.get("current", {}), "fresh 3001–3036"),
            ("Phase 3.1 adopted (evidence 0.5)", held.get("evidence_0.5", {}), "held-out 2001–2036 (spent)"),
        ):
            rows.append(
                {
                    "setting": name,
                    "seeds": seeds,
                    "mean incident score": d.get("mean_incident_score"),
                    "mean lead (weeks)": d.get("mean_lead_weeks"),
                    "detected": f"{d.get('detected')}/{d.get('n')}",
                }
            )
        T.callout(
            "Incident score per injected incident = (lead + 2) / 6, the organiser's rule; matching the naive detector = 0.333. Incidents are synthetic, injected into copies of the real stream.",
            "info",
        )
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        kinds = held.get("evidence_0.5", {}).get("by_kind", {})
        rows_k = read_json("audit/min_score_confirm.json").get("rows", [])
        if rows_k:
            k = pd.DataFrame(rows_k)
            k = k[k["config"] == "min_score_4"].groupby("kind")["incident_score"].mean().round(3).reset_index()
            T.section("By incident kind (fresh seeds, adopted setting)")
            T.show(T.bar(k, "kind", "incident_score", title_val="Mean incident score", height=220))
        elif kinds:
            st.json(kinds)
        pub = read_json("phase3/score_public.json")
        T.section("Official evaluator on the public data")
        T.kpi_row(
            [
                (
                    "Primary",
                    pub.get("primary_score", "0.800"),
                    "in-sample classification: not an estimate",
                    T.basis_badge("Measured"),
                ),
                ("Lead score", pub.get("lead_score"), "one public incident"),
                ("Valid flags", f"{pub.get('n_flags_valid')}/{pub.get('n_flags')}", "scored weeks"),
                ("Flags per week", pub.get("avg_flags_per_week"), f"flood factor {pub.get('flood_factor')}"),
            ]
        )
    with tabs[4]:
        ev = read_json("audit/evidence.json")
        band = ev.get("precision_by_band_pooled", {})
        T.callout(
            "The organisers check each flag's cited records against the true labels. This estimates how many of our flags pass, from out-of-time folds (train on earlier weeks, test on the next two).",
            "info",
        )
        if band:
            st.dataframe(
                pd.DataFrame([{"confidence band": k, **v} for k, v in band.items()]),
                hide_index=True,
                width="stretch",
            )
        T.kpi_row(
            [
                (
                    "Expected valid flags",
                    T.fmt_pct((ev.get("expected_valid_fraction") or {}).get("test")),
                    "out-of-time estimate",
                    T.basis_badge("Estimated"),
                ),
                ("Lowest single flag", T.fmt_pct(ev.get("min_p_valid")), f"{ev.get('n_flags')} flags"),
            ]
        )
        st.caption(
            "Caveat: the folds test 1–2 weeks ahead, the hidden weeks are up to 13 weeks past the last label, and cited records are treated as independent; the estimate may be optimistic."
        )
    with tabs[5]:
        render_classify(ctx, embedded=True)
    with tabs[6]:
        st.markdown(
            "**Features.** TF-IDF of word and character n-grams on normalised text; in call transcripts only the customer's turns.\n\n"
            "**Issue type.** Ensemble of logistic regression (C = 30), calibrated LinearSVC and Complement Naive Bayes; identical texts take the same type.\n\n"
            "**Severity.** Class-balanced logistic regression (C = 16), then the taxonomy's severity floor.\n\n"
            "**Actionable.** Non-issue types are never actionable; a store-level type needs an attributable store; a model with threshold 0.4 decides the rest.\n\n"
            "**Selection.** One challenger change at a time, kept only if it beat the base on both development folds; the locked fold was run once afterwards."
        )
        T.section("Known limitations")
        for lim in (
            "Hidden-split score is unknown; detector estimates come from synthetic injected incidents.",
            "Exact critical recall is low; P1 catches every true critical on the locked fold but 58% of true high/critical records.",
            "Short bursts and multi-store spreads are the detector's weakest incident kinds.",
            "The evidence-validity estimate may be optimistic for weeks far beyond the last label.",
            "Briefs use in-sample predictions on the public weeks; the detector itself is causal.",
            "A new category needs labelled examples (about 20+); a new channel gets no channel-specific handling.",
        ):
            st.markdown(f"- {lim}")


def render_classify(ctx: AppContext, embedded: bool = False) -> None:
    """Run the submitted classifier on a real unlabelled record or on typed text."""
    if not embedded:
        T.page_header(
            "Model",
            "Classify a record",
            "The submitted configuration trained on all public labels: the same model that produced R5_predictions.csv.",
        )
    else:
        T.section(
            "Classify a record",
            "The submitted configuration trained on all public labels; the same model that produced R5_predictions.csv.",
        )
    pick = st.radio("Input", ["Pick a real record", "Type a text"], horizontal=True, key="try_mode")
    if pick == "Pick a real record":
        fb = ctx.bundle.feedback
        labelled = set(ctx.bundle.labels["feedback_id"])
        pool = fb[~fb["feedback_id"].isin(labelled)].sort_values("created_at")
        fid = st.selectbox(
            "Record (unlabelled, from the hidden-label weeks)", pool["feedback_id"].head(400), key="try_fid"
        )
        row = pool[pool["feedback_id"] == fid]
        text, sid, channel = row["text"].iloc[0], row["store_id"].iloc[0], row["channel"].iloc[0]
        st.markdown(f"<div class='vs-quote'>{T.esc(text)}</div>", unsafe_allow_html=True)
    else:
        text = st.text_area(
            "Feedback text", "Floor near dairy section was wet, my mother slipped, no sign board", key="try_text"
        )
        sid, channel = "", st.selectbox("Channel", sorted(ctx.bundle.feedback["channel"].unique()), key="try_ch")
    if st.button("Classify", type="primary", key="try_go") and text.strip():
        om = official_model()
        rows = pd.DataFrame(
            [
                {
                    "feedback_id": "INPUT",
                    "channel": channel,
                    "created_at": pd.Timestamp.now(),
                    "store_id": sid,
                    "rating": pd.NA,
                    "text": text,
                }
            ]
        )
        rows["n_official_stores"] = official_candidate_stores(rows, ctx.bundle.stores).map(len).astype(int)
        p = om.model.predict(rows).iloc[0]
        from ...lab.metrics import p1_mask

        p1 = bool(p1_mask(pd.DataFrame([p]), om.taxonomy).iloc[0])
        names = dict(zip(ctx.bundle.taxonomy["issue_type_id"], ctx.bundle.taxonomy["issue_type"], strict=False))
        owner = om.taxonomy.owner(p["issue_type_id"])
        tags = [
            T.badge_html("P1 safety review" if p1 else "owner queue", "p1" if p1 else "p3"),
            T.badge_html(str(p["severity"]), "neutral"),
            T.badge_html(owner, "info"),
            T.badge_html("AI prediction", "ai"),
        ]
        st.markdown(
            classify_flow(text, f"{p['issue_type_id']} {names.get(p['issue_type_id'], '')}", tags),
            unsafe_allow_html=True,
        )
        T.kpi_row(
            [
                (
                    "Issue type",
                    p["issue_type_id"],
                    names.get(p["issue_type_id"], ""),
                    T.badge_html("AI prediction", "ai"),
                ),
                (
                    "Confidence",
                    f"{p['issue_confidence']:.2f}",
                    "exact-text match" if p["exact_text_propagated"] else "model probability",
                ),
                ("Severity", p["severity"], "after the policy floor"),
                (
                    "Actionable",
                    "yes" if p["actionable"] else "no",
                    f"p = {p['actionable_probability']:.2f}" if p["routable"] else "not routable",
                ),
                ("Route", "P1 safety review" if p1 else om.taxonomy.owner(p["issue_type_id"]), "escalation rule"),
            ]
        )
        if ctx.predictions is not None and pick == "Pick a real record":
            sub = ctx.predictions[ctx.predictions["feedback_id"] == fid]
            if len(sub):
                st.caption(
                    f"Submitted prediction for {fid}: {sub['issue_type_id'].iloc[0]}, {sub['severity'].iloc[0]}, actionable {sub['actionable'].iloc[0]}."
                )


def _render_custom_run(meta: dict) -> None:
    s = meta.get("summary", {})
    T.callout(meta.get("caveat", ""), "warn", "Custom dataset.")
    if s.get("mode") == "predict_only":
        ev = meta.get("evaluation", {})
        if ev.get("status") != "external_check":
            T.callout(ev.get("reason", "No labels: accuracy cannot be checked."), "neutral", "Accuracy unverifiable.")
            st.json(meta.get("prediction_mix", {}), expanded=False)
            return
        block = ev
    else:
        block = meta
        sp = meta.get("split", {})
        st.caption(
            f"Time split: train weeks {sp.get('train_weeks')} → test weeks {sp.get('test_weeks')}; last training record {sp.get('train_last_record')}, first test record {sp.get('test_first_record')}."
        )
    off = block.get("official", {})
    sf = block.get("safety", {})
    T.kpi_row(
        [
            ("Composite", off.get("classification_score"), "evaluator metric code"),
            ("Issue macro-F1", off.get("issue_type_macro_f1"), ""),
            ("Severity weighted F1", off.get("severity_weighted_f1"), ""),
            (
                "Actionable P / R",
                f"{sf.get('actionable_precision')} / {sf.get('actionable_recall')}",
                f"F1 {sf.get('actionable_f1')}",
            ),
            (
                "P1 recall high/crit",
                T.fmt_pct((sf.get("p1_recall_of_true_high_or_critical") or {}).get("value")),
                f"exact critical {T.fmt_pct((sf.get('exact_critical_recall') or {}).get('value'))}",
            ),
        ]
    )
    for w in meta.get("class_coverage_warnings", []):
        T.callout(w, "warn")
    if block.get("severity_confusion"):
        d = pd.DataFrame(block["severity_confusion"]).reindex(index=SEV, columns=SEV).fillna(0).astype(int)
        long = d.rename_axis("true").reset_index().melt(id_vars="true", var_name="predicted", value_name="count")
        T.section("Severity confusion", "Rows: true; columns: predicted.")
        T.show(
            T.heatmap(
                long,
                "predicted",
                "true",
                "count",
                x_order=SEV,
                y_order=SEV,
                title_x="Predicted",
                title_y="True",
                height=220,
            )
        )
    if block.get("issue_per_class"):
        T.section("Per-class precision / recall / F1")
        st.dataframe(pd.DataFrame(block["issue_per_class"]), hide_index=True, width="stretch", height=300)
    st.json({k: v for k, v in sf.items() if isinstance(v, dict)}, expanded=False)


def render_model_lab(ctx: AppContext) -> None:
    cls = read_json("audit/classifier.json").get("folds", {}).get("locked", {})
    sel, base = cls.get("selected", {}), cls.get("baseline", {})
    ours, theirs = sel.get("classification_score", 0), base.get("classification_score", 0)
    T.band_header(
        "Model",
        "Model & evaluation lab",
        "How the classifier and detector were built and measured, with the organiser baseline on the same rows.",
        [
            ("Our composite", f"{ours:.3f}", "locked weeks, out-of-fold", T.basis_badge("Estimated")),
            ("Organiser baseline", f"{theirs:.3f}", "same rows, evaluator's metric code"),
            ("Gap", f"{ours - theirs:+.3f}", "composite points over the baseline"),
            ("Hidden split", "Unknown", "scored by the organisers", T.basis_badge("Unknown")),
        ],
    )
    from ...lab.workspace import list_workspaces

    options = {"Official RT-05 model (public data)": None}
    for w in list_workspaces():
        for r in w.runs():
            options[f"Custom · {w.meta().get('name')} · {r['run_id']}"] = (w, r["run_id"])
    c1, c2 = st.columns([3, 1.1])
    choice = c1.selectbox("Results for", list(options), key="lab_source")
    c2.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
    taxonomy_link(c2, "model")
    if options[choice] is None:
        _render_official_lab(ctx)
    else:
        w, rid = options[choice]
        _render_custom_run(w.run(rid)["metrics"])


def render_credibility(ctx: AppContext) -> None:
    T.page_header("Model", "Model credibility")
    s = store()
    dims = build_dimensions(s.record_summary(), s.link_summary().to_dict(orient="records"))
    tone = {"Measured": "measured", "Estimated": "estimated", "Unknown": "unknown"}
    T.kpi_row([(d.title, d.status, d.question, T.badge_html(d.status, tone[d.status])) for d in dims])
    for d in dims:
        with st.container(border=True):
            st.markdown(
                f"**{T.esc(d.title)}** · {T.esc(d.question)} &nbsp; {T.badge_html(d.status, tone[d.status])}",
                unsafe_allow_html=True,
            )
            st.dataframe(
                pd.DataFrame(
                    [{"evidence": e.label, "value": e.value, "basis": e.basis, "source": e.source} for e in d.evidence]
                ),
                hide_index=True,
                width="stretch",
            )
            for n in d.not_known:
                st.markdown(f"<span class='vs-meta'>Not known / caveat: {T.esc(n)}</span>", unsafe_allow_html=True)


def render_replay(ctx: AppContext, week: str) -> None:
    T.page_header(
        "Model · causality",
        "As-of replay",
        "Re-runs the submitted detector command's logic for one week, using only feedback created up to that Sunday, and compares with the submitted flags.",
    )
    monday, next_monday = as_of_window(week)
    fb = ctx.bundle.feedback
    T.kpi_row(
        [
            ("As-of week", monday.strftime("%Y-%m-%d"), "Monday"),
            ("Cut-off", (next_monday - pd.Timedelta(seconds=1)).strftime("%Y-%m-%d %H:%M:%S"), "nothing later is read"),
            ("Rows up to cut-off", T.fmt_int((fb["created_at"] < next_monday).sum()), "used"),
            ("Rows after cut-off", T.fmt_int((fb["created_at"] >= next_monday).sum()), "ignored"),
        ]
    )
    proof = st.checkbox(
        "Also prove it: run again on a copy of the file cut at Sunday (takes twice as long)", key="replay_proof"
    )
    if st.button(f"Run the detector for the week of {week}", type="primary"):
        res = run_week(ctx.bundle, week, cfg=detector_settings(), cache=ModelCache())
        used = fb[fb["created_at"] < next_monday]
        T.kpi_row(
            [
                ("Rows used", T.fmt_int(res.n_rows_used), ""),
                ("Latest timestamp used", str(used["created_at"].max()), ""),
                ("Training labels", T.fmt_int(res.n_training_labels), "existing by then"),
                ("Seconds", res.seconds, ""),
            ]
        )
        st.dataframe(res.flags, hide_index=True, width="stretch")
        sub = ctx.flags[ctx.flags["as_of_week_start"] == monday.strftime("%Y-%m-%d")][FLAG_COLS].reset_index(drop=True)
        a, b = io.StringIO(), io.StringIO()
        res.flags[FLAG_COLS].to_csv(a, index=False)
        sub.to_csv(b, index=False)
        if a.getvalue() == b.getvalue():
            T.callout("Identical to the submitted flags for this week (byte for byte).", "ok", "Match.")
        else:
            T.callout("Differs from the submitted flags for this week.", "fail", "Mismatch.")
        if proof:
            cut = replace(ctx.bundle, feedback=fb[fb["created_at"] < next_monday].copy())
            res2 = run_week(cut, week, cfg=detector_settings(), cache=ModelCache())
            c = io.StringIO()
            res2.flags[FLAG_COLS].to_csv(c, index=False)
            same = c.getvalue() == a.getvalue()
            T.callout(
                f"Full file vs file cut at Sunday: {'identical flags' if same else 'different flags'}. Future rows "
                f"({T.fmt_int((fb['created_at'] >= next_monday).sum())}) cannot change this week's output.",
                "ok" if same else "fail",
                "Causality proof.",
            )


def render_requirements(ctx: AppContext) -> None:
    T.page_header(
        "Assurance",
        "RT-05 requirement coverage",
        "Each requirement, the feature that delivers it, where to see it, and the test that proves it.",
    )
    df = coverage_table()
    n = df["status"].value_counts()
    T.kpi_row(
        [
            ("Requirements", len(df), "RT-05 brief + organiser rules"),
            ("Implemented and verified", int(n.get(VERIFIED, 0)), "", T.badge_html("verified", "ok")),
            ("With known limitations", int(n.get(LIMITED, 0)), "", T.badge_html("limits", "warn")),
            ("Pending external verification", int(n.get(PENDING, 0)), "", T.badge_html("pending", "unknown")),
        ]
    )
    T.callout(
        "The submission archive is built and rehearsed offline but not uploaded; the hidden-split score is unknown. "
        "Compliance with Participant Coding Guidelines Rule 12 is not claimed: that document has not been checked.",
        "warn",
        "Not claimed.",
    )
    tone = {VERIFIED: "ok", LIMITED: "warn", PENDING: "unknown"}
    for r in df.itertuples():
        with st.container(border=True):
            st.markdown(
                f"**{T.esc(r.requirement)}** &nbsp; {T.badge_html(r.status, tone[r.status])}", unsafe_allow_html=True
            )
            c = st.columns([1.3, 1, 1.2])
            c[0].markdown(
                f"<span class='vs-meta'>Feature</span><br>{T.esc(r.feature)}<br><span class='vs-meta'>Evidence</span><br>{T.esc(r.evidence)}",
                unsafe_allow_html=True,
            )
            c[1].markdown(f"<span class='vs-meta'>Dashboard</span><br>{T.esc(r.dashboard)}", unsafe_allow_html=True)
            c[2].markdown(
                f"<span class='vs-meta'>Code / tests</span><br><code>{'<br>'.join(T.esc(x) for x in r.modules.split(chr(10)))}</code><br><code>{'<br>'.join(T.esc(x) for x in r.tests.split(chr(10)))}</code>",
                unsafe_allow_html=True,
            )
            if r.limitation:
                st.markdown(f"<span class='vs-meta'>Limitation: {T.esc(r.limitation)}</span>", unsafe_allow_html=True)
    doc = FULL_CODE / "docs" / "r5" / "REQUIREMENT_TRACEABILITY.md"
    if Path(doc).exists():
        st.download_button(
            "Download the traceability document", Path(doc).read_bytes(), file_name="REQUIREMENT_TRACEABILITY.md"
        )
