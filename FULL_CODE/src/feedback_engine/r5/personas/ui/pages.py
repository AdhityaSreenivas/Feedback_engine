"""Persona dashboards. Each reads only what ``policy`` lets its user see and writes through the persona store
(work items, reroute requests, audit) or the existing review store (label corrections, duplicate links).
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from ...product.pii import mask_pii
from ...product.review_store import ReviewStore
from ...product.view_model import escalation_rule
from ..config import PersonaConfig
from ..policy import HR_WITHHELD, is_hr_sensitive, redact, sees_hr_text
from ..roles import (
    CALL_CHANNEL,
    FUNCTION_OWNER,
    FUNCTIONS,
    PERSONA_PAGES,
    REGIONAL_MANAGER,
    ROLE_ICON,
    ROLE_LABEL,
    ROLES,
    STORE_MANAGER,
    User,
    can,
)
from ..store import AUDIT_EVENTS, PersonaStore
from . import kit as K

SEVERITIES = ("low", "medium", "high", "critical")


def _st():
    import streamlit as st

    return st


@dataclass
class PCtx:
    """What a persona page needs: the user, the stores, the full and the scoped data, the week."""

    user: User
    store: PersonaStore
    base: Any  # the dashboard AppContext (unscoped; only for aggregates the policy allows)
    scoped: Any  # policy.scoped_context(base, user)
    week: str
    cfg: PersonaConfig
    reviews: ReviewStore = field(default_factory=ReviewStore)

    @property
    def names(self) -> dict[str, str]:
        t = self.base.bundle.taxonomy
        return dict(zip(t["issue_type_id"].str.strip().str.upper(), t["issue_type"], strict=False))

    @property
    def store_names(self) -> dict[str, str]:
        s = self.base.bundle.stores
        return dict(zip(s["store_id"], s["store_name"], strict=False))

    def week_records(self, scoped: bool = True) -> pd.DataFrame:
        r = self.scoped.records() if scoped else self.base.records()
        return r[pd.to_datetime(r["week_start"]) == pd.Timestamp(self.week)]

    def issue_label(self, code: str) -> str:
        return f"{code} {self.names.get(str(code).upper(), '')}".strip()


def _channels(s: pd.Series) -> list[str]:
    return sorted(set(s.dropna().astype(str)))


def _item_key(week: str, store_id: str, issue: str) -> str:
    return f"{week}|{store_id or '-'}|{issue}"


def _model(row: pd.Series) -> dict:
    return {
        "issue_type_id": row.get("issue_type_id"),
        "severity": row.get("severity"),
        "actionable": row.get("actionable"),
    }


def _week_caption(p: PCtx) -> str:
    return f"Week of {p.week} (Monday to Sunday)"


# ------------------------------------------------------------------------------------------------ executive
def render_exec_overview(p: PCtx) -> None:
    st = _st()
    K.header(
        "Executive overview",
        "All five regions this week",
        "Volumes, trends and critical issues across the chain, with the rules in force. Read only.",
        p.user.scope_text,
        "chart-line-up",
    )
    view = p.base.view(p.week)
    recs = p.base.records()
    ws = pd.to_datetime(recs["week_start"])
    cur, prev = recs[ws == pd.Timestamp(p.week)], recs[ws == pd.Timestamp(view.prev_week_start)]
    K.block(
        "Regions",
        f"{_week_caption(p)}. Trend compares predicted actionable records with the week before.",
        "map-trifold",
    )
    cells = []
    for region in sorted(view.regions):
        rv = view.regions[region]
        c, pr = cur[cur["region"] == region], prev[prev["region"] == region]
        n_act, n_prev = int(c["actionable"].astype(int).sum()), int(pr["actionable"].astype(int).sum())
        n_crit = int((c["severity"] == "critical").sum())
        cells.append(
            f'<div class="pe-tile"><div class="pe-tile-label">{K.esc(region)}</div>'
            f'<div class="pe-tile-value">{n_act:,}</div><div class="pe-tile-sub">actionable · {rv.n_records:,} records</div>'
            f'<div class="pe-tile-sub">{len(rv.p1)} P1 · {n_crit} critical · {rv.n_stores} stores</div>'
            f"<div>{K.trend_tag(n_act, n_prev)}</div></div>"
        )
    st.markdown(
        f'<div class="pe-grid" tabindex="0" role="region" aria-label="Key figures">{"".join(cells)}</div>',
        unsafe_allow_html=True,
    )

    K.block(
        "Critical issues",
        "Records predicted critical this week, grouped by issue type. Each one is unverified until a person confirms it.",
        "siren",
    )
    crit = redact(cur[cur["severity"] == "critical"], p.user, p.cfg)
    if crit.empty:
        K.state("empty", "No records were predicted critical this week.")
    else:
        g = (
            crit.groupby("issue_type_id")
            .agg(records=("feedback_id", "size"), regions=("region", lambda s: ", ".join(sorted(set(s) - {""})) or "unattributed"),
                 channels=("channel", lambda s: ";".join(_channels(s))), owner=("owner", "first"))
            .reset_index()
            .sort_values("records", ascending=False)
        )  # fmt: skip
        for _, row in g.iterrows():
            st.markdown(
                f"<div class='pe-block'><b>{K.esc(p.issue_label(row['issue_type_id']))}</b> · owner {K.esc(row['owner'])} · "
                f"regions {K.esc(row['regions'])}{K.evidence_line(int(row['records']), row['channels'])}</div>",
                unsafe_allow_html=True,
            )
        st.dataframe(
            crit[["feedback_id", "created_at", "region", "store_name", "issue_type_id", "owner", "channel", "text"]],
            hide_index=True, width="stretch", height=260,
        )  # fmt: skip

    a, b = st.columns(2, gap="large")
    with a:
        K.block("Precision statement", "Measured once on the locked fold.", "shield-check")
        st.markdown(f"<div class='pe-block'>{K.esc(view.precision_statement)}</div>", unsafe_allow_html=True)
    with b:
        K.block("Escalation rules in force", "Read only. Admins change the optional wider P1 rule.", "flow-arrow")
        rule = escalation_rule(view.config["top_n"], view.config.get("p1_escalate_all_high", False))
        hr = ", ".join(p.issue_label(c) for c in p.cfg.hr_sensitive_issue_types)
        st.markdown(
            f"<div class='pe-block'>{K.esc(rule)}<div class='pe-evidence'>HR-sensitive types, shown in full only to HR, "
            f"executives and admins: {K.esc(hr)}.</div></div>",
            unsafe_allow_html=True,
        )


# ------------------------------------------------------------------------------------------------ store manager
def _status_pills(st, key: str, statuses: list[str], counts: dict[str, int]) -> list[str]:
    opts = [f"{s} ({counts.get(s, 0)})" for s in statuses]
    picked = st.pills("Status", opts, selection_mode="multi", key=key) or []
    return [o.rsplit(" (", 1)[0] for o in picked]


def render_my_store(p: PCtx) -> None:
    st = _st()
    sid = p.user.store_id
    name = p.store_names.get(sid, sid)
    K.header(
        "Store Manager",
        name,
        "Issues raised about your store this week, with their evidence and emerging flags. Acknowledge, assign or resolve each one.",
        f"Store {sid} · {p.user.region}",
        "storefront",
    )
    cur = p.week_records()
    act = cur[cur["actionable"].astype(int) == 1]
    issues = []
    for code, g in act.groupby("issue_type_id"):
        key = _item_key(p.week, sid, code)
        issues.append((code, g, key))
    state = p.store.work_state([k for _, _, k in issues])
    counts: dict[str, int] = {}
    for _, _, k in issues:
        s = state.get(k, {}).get("status", "open")
        counts[s] = counts.get(s, 0) + 1
    st.markdown(K.tiles([
        ("Records this week", f"{len(cur):,}", "attributed to your store", "chat-text"),
        ("Actionable", f"{len(act):,}", "AI prediction", "tag"),
        ("Issue types", len(issues), f"{counts.get('resolved', 0)} resolved", "list-checks"),
        ("P1 safety items", int(act["p1"].astype(bool).sum()), "unverified until reviewed", "siren"),
    ]), unsafe_allow_html=True)  # fmt: skip

    K.block(
        "Issues this week",
        _week_caption(p) + ". Sorted by records; HR-sensitive issues are counted without their text.",
        "list-checks",
    )
    want = _status_pills(st, "pe_sm_status", p.cfg.work_statuses, counts)
    shown = 0
    for code, g, key in sorted(issues, key=lambda x: -len(x[1])):
        cur_state = state.get(key, {})
        status = cur_state.get("status", "open")
        if want and status not in want:
            continue
        shown += 1
        who = f" · assigned to {cur_state['assignee']}" if cur_state.get("assignee") else ""
        with st.expander(f"{p.issue_label(code)} · {len(g)} record(s) · {status}{who}", expanded=shown == 1):
            st.markdown(K.evidence_line(len(g), _channels(g["channel"])), unsafe_allow_html=True)
            if is_hr_sensitive(code, p.cfg) and not sees_hr_text(p.user, p.cfg):
                K.state("info", HR_WITHHELD + ". Counted here; the HR owner handles the details.")
            else:
                for _, r in g.sort_values("created_at", ascending=False).head(3).iterrows():
                    st.markdown(
                        K.quote(
                            r["text"],
                            f"{r['feedback_id']} · {r['channel']} · {str(r['created_at'])[:16]} · {r['severity']}",
                        ),
                        unsafe_allow_html=True,
                    )
            if can(p.user, "assign"):
                _store_action_form(p, key, code, cur_state)
    if not issues:
        K.state("empty", "No actionable issues were predicted for your store this week.")
    elif not shown:
        K.state("empty", "No issues match the chosen status.")

    K.block("Emerging flags", "Detector flags for your store this week: candidates, not confirmed incidents.", "flag")
    flags = p.scoped.flags
    flags = flags[flags["as_of_week_start"] == p.week] if len(flags) else flags
    if flags is None or flags.empty:
        K.state("empty", "No emerging flags for your store this week.")
    else:
        for _, f in flags.iterrows():
            n = len([x for x in str(f["evidence_feedback_ids"]).split(";") if x])
            st.markdown(f"<div class='pe-block'><b>{K.esc(p.issue_label(f['issue_type_id']))}</b> · confidence {K.esc(f['confidence'])}"
                        f"{K.evidence_line(n, _channels(cur[cur['feedback_id'].isin(str(f['evidence_feedback_ids']).split(';'))]['channel']))}</div>",
                        unsafe_allow_html=True)  # fmt: skip


def _store_action_form(p: PCtx, key: str, code: str, cur_state: dict) -> None:
    st = _st()
    with st.form(f"pe_sm_{key}", border=False):
        c1, c2 = st.columns([1, 1])
        action = c1.radio("Action", ("Acknowledge", "Assign", "Resolve"), horizontal=True, key=f"pe_sm_act_{key}")
        assignee = c2.selectbox("Assign to (designation)", ["", *p.cfg.store_designations], key=f"pe_sm_who_{key}",
                                index=0)  # fmt: skip
        note = st.text_input("Note", key=f"pe_sm_note_{key}", placeholder="Required to resolve")
        if st.form_submit_button("Save"):
            try:
                if action == "Assign" and not assignee:
                    raise ValueError("Choose a designation to assign to.")
                if action == "Resolve" and not note.strip():
                    raise ValueError("Add a note saying what was done before resolving.")
                status = {"Acknowledge": "acknowledged", "Assign": "in progress", "Resolve": "resolved"}[action]
                p.store.set_status(key, status, p.user, assignee=assignee if action == "Assign" else cur_state.get("assignee", "") or "",
                                   note=note.strip(), event_target=f"{p.user.store_id} {code}")  # fmt: skip
                st.toast(f"Saved: {status}.")
                st.rerun()
            except ValueError as exc:
                K.state("error", str(exc))


# ------------------------------------------------------------------------------------------------ function owner
def render_work_queue(p: PCtx) -> None:
    st = _st()
    K.header(
        "Function Owner",
        f"{p.user.function} work queue",
        "Issues routed to your function this week, across every region. Change their status or ask for a wrong tag to be rerouted.",
        p.user.scope_text,
        "kanban",
    )
    cur = p.week_records()
    act = cur[cur["actionable"].astype(int) == 1].copy()
    if act.empty:
        K.state("empty", f"No actionable issues were routed to {p.user.function} this week.")
        return
    act["store_key"] = act["attributed_store_id"].fillna("").astype(str)
    items = (
        act.groupby(["region", "store_key", "store_name", "issue_type_id"], dropna=False)
        .agg(records=("feedback_id", "size"), p1=("p1", "sum"), channels=("channel", lambda s: ";".join(_channels(s))),
             top_severity=("severity_rank", "max"))
        .reset_index()
    )  # fmt: skip
    items["key"] = [_item_key(p.week, s, c) for s, c in zip(items["store_key"], items["issue_type_id"], strict=True)]
    state = p.store.work_state(items["key"].tolist())
    items["status"] = [state.get(k, {}).get("status", "open") for k in items["key"]]
    items["region"] = items["region"].replace("", "unattributed")
    items["store_name"] = items["store_name"].replace("", "no store attributed")
    items["issue"] = items["issue_type_id"].map(p.issue_label)
    items["severity"] = items["top_severity"].map(dict(enumerate(SEVERITIES)))
    items = items.sort_values(["p1", "records"], ascending=False).reset_index(drop=True)

    K.block("Filter", "Counts reflect the other filter.", "funnel")
    c1, c2 = st.columns([1, 1])
    status_counts = items["status"].value_counts().to_dict()
    want_status = _status_pills(c2, "pe_fo_status", p.cfg.work_statuses, status_counts)
    base = items[items["status"].isin(want_status)] if want_status else items
    reg_counts = base["region"].value_counts().to_dict()
    reg_opts = [f"{r} ({reg_counts.get(r, 0)})" for r in sorted(items["region"].unique())]
    want_reg = [
        o.rsplit(" (", 1)[0] for o in (c1.pills("Region", reg_opts, selection_mode="multi", key="pe_fo_region") or [])
    ]
    view = base[base["region"].isin(want_reg)] if want_reg else base

    K.block(
        "Work items",
        f"{len(view)} of {len(items)} items · {_week_caption(p)}. Select a row to act on it.",
        "list-checks",
    )
    if view.empty:
        K.state("empty", "No work items match these filters.")
        return
    table = view.assign(channels=view["channels"].str.replace(";", ", "))[
        ["issue", "region", "store_name", "records", "channels", "p1", "severity", "status"]
    ].rename(columns={"issue": "Issue", "region": "Region", "store_name": "Store", "records": "Evidence (records)",
                      "channels": "Channels", "p1": "P1", "severity": "Top severity", "status": "Status"})  # fmt: skip
    st.markdown(K.unverified(), unsafe_allow_html=True)
    event = st.dataframe(
        table,
        hide_index=True, width="stretch", height=300, on_select="rerun", selection_mode="single-row", key="pe_fo_table",
    )  # fmt: skip
    rows = event.selection.rows if event and hasattr(event, "selection") else []
    item = view.iloc[rows[0]] if rows else view.iloc[0]
    recs = act[(act["store_key"] == item["store_key"]) & (act["issue_type_id"] == item["issue_type_id"])]
    K.block(f"{item['issue']} · {item['store_name']}", f"Status: {item['status']}", "clipboard-text")
    st.markdown(K.evidence_line(len(recs), _channels(recs["channel"])), unsafe_allow_html=True)
    st.dataframe(
        recs[["feedback_id", "created_at", "channel", "severity", "text"]], hide_index=True, width="stretch", height=200
    )
    a, b = st.columns(2, gap="large")
    with a, st.form(f"pe_fo_status_{item['key']}", border=False):
        status = st.selectbox("New status", p.cfg.work_statuses, index=p.cfg.work_statuses.index(item["status"]))
        note = st.text_input("Note", key=f"pe_fo_note_{item['key']}")
        if st.form_submit_button("Update status"):
            p.store.set_status(
                item["key"],
                status,
                p.user,
                note=note.strip(),
                event_target=f"{item['store_key'] or '-'} {item['issue_type_id']}",
            )
            st.toast(f"Status set to {status}.")
            st.rerun()
    with b, st.form(f"pe_fo_reroute_{item['key']}", border=False):
        fid = st.selectbox("Record with a wrong tag", recs["feedback_id"].tolist())
        codes = sorted(p.names)
        proposed = st.selectbox("Proposed issue type", codes, format_func=p.issue_label)
        reason = st.text_input("Reason")
        if st.form_submit_button("Request reroute"):
            try:
                p.store.request_reroute(fid, str(item["issue_type_id"]), proposed, reason, p.user)
                st.toast("Reroute requested; an admin decides it.")
            except ValueError as exc:
                K.state("error", str(exc))


# ------------------------------------------------------------------------------------------------ reroutes
def render_reroutes(p: PCtx) -> None:
    st = _st()
    admin = can(p.user, "decide_reroute")
    K.header(
        "Reroute requests",
        "Requests to change a wrong issue tag",
        "Function owners ask; an admin approves or rejects. An approved request is saved as a label correction beside the model's prediction, which is never overwritten.",
        p.user.scope_text,
        "arrows-clockwise",
    )
    req = p.store.reroutes(None if admin else p.user.username)
    if req.empty:
        K.state("empty", "No reroute requests yet." if admin else "You have not requested any reroutes.")
        return
    req["current"] = req["current_issue_type_id"].map(p.issue_label)
    req["proposed"] = req["proposed_issue_type_id"].map(p.issue_label)
    req["decision"] = req["decision"].fillna("pending")
    req["reason"] = req["reason"].fillna("").map(mask_pii)
    st.dataframe(req[["id", "feedback_id", "current", "proposed", "reason", "requested_by", "requested_at", "decision", "decided_by"]],
                 hide_index=True, width="stretch")  # fmt: skip
    pending = req[req["decision"] == "pending"]
    if admin and not pending.empty:
        K.block("Decide", "Approving saves a label correction in the review store and the audit log.", "check-circle")
        with st.form("pe_reroute_decide", border=False):
            rid = st.selectbox(
                "Request",
                pending["id"].tolist(),
                format_func=lambda i: f"#{i} {pending.set_index('id').loc[i, 'feedback_id']}",
            )
            decision = st.radio("Decision", ("approved", "rejected"), horizontal=True)
            note = st.text_input("Note")
            if st.form_submit_button("Save decision"):
                r = p.store.decide_reroute(int(rid), decision, p.user, note)
                if decision == "approved":
                    pred = p.base.predictions.set_index("feedback_id")
                    model = _model(pred.loc[r["feedback_id"]]) if r["feedback_id"] in pred.index else {}
                    p.reviews.record_decision(r["feedback_id"], "corrected", model, queue="reroute",
                                              human={"issue_type_id": r["proposed_issue_type_id"]}, note=note, reviewer=p.user.username)  # fmt: skip
                    p.store.audit("label_correction", p.user, target=r["feedback_id"], before=r["current_issue_type_id"],
                                  after=r["proposed_issue_type_id"], via="reroute")  # fmt: skip
                st.toast(f"Request {decision}.")
                st.rerun()


# ------------------------------------------------------------------------------------------------ call centre
def _correct_label_form(p: PCtx, ids: list[str], frame: pd.DataFrame, key: str, queue: str) -> None:
    st = _st()
    with st.form(key, border=False):
        fid = st.selectbox("Record", ids)
        c1, c2 = st.columns(2)
        code = c1.selectbox("Correct issue type", sorted(p.names), format_func=p.issue_label)
        sev = c2.selectbox("Correct severity", SEVERITIES)
        note = st.text_input("Note")
        if st.form_submit_button("Save correction"):
            row = frame.set_index("feedback_id").loc[fid]
            p.reviews.record_decision(fid, "corrected", _model(row), queue=queue, human={"issue_type_id": code, "severity": sev},
                                      note=note, reviewer=p.user.username)  # fmt: skip
            p.store.audit("label_correction", p.user, target=fid, before=f"{row.get('issue_type_id')} {row.get('severity')}",
                          after=f"{code} {sev}", via=queue)  # fmt: skip
            st.toast("Correction saved beside the model prediction.")


def render_cc_desk(p: PCtx) -> None:
    st = _st()
    K.header(
        "Call-Centre Supervisor",
        "Call-centre desk",
        "Call-centre tickets this week, with their predicted labels. Correct a wrong label; the model's prediction is kept beside your correction.",
        p.user.scope_text,
        "headset",
    )
    cur = p.week_records()
    if cur.empty:
        K.state("empty", "No call-centre tickets this week.")
        return
    counts = cur["region"].replace("", "unattributed").value_counts().to_dict()
    opts = [f"{r} ({n})" for r, n in sorted(counts.items())]
    want = [o.rsplit(" (", 1)[0] for o in (st.pills("Region", opts, selection_mode="multi", key="pe_cc_region") or [])]
    view = cur[cur["region"].replace("", "unattributed").isin(want)] if want else cur
    st.markdown(K.tiles([
        ("Tickets", f"{len(view):,}", "this week", "headset"),
        ("Actionable", int(view["actionable"].astype(int).sum()), "AI prediction", "tag"),
        ("P1", int(view["p1"].astype(bool).sum()), "unverified until reviewed", "siren"),
    ]), unsafe_allow_html=True)  # fmt: skip
    K.block("Tickets", _week_caption(p), "list-checks")
    st.markdown(K.evidence_line(len(view), [CALL_CHANNEL]), unsafe_allow_html=True)
    show = view.assign(issue=view["issue_type_id"].map(p.issue_label))
    st.dataframe(
        show[["feedback_id", "created_at", "region", "store_name", "issue", "severity", "text"]],
        hide_index=True,
        width="stretch",
        height=320,
    )
    K.block("Correct a label", "Saved in the review store and the audit log.", "pencil-simple")
    _correct_label_form(p, view["feedback_id"].tolist(), view, "pe_cc_correct", "call_centre")


def render_duplicates(p: PCtx) -> None:
    st = _st()
    K.header(
        "Call-Centre Supervisor",
        "Duplicate incident groups",
        "Groups of records the engine thinks describe the same incident, where at least one is a call-centre ticket. Linking never deletes or merges records.",
        p.user.scope_text,
        "git-merge",
    )
    view = p.base.view(p.week)
    assoc = view.association
    if assoc is None or assoc.cards.empty:
        K.state("empty", "No duplicate groups this week.")
        return
    recs = redact(view.records.set_index("feedback_id", drop=False), p.user, p.cfg)
    cards = assoc.cards[assoc.cards["channels"].astype(str).str.contains(CALL_CHANNEL)]
    if cards.empty:
        K.state("empty", "No duplicate groups include a call-centre ticket this week.")
        return
    K.block(
        "Groups",
        f"{len(cards)} group(s) · {_week_caption(p)}. Only call-centre tickets are shown; other channels are counted.",
        "link",
    )
    for _, c in cards.iterrows():
        ids = [x for x in str(c["feedback_ids"]).split(";") if x]
        call = [i for i in ids if i in recs.index and recs.loc[i, "channel"] == CALL_CHANNEL]
        with st.expander(
            f"{p.issue_label(c['issue_type_id'])} · {c['label']} · {len(ids)} records ({len(call)} call-centre)"
        ):
            st.markdown(K.evidence_line(len(ids), str(c["channels"])), unsafe_allow_html=True)
            for i in call:
                r = recs.loc[i]
                st.markdown(K.quote(r["text"], f"{i} · {str(r['created_at'])[:16]}"), unsafe_allow_html=True)
            if len(ids) > len(call):
                st.caption(f"{len(ids) - len(call)} record(s) from other channels are outside your scope.")
            if len(call) >= 2 and st.button("Link these tickets as the same incident", key=f"pe_dup_{c['card_id']}"):
                for a, b in itertools.pairwise(call):
                    p.reviews.link_decision(
                        a, b, str(c["label"]), "same incident", reviewer=p.user.username, note="call-centre supervisor"
                    )
                p.store.audit("duplicate_link", p.user, target=str(c["card_id"]), records=";".join(call))
                st.toast("Linked. No record was deleted.")
    K.block("Link two tickets", "For duplicates the engine missed.", "link")
    call_ids = p.week_records()["feedback_id"].tolist()
    if len(call_ids) >= 2:
        with st.form("pe_dup_manual", border=False):
            a, b = st.columns(2)
            x = a.selectbox("Ticket", call_ids, key="pe_dup_a")
            y = b.selectbox("Same incident as", call_ids, index=1, key="pe_dup_b")
            if st.form_submit_button("Link"):
                if x == y:
                    K.state("error", "Choose two different tickets.")
                else:
                    p.reviews.link_decision(x, y, "manual", "same incident", reviewer=p.user.username)
                    p.store.audit("duplicate_link", p.user, target=f"{x};{y}", via="manual")
                    st.toast("Linked. No record was deleted.")


# ------------------------------------------------------------------------------------------------ admin
def render_admin_console(p: PCtx, read_json) -> None:
    st = _st()
    K.header(
        "Admin / Data Analyst",
        "Admin console",
        "Model health, label corrections and the rules in force. Users, roles and the full audit log have their own pages.",
        p.user.scope_text,
        "gauge",
    )
    res = read_json("phase2/locked_fold.json").get("result", {})
    off = res.get("official", {})
    K.block(
        "Model health",
        "Measured once on the locked fold (nothing tuned after). The hidden-split score is unknown.",
        "gauge",
    )
    if off:
        st.markdown(K.tiles([
            ("Composite", f"{off.get('classification_score', 0):.3f}", f"locked fold · {res.get('n_test', '?')} records", "check-circle"),
            ("Issue macro F1", f"{off.get('issue_type_macro_f1', 0):.3f}", "measured", "tag"),
            ("Severity weighted F1", f"{off.get('severity_weighted_f1', 0):.3f}", "measured", "warning"),
            ("Actionable F1", f"{off.get('actionable_f1', 0):.3f}", "measured", "list-checks"),
        ]), unsafe_allow_html=True)  # fmt: skip
    else:
        K.state("error", "The locked-fold results file could not be read.")
    summ = p.reviews.record_summary()
    st.markdown(K.tiles([
        ("Human reviews", summ.get("reviewed", 0), "records with a decision", "user"),
        ("Confirmed share", f"{summ.get('confirmed_share', 0):.0%}" if summ.get("reviewed") else "none yet", "of reviewed", "check-circle"),
        ("Issue labels changed", summ.get("issue_changed", 0), "by corrections", "pencil-simple"),
    ]), unsafe_allow_html=True)  # fmt: skip

    K.block(
        "Label corrections", "Every correction, newest first. The model's prediction stays beside it.", "pencil-simple"
    )
    h = p.reviews.record_history()
    corr = h[h["decision"] == "corrected"].sort_values("id", ascending=False) if not h.empty else h
    if corr.empty:
        K.state("empty", "No label corrections yet.")
    else:
        st.dataframe(corr[["created_at", "feedback_id", "queue", "model_issue_type_id", "human_issue_type_id", "model_severity", "human_severity", "reviewer", "note"]],
                     hide_index=True, width="stretch", height=220)  # fmt: skip
    with st.expander("Correct a label by record id"):
        fid = st.text_input("Record id", key="pe_admin_fid").strip()
        if fid:
            frame = p.base.records()
            hit = frame[frame["feedback_id"] == fid]
            if hit.empty:
                K.state("error", "No record with that id.")
            else:
                _correct_label_form(p, [fid], hit, "pe_admin_correct", "admin")

    K.block("Recent activity", "The last 10 audit events.", "list-checks")
    log = p.store.audit_log(10)
    if log.empty:
        K.state("empty", "No audit events yet.")
    else:
        st.dataframe(log, hide_index=True, width="stretch")


def render_users(p: PCtx) -> None:
    st = _st()
    K.header(
        "Admin / Data Analyst",
        "Users and roles",
        "Create accounts, change a role or scope, deactivate. Accounts are named by designation; demo accounts are marked.",
        p.user.scope_text,
        "users",
    )
    users = p.store.users()
    st.dataframe(users, hide_index=True, width="stretch", height=300)
    stores = p.base.bundle.stores
    regions = sorted(stores["region"].unique())
    store_ids = sorted(stores["store_id"])

    def scope_inputs(prefix: str):
        c1, c2, c3 = st.columns(3)
        region = c1.selectbox("Region (regional manager)", ["", *regions], key=f"{prefix}_region")
        store_id = c2.selectbox("Store (store manager)", ["", *store_ids], key=f"{prefix}_store",
                                format_func=lambda s: f"{s} {p.store_names.get(s, '')}".strip())  # fmt: skip
        function = c3.selectbox("Function (function owner)", ["", *FUNCTIONS], key=f"{prefix}_function")
        return region, store_id, function

    a, b = st.columns(2, gap="large")
    with a:
        K.block(
            "Create a user",
            f"Passwords need at least {p.cfg.min_password_chars} characters and are stored hashed.",
            "user",
        )
        with st.form("pe_user_create", border=False):
            username = st.text_input("Username", placeholder="e.g. sm.store-name")
            designation = st.text_input("Designation", placeholder="e.g. Store Manager, Koramangala")
            role = st.selectbox("Role", ROLES, format_func=ROLE_LABEL.get)
            region, store_id, function = scope_inputs("pe_new")
            pw = st.text_input("Password", type="password", autocomplete="new-password")
            if st.form_submit_button("Create user"):
                try:
                    if role == STORE_MANAGER and store_id and not region:
                        region = str(stores.set_index("store_id").loc[store_id, "region"])
                    p.store.create_user(username, pw, designation=designation.strip() or ROLE_LABEL[role], role=role,
                                        region=region if role in (REGIONAL_MANAGER, STORE_MANAGER) else "",
                                        store_id=store_id if role == STORE_MANAGER else "",
                                        function=function if role == FUNCTION_OWNER else "", by=p.user)  # fmt: skip
                    st.toast("User created.")
                    st.rerun()
                except ValueError as exc:
                    K.state("error", str(exc))
    with b:
        K.block("Change role or access", "Ends the user's open sessions.", "user-gear")
        with st.form("pe_user_change", border=False):
            who = st.selectbox("User", users["username"].tolist() if not users.empty else [])
            role = st.selectbox("New role", ROLES, format_func=ROLE_LABEL.get, key="pe_chg_role")
            region, store_id, function = scope_inputs("pe_chg")
            active = st.radio("Account", ("active", "deactivated"), horizontal=True)
            if st.form_submit_button("Save") and who:
                try:
                    if role == STORE_MANAGER and store_id and not region:
                        region = str(stores.set_index("store_id").loc[store_id, "region"])
                    p.store.change_role(who, role, region=region if role in (REGIONAL_MANAGER, STORE_MANAGER) else "",
                                        store_id=store_id if role == STORE_MANAGER else "",
                                        function=function if role == FUNCTION_OWNER else "", by=p.user)  # fmt: skip
                    was_active = bool(users.set_index("username").loc[who, "active"])
                    if was_active != (active == "active"):
                        p.store.set_active(who, active == "active", by=p.user)
                    st.toast("Saved.")
                    st.rerun()
                except ValueError as exc:
                    K.state("error", str(exc))


def render_audit(p: PCtx) -> None:
    st = _st()
    K.header(
        "Admin / Data Analyst",
        "Audit log",
        "Sign-ins, status changes, label corrections, reroutes, duplicate links, rule and role changes. Append-only.",
        p.user.scope_text,
        "list-checks",
    )
    log = p.store.audit_log(5000)
    if log.empty:
        K.state("empty", "No audit events yet.")
        return
    counts = log["event"].value_counts().to_dict()
    opts = [f"{e} ({counts[e]})" for e in AUDIT_EVENTS if e in counts]
    want = [o.rsplit(" (", 1)[0] for o in (st.pills("Event", opts, selection_mode="multi", key="pe_audit_ev") or [])]
    view = log[log["event"].isin(want)] if want else log
    view = view.assign(details=view["details"].fillna("").map(mask_pii))  # notes are free text: mask on display
    st.dataframe(view, hide_index=True, width="stretch", height=480)
    st.download_button("Download CSV", view.to_csv(index=False).encode("utf-8"), "audit_log.csv", "text/csv")


def render_no_permission(p_user: User, page_title: str) -> None:
    K.header("No permission", page_title, "This page is outside your role.", p_user.scope_text, "lock-key")
    K.state(
        "denied",
        f"You do not have access to this page. You are signed in as {p_user.designation} "
        f"({ROLE_LABEL[p_user.role]}, {p_user.scope_text}). The attempt was logged.",
    )


# ------------------------------------------------------------------------------------------------ judge hub
JUDGE_TOUR = (
    (
        "Executive (VP Retail)",
        "All five regions, trend arrows, critical issues, precision statement, escalation rules.",
    ),
    ("Regional Manager", "The weekly regional brief and its one-page PDF, locked to one region."),
    ("Store Manager", "One store: issues with evidence quotes, emerging flags; acknowledge, assign, resolve."),
    ("Function Owner", "A work queue for one function across regions; status changes and reroute requests."),
    (
        "Call-Centre Supervisor",
        "Call-centre tickets only; label corrections and duplicate groups linked, never deleted.",
    ),
    ("Admin / Data Analyst", "Model health, label corrections, reroute decisions, users and roles, the audit log."),
)


def render_judge_hub(p: PCtx, personas: list, on_view_as, on_start_demo, pages: dict) -> None:
    """The judge account's start page: every role one click away, the guided walk-through, every page."""
    st = _st()
    K.header(
        "Judge demo",
        "Everything in one account",
        "Preview each role exactly as it works, run the guided walk-through, or open any page. Demo data only.",
        "All access · demo account",
        "identification-badge",
    )
    st.markdown(K.tiles([
        ("Roles to preview", len(JUDGE_TOUR), "real pages, scope and HR rule", "users"),
        ("Dashboard pages", len([k for k in pages if k not in ("signin",) and k not in PERSONA_PAGES]), "every existing page", "gauge"),
        ("Guided walk-through", "12 steps", "the judge demo script", "flow-arrow"),
        ("Audit", "on", "every sign-in and action is logged", "list-checks"),
    ]), unsafe_allow_html=True)  # fmt: skip

    K.block(
        "Preview a role",
        "Opens that role's own start page with its pages and data scope. Switch back from the banner or the sidebar.",
        "eye-slash",
    )
    by_role: dict[str, list] = {}
    for u in personas:
        by_role.setdefault(u.role, []).append(u)
    roles_in_order = [r for r in ROLES if r in by_role]
    for row in (roles_in_order[:3], roles_in_order[3:]):
        cols = st.columns(3, gap="small")
        for col, role in zip(cols, row, strict=False):
            label, summary = next(
                ((lab, sm) for lab, sm in JUDGE_TOUR if lab == ROLE_LABEL[role]), (ROLE_LABEL[role], "")
            )
            with col, st.container(border=True, key=f"pe_hub_{role}"):
                st.markdown(f"<div class='pe-rolecard-name'>{K.icon(ROLE_ICON[role])}{K.esc(label)}</div>"
                            f"<div class='pe-rolecard-sum'>{K.esc(summary)}</div>", unsafe_allow_html=True)  # fmt: skip
                users = by_role[role]
                pick = users[0].username
                if len(users) > 1:
                    st.markdown(
                        f"<div class='pe-hub-more'>{len(users) - 1} more accounts in View as.</div>",
                        unsafe_allow_html=True,
                    )
                st.button(
                    f"View as {label}", key=f"pe_hub_go_{role}", on_click=on_view_as, args=(pick,), width="stretch"
                )

    a, b = st.columns(2, gap="large")
    with a:
        K.block(
            "Guided walk-through",
            "Twelve numbered steps through the real pages, each with the right week and region.",
            "flow-arrow",
        )
        st.button("Start the judge demo", key="pe_hub_demo", on_click=on_start_demo, type="primary")
        if "demo" in pages:
            st.page_link(pages["demo"], label="See the twelve steps first")
    with b:
        K.block("How access is enforced", "", "shield-check")
        st.markdown(
            "<div class='pe-list'>"
            "<div>Each role's data is filtered in Python before a page receives it.</div>"
            "<div>A page outside a role shows no-permission and is logged; no data is sent.</div>"
            "<div>HR-sensitive issues are counted for everyone, but their text is shown only to HR, executives and admins.</div>"
            "<div>Names and phone numbers are masked in every quote; feedback stays unverified until a person reviews it.</div>"
            "</div>",
            unsafe_allow_html=True,
        )
