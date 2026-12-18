"""RT-05 Voice of Store dashboard (Streamlit). Every page reads the same weekly view-model as the PDFs.

Run from the repository root:  .venv/bin/streamlit run FULL_CODE/r5_app.py
Data: the organiser files in ./data (or set R5_DATA_DIR); submission files in ./submission.
"""

from __future__ import annotations

import io
import json
import os
import tempfile
from pathlib import Path

import pandas as pd

from ..detector import FLAG_COLS, run_week
from ..detector.core import ModelCache
from ..io import load_bundle
from ..settings import detector_settings, product_settings
from ..weeks import as_of_window
from .pdf import render_region_pdf
from .view_model import SYNTHETIC_NOTICE, build_week_view, escalation_rule, precision_statement_from, top_issue_table

REPO = Path(__file__).resolve().parents[5]
EXP = REPO / "FULL_CODE" / "experiments" / "r5"
PAGES = [
    "Regional Brief",
    "Emerging Issues",
    "Safety Review Queue",
    "Team Action Queues",
    "Incident Explorer",
    "Store Network",
    "Model & Evaluation Lab",
    "As-of Replay",
]


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def main() -> None:
    """Streamlit entry point: the RT-05 dashboard pages, all fed by one weekly view-model."""
    import streamlit as st

    st.set_page_config(page_title="Voice of Store - RT-05", layout="wide")
    data_dir = Path(os.environ.get("R5_DATA_DIR", REPO / "data"))

    @st.cache_resource(show_spinner="Loading data")
    def bundle(path: str):
        return load_bundle(Path(path) / "feedback.csv")

    @st.cache_data(show_spinner=False)
    def submission():
        pred = pd.read_csv(REPO / "submission" / "R5_predictions.csv", dtype=str)
        flags = pd.read_csv(REPO / "submission" / "R5_emerging_flags.csv", dtype=str, keep_default_na=False)
        return pred, flags

    try:
        b = bundle(str(data_dir))
    except Exception as exc:
        st.error(f"Could not load the organiser data from {data_dir}: {exc}")
        st.stop()
    pred, flags = submission()
    precision = precision_statement_from(_json(EXP / "phase2" / "locked_fold.json"))

    weeks = b.calendar.sort_values("week_index")["week_start"].dt.strftime("%Y-%m-%d").tolist()
    st.sidebar.title("Voice of Store")
    page = st.sidebar.radio("Page", PAGES)
    week = st.sidebar.selectbox("Week (Monday)", weeks, index=len(weeks) - 1)
    st.sidebar.caption(SYNTHETIC_NOTICE)

    @st.cache_resource(show_spinner="Building the weekly view")
    def view_for(w: str):
        return build_week_view(b, pred, flags, w, cfg=product_settings(), precision_statement=precision)

    view = view_for(week)
    statuses = st.session_state.setdefault("statuses", {})

    def editable(df: pd.DataFrame, key: str, options: list[str]):
        if df.empty:
            st.info("Nothing in this queue for the selected week.")
            return
        d = df.copy()
        d["status"] = [statuses.get(f, s) for f, s in zip(d["feedback_id"], d["status"], strict=False)]
        edited = st.data_editor(
            d,
            key=key,
            hide_index=True,
            use_container_width=True,
            disabled=[c for c in d.columns if c != "status"],
            column_config={"status": st.column_config.SelectboxColumn("status", options=options)},
        )
        for f, s in zip(edited["feedback_id"], edited["status"], strict=False):
            statuses[f] = s
        st.caption("Status changes are kept for this browser session only (no data is modified).")

    if page == "Regional Brief":
        region = st.selectbox("Region", sorted(view.regions))
        rv = view.regions[region]
        st.header(f"{region} region - week of {view.week_start}")
        c = st.columns(4)
        c[0].metric("Stores", rv.n_stores)
        c[1].metric("Records this week", rv.n_records)
        c[2].metric("Predicted actionable", rv.n_actionable)
        c[3].metric("P1 safety items", len(rv.p1))
        st.subheader("Top issues (P3 weekly operational)")
        st.dataframe(top_issue_table(rv), hide_index=True, use_container_width=True)
        st.caption(
            f"Trend compares with the week of {view.prev_week_start}. Rates are per 1,000 weekly footfall. "
            "Ranking: rate x mean severity weight; ties by P1 count, affected stores, issue id."
        )
        for x in rv.top_issues:
            with st.expander(f"#{x.rank} {x.issue_type_id} {x.issue_type} - {len(x.affected_stores)} stores"):
                st.write("Affected stores: " + ", ".join(x.affected_stores))
                for q in x.quotes:
                    st.markdown(
                        f"> {q.text}\n\n`{q.feedback_id}` | {q.channel} | {q.date} | attributed by {q.attribution}"
                    )
        st.subheader("P2 emerging store issues")
        st.dataframe(rv.flags, hide_index=True, use_container_width=True) if len(rv.flags) else st.write(
            "None this week."
        )
        st.caption(precision)
        with tempfile.TemporaryDirectory() as tmp:
            pth = Path(tmp) / "brief.pdf"
            render_region_pdf(view, region, pth)
            st.download_button(
                "Download one-page PDF", pth.read_bytes(), file_name=f"brief_{region}_{view.week_start}.pdf"
            )

    elif page == "Emerging Issues":
        st.header(f"Emerging store issues - week of {view.week_start}")
        st.write(
            "The submitted flags for this week, and why each was raised (recomputed with the detector, using only "
            "data up to that Sunday)."
        )

        @st.cache_resource(show_spinner="Running the detector for this week")
        def detect(w: str):
            return run_week(b, w, cfg=detector_settings(), cache=ModelCache())

        res = detect(week)
        if res.flags.empty:
            st.info("No flags this week.")
        else:
            why = res.candidates[
                [
                    "store",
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
                why.rename(
                    columns={
                        "n": "observed",
                        "n_conf": "confident records",
                        "expected": "expected (own baseline)",
                        "chain_ratio": "chain-wide ratio (excl. store)",
                    }
                ).round(3),
                hide_index=True,
                use_container_width=True,
            )
            for f in res.flags.itertuples():
                ids = f.evidence_feedback_ids.split(";")
                with st.expander(f"{f.store_id} {f.issue_type_id} - {len(ids)} evidence records"):
                    ev = b.feedback[b.feedback["feedback_id"].isin(ids)][
                        ["feedback_id", "created_at", "channel", "text"]
                    ]
                    st.dataframe(ev, hide_index=True, use_container_width=True)
        st.caption(
            "Corroboration counts distinct records, channels and days. The data has no reporter identity, so related "
            "records are never called unique reporters."
        )

    elif page == "Safety Review Queue":
        st.header(f"P1 safety review - week of {view.week_start}")
        st.warning(
            "Every item is Unverified until a person confirms it. Review target: "
            f"{view.config['safety_review_target']} (our configurable recommendation, not an organiser SLA)."
        )
        editable(view.safety_queue, f"sq-{week}", ["Unverified", "Confirmed", "Not a safety issue"])
        st.subheader("Possible items (lexicon only)")
        st.caption(
            "Records the deterministic safety lexicon matches but the classifier did not place in P1. A second "
            "opinion only: it never changes a prediction."
        )
        editable(view.possible_safety, f"ps-{week}", ["Possible (lexicon only)", "Confirmed", "Not a safety issue"])
        st.caption(escalation_rule(view.config["top_n"]))

    elif page == "Team Action Queues":
        st.header(f"Team action queues - week of {view.week_start}")
        tabs = st.tabs(sorted(view.team_queues))
        for tab, owner in zip(tabs, sorted(view.team_queues), strict=False):
            with tab:
                editable(view.team_queues[owner], f"tq-{owner}-{week}", ["Open", "In progress", "Resolved"])
        st.subheader("Chain-level records (no attributable store)")
        st.dataframe(view.chain_level, hide_index=True, use_container_width=True)

    elif page == "Incident Explorer":
        st.header(f"Incident explorer - week of {view.week_start}")
        st.write(
            "Records that look like the same incident are grouped into one card. Every underlying feedback id is "
            "listed and nothing is removed from the predictions, flags or evidence. Links are **probable** or "
            "**possible**, never confirmed: the data has no reporter identity."
        )
        a = view.association
        counts = a.record_state["association_state"].value_counts()
        st.dataframe(counts.rename("records this week"), use_container_width=True)
        show_possible = st.checkbox("Also show possible (low-confidence) cards", value=False)
        cards = a.cards if show_possible else a.cards[a.cards["label"] == "probable"]
        st.caption(
            f"{len(cards)} cards shown. Blinded check: probable links judged the same incident in 23 of 28 "
            "sampled pairs, possible links in 6 of 30 (see the README)."
        )
        fb_idx = b.feedback.set_index("feedback_id")
        for c in cards.itertuples():
            ids = c.feedback_ids.split(";")
            with st.expander(
                f"{c.label.upper()} - {c.issue_type_id} - store {c.store or 'unattributed'} - {c.n_records} records "
                f"({c.channels})"
            ):
                st.dataframe(
                    fb_idx.loc[ids, ["created_at", "channel", "text"]].reset_index(),
                    hide_index=True,
                    use_container_width=True,
                )
                st.dataframe(a.links[a.links["feedback_id_a"].isin(ids)], hide_index=True, use_container_width=True)

    elif page == "Store Network":
        st.header(f"Store network - week of {view.week_start}")
        st.dataframe(view.store_network, hide_index=True, use_container_width=True)
        st.bar_chart(view.store_network.set_index("store_name")["actionable_per_1000_footfall"].head(20))

    elif page == "Model & Evaluation Lab":
        st.header("Model and evaluation")
        locked = _json(EXP / "phase2" / "locked_fold.json").get("result", {})
        off = locked.get("official", {})
        c = st.columns(4)
        c[0].metric("Locked fold classification", off.get("classification_score"))
        c[1].metric("Issue macro-F1", off.get("issue_type_macro_f1"))
        c[2].metric("Severity weighted F1", off.get("severity_weighted_f1"))
        c[3].metric("Actionable F1", off.get("actionable_f1"))
        st.caption("Locked fold: trained on weeks 1-11, scored once on weeks 12-13 (out-of-fold).")
        st.write(precision)
        if locked.get("issue_per_class_f1"):
            st.subheader("Per-class F1 (locked fold)")
            st.bar_chart(pd.Series(locked["issue_per_class_f1"]))
        if locked.get("severity_confusion"):
            st.subheader("Severity confusion (rows: predicted, columns: true)")
            st.dataframe(pd.DataFrame(locked["severity_confusion"]).T.fillna(0).astype(int))
        st.subheader("Detector (injected incidents)")
        for name, label in (
            ("heldout_v2.json", "Fresh held-out seeds, novel-text bench (Phase 3.1)"),
            ("heldout.json", "Phase 3 held-out seeds (spent; familiar-text bench)"),
        ):
            d = _json(EXP / "phase3" / name)
            if d:
                st.write(
                    f"{label}: mean incident score "
                    + ", ".join(f"{k} {v['mean_incident_score']}" for k, v in d["summary"].items())
                )
        st.caption(
            "Incident score per incident = (lead weeks + 2) / 6, the "
            "organiser's rule; matching the naive detector = 0.333."
        )
        st.subheader("Official evaluator on the public data")
        st.json(_json(EXP / "phase3" / "score_public.json"), expanded=False)
        st.caption(
            "The public primary score is partly in-sample (the "
            "classifier is trained on those labels): not an estimate. "
            "The hidden-split score is unknown."
        )

    elif page == "As-of Replay":
        st.header("As-of replay: recompute a week live")
        st.write(
            "Runs the detector exactly as the organiser command does, using only feedback created up to the chosen "
            "week's Sunday, and compares with the submitted flags."
        )
        if st.button(f"Run the detector for the week of {week}"):
            monday, next_monday = as_of_window(week)
            res = run_week(b, week, cfg=detector_settings(), cache=ModelCache())
            used = b.feedback[b.feedback["created_at"] < next_monday]
            c = st.columns(3)
            c[0].metric("Rows used", res.n_rows_used)
            c[1].metric("Latest timestamp used", str(used["created_at"].max()))
            c[2].metric("Seconds", res.seconds)
            st.dataframe(res.flags, hide_index=True, use_container_width=True)
            sub = flags[flags["as_of_week_start"] == monday.strftime("%Y-%m-%d")][FLAG_COLS].reset_index(drop=True)
            buf_live, buf_sub = io.StringIO(), io.StringIO()
            res.flags[FLAG_COLS].to_csv(buf_live, index=False)
            sub.to_csv(buf_sub, index=False)
            if buf_live.getvalue() == buf_sub.getvalue():
                st.success("Identical to the submitted flags for this week.")
            else:
                st.error("Differs from the submitted flags for this week.")
