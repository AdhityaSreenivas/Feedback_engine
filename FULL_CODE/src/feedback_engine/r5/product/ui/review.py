"""Human review widgets backed by the persistent SQLite store (model predictions are never overwritten)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ...taxonomy import SEVERITY_ORDER
from ..review_store import DECISIONS, ReviewStore
from . import theme as T

DECISION_LABEL = {
    "confirmed": "Confirmed by a person",
    "rejected": "Rejected by a person",
    "corrected": "Corrected by a person",
    "resolved": "Resolved",
    "in_progress": "In progress",
    "note": "Note added",
}


@st.cache_resource
def store() -> ReviewStore:
    """The review database (one per process)."""
    return ReviewStore()


def with_human_status(df: pd.DataFrame, default: str = "AI prediction · unreviewed") -> pd.DataFrame:
    """Add a ``human status`` column from the latest decision per record."""
    if df.empty:
        return df.assign(**{"human status": []})
    latest = store().latest()
    lab = latest.set_index("feedback_id")["decision"].map(DECISION_LABEL) if len(latest) else pd.Series(dtype=str)
    out = df.copy()
    out.insert(0, "human status", out["feedback_id"].map(lab).astype(object).fillna(default))
    return out


def review_table(df: pd.DataFrame, key: str, columns: list[str], height: int = 360) -> str | None:
    """A sortable, searchable queue table with single-row selection; returns the selected feedback_id."""
    if df.empty:
        T.empty_state("Nothing in this queue for the selected filters.")
        return None
    shown = with_human_status(df)[["human status", *columns]]
    ev = st.dataframe(
        shown,
        key=key,
        hide_index=True,
        width="stretch",
        height=height,
        on_select="rerun",
        selection_mode="single-row",
        column_config={
            "text": st.column_config.TextColumn("text", width="large"),
            "created_at": st.column_config.DatetimeColumn("created", format="YYYY-MM-DD HH:mm"),
        },
    )
    rows = ev.selection.rows if ev is not None and hasattr(ev, "selection") else []
    if rows:
        return str(shown.iloc[rows[0]]["feedback_id"])
    st.caption("Select a row to review it. Decisions are saved to the local review database and kept as history.")
    return None


def _may_review() -> bool:
    """Outside role-based sign-in anyone running the app may review; inside it, only roles that correct labels."""
    from ...personas.config import personas_enabled
    from ...personas.roles import can

    if not personas_enabled():
        return True
    return can(st.session_state.get("_pe_real") or st.session_state.get("_pe_user"), "correct_label")


def review_panel(row: pd.Series, issue_ids: list[str], queue: str, names: dict | None = None) -> None:
    """Show the AI prediction next to the human decision form and the record's history."""
    names = names or {}
    s = store()
    fid = str(row["feedback_id"])
    model = {
        "issue_type_id": row.get("issue_type_id"),
        "severity": row.get("severity"),
        "actionable": int(row["actionable"]) if "actionable" in row and pd.notna(row.get("actionable")) else 1,
    }
    with st.container(border=True):
        a, b = st.columns([1.3, 1])
        with a:
            st.markdown(
                f"**{T.esc(fid)}** &nbsp; {T.badge_html('AI prediction', 'ai')} &nbsp;"
                f"<span class='vs-meta'>{T.esc(row.get('channel', ''))} · {T.esc(str(row.get('created_at', ''))[:16])}"
                f" · {T.esc(row.get('store_name', '') or 'no attributable store')}</span>",
                unsafe_allow_html=True,
            )
            st.markdown(f"<div class='vs-quote'>{T.esc(row.get('text', ''))}</div>", unsafe_allow_html=True)
            st.markdown(
                f"Predicted **{T.esc(model['issue_type_id'])}** {T.esc(names.get(model['issue_type_id'], ''))} · "
                f"severity **{T.esc(model['severity'])}** · actionable **{'yes' if model['actionable'] else 'no'}**",
                unsafe_allow_html=True,
            )
            hist = s.record_history(feedback_id=fid)
            if len(hist):
                st.markdown(T.badge_html("Human-reviewed", "human"), unsafe_allow_html=True)
                st.dataframe(
                    hist[
                        [
                            "created_at",
                            "queue",
                            "decision",
                            "human_issue_type_id",
                            "human_severity",
                            "human_actionable",
                            "note",
                            "reviewer",
                        ]
                    ],
                    hide_index=True,
                    width="stretch",
                )
            else:
                st.caption("No human decision yet: this is the model's prediction only.")
        if not _may_review():
            b.caption("View only: this account cannot record review decisions.")
            return
        with b, st.form(f"rev-{queue}-{fid}", clear_on_submit=False):
            decision = st.radio(
                "Decision", DECISIONS, horizontal=True, format_func=lambda d: d.replace("_", " ").capitalize()
            )
            st.caption("Corrections are used only with the decision 'corrected'. The model's prediction is kept.")
            c1, c2, c3 = st.columns(3)
            it = c1.selectbox(
                "Issue type",
                issue_ids,
                index=issue_ids.index(model["issue_type_id"]) if model["issue_type_id"] in issue_ids else 0,
            )
            sev = c2.selectbox(
                "Severity",
                list(SEVERITY_ORDER),
                index=list(SEVERITY_ORDER).index(model["severity"]) if model["severity"] in SEVERITY_ORDER else 0,
            )
            act = c3.selectbox(
                "Actionable", [1, 0], index=0 if model["actionable"] else 1, format_func=lambda v: "yes" if v else "no"
            )
            note = st.text_input("Note", max_chars=500)
            who = st.text_input("Reviewer (optional)", max_chars=60)
            if st.form_submit_button("Save decision", type="primary"):
                human = {"issue_type_id": it, "severity": sev, "actionable": act} if decision == "corrected" else None
                s.record_decision(fid, decision, model, queue=queue, human=human, note=note, reviewer=who)
                st.success(f"Saved: {DECISION_LABEL[decision]}. The model prediction is unchanged.")
                st.rerun()
