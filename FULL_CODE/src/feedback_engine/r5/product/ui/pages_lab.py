"""Custom Dataset Lab page: upload, map, validate, run (predict-only or train-and-evaluate), compare."""

from __future__ import annotations

import json

import pandas as pd
import streamlit as st

from ...lab.config import lab_settings
from ...lab.demo_bundle import build_public_slice, build_synthetic_bundle
from ...lab.ingest import (
    KNOWN_FILES,
    REFERENCE_FILES,
    IngestError,
    apply_mapping,
    extract_zip_safely,
    read_header,
    save_csv_upload,
    schema_table,
    template_csv,
)
from ...lab.runner import compare_runs, run_predict_only, run_train_evaluate
from ...lab.validate import FAIL, PASS, WARN, validate_bundle
from ...lab.workspace import (
    Workspace,
    borrow_reference_files,
    create_workspace,
    delete_workspace,
    list_workspaces,
    stage_uploads,
    workspace_table,
)
from . import theme as T
from .context import AppContext, data_dir
from .pages_model import _render_custom_run, official_model

STATUS_TONE = {PASS: "ok", WARN: "warn", FAIL: "fail"}


def _active() -> Workspace | None:
    wid = st.session_state.get("lab_ws")
    for w in list_workspaces():
        if w.id == wid:
            return w
    return None


def _set_active(w: Workspace) -> None:
    st.session_state["lab_ws"] = w.id


def render_lab(ctx: AppContext) -> None:
    cfg = lab_settings()
    T.page_header(
        "Data",
        "Custom dataset lab",
        "Bring your own feedback data in the RT-05 format. Validate it, score it with the submitted model, or train and "
        "evaluate the same configuration on your labels with a time split. Everything stays in a local workspace, "
        "separate from the official files.",
    )
    ws = _active()
    items = list_workspaces()
    c = st.columns([2, 1.2, 1.2, 1.2])
    labels = {w.id: f"{w.meta().get('name')} · {w.meta().get('created')}" for w in items}
    if items:
        pick = c[0].selectbox(
            "Active dataset",
            [w.id for w in items],
            index=[w.id for w in items].index(ws.id) if ws else 0,
            format_func=labels.get,
            key="lab_pick",
        )
        ws = next(w for w in items if w.id == pick)
        _set_active(ws)
    else:
        c[0].markdown(
            "<div class='vs-meta' style='padding-top:32px'>No dataset yet: create one or load a demo dataset.</div>",
            unsafe_allow_html=True,
        )
    if c[1].button(
        "Demo: synthetic bundle",
        width="stretch",
        help="Small seeded synthetic dataset, clearly labelled synthetic.",
    ):
        w = create_workspace("Synthetic demo bundle", source="synthetic demo bundle")
        build_synthetic_bundle(data_dir(), w)
        stage_uploads(w)
        _set_active(w)
        st.rerun()
    if c[2].button(
        "Demo: public-data slice",
        width="stretch",
        help="The labelled weeks of the official data, copied: not new data.",
    ):
        w = create_workspace("Public-data slice (labelled weeks)", source="public-data slice")
        build_public_slice(data_dir(), w)
        stage_uploads(w)
        _set_active(w)
        st.rerun()
    with c[3].popover("New empty dataset", width="stretch"):
        name = st.text_input("Dataset name", max_chars=60, key="lab_newname")
        if st.button("Create", key="lab_create") and name.strip():
            _set_active(create_workspace(name.strip()))
            st.rerun()

    tabs = st.tabs(["1 · Upload & map", "2 · Validate", "3 · Run", "Workspaces & compare", "Format & templates"])
    with tabs[4]:
        st.dataframe(schema_table(), hide_index=True, width="stretch")
        cols = st.columns(len(KNOWN_FILES))
        for col, f in zip(cols, KNOWN_FILES, strict=False):
            col.download_button(f"Template: {f}", template_csv(f), file_name=f, mime="text/csv", key=f"tpl-{f}")
        st.caption(
            f"Limits: {cfg.max_file_mb:g} MB per CSV, {cfg.max_zip_mb:g} MB per ZIP, {cfg.max_unzipped_mb:g} MB expanded, "
            f"{cfg.max_zip_members} ZIP entries. Only the five file names above are accepted; paths inside a ZIP are ignored. "
            "Timestamps: YYYY-MM-DDTHH:MM:SS (naive local time). Settings: FULL_CODE/configs/r5/lab.json."
        )
    if ws is None:
        with tabs[0]:
            T.empty_state("Create a dataset or load a demo dataset first.")
        return
    meta = ws.meta()
    if meta.get("synthetic"):
        T.callout(meta.get("notice", ""), "warn", "Synthetic data.")
    elif meta.get("source", "").startswith("public-data slice"):
        T.callout(meta.get("notice", ""), "info", "Public-data slice.")

    with tabs[0]:
        up = st.file_uploader(
            "CSV files or one ZIP bundle", type=["csv", "zip"], accept_multiple_files=True, key=f"up-{ws.id}"
        )
        if up and st.button("Add these files", type="primary"):
            for f in up:
                try:
                    data = f.getvalue()
                    if f.name.lower().endswith(".zip"):
                        r = extract_zip_safely(data, ws.upload_dir, cfg)
                        st.success(f"{f.name}: added {', '.join(r.written)}")
                        for name, why in r.skipped:
                            st.warning(f"Skipped {name}: {why}")
                    else:
                        save_csv_upload(f.name, data, ws.upload_dir, cfg)
                        st.success(f"Added {f.name}")
                except IngestError as exc:
                    st.error(f"{f.name}: {exc}")
            stage_uploads(ws)
        present = sorted(p.name for p in ws.upload_dir.glob("*.csv"))
        T.section(
            "Files in this dataset",
            "Uploaded bytes are stored unchanged; the lab runs on copies in the dataset's data folder.",
        )
        rows = []
        for n in KNOWN_FILES:
            src = (
                "uploaded"
                if n in present
                else ("borrowed official" if n in meta.get("borrowed_reference_files", []) else "missing")
            )
            rows.append({"file": n, "status": src})
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        missing_ref = [n for n in REFERENCE_FILES if not (ws.data_dir / n).exists()]
        if missing_ref:
            st.markdown(
                "**Reference files missing.** You can borrow the official ones; this is recorded in the dataset and shown on every report."
            )
            if st.button(f"Borrow official {', '.join(missing_ref)}"):
                done = borrow_reference_files(ws, data_dir(), missing_ref)
                st.success(f"Borrowed {done}")
                st.rerun()
        T.section(
            "Column mapping",
            "If a file uses other column names, map them to the required names. A mapped copy is written; the upload is untouched.",
        )
        for n in present:
            need = KNOWN_FILES[n]
            have = read_header(ws.upload_dir / n)
            missing = [c for c in need if c not in have]
            if not missing:
                continue
            with st.container(border=True):
                st.markdown(f"**{n}**: missing {', '.join(missing)}")
                mapping = {}
                cols = st.columns(min(4, len(missing)))
                for i, req in enumerate(missing):
                    src = cols[i % len(cols)].selectbox(
                        f"{req} ←", ["(none)", *[h for h in have if h not in need]], key=f"map-{ws.id}-{n}-{req}"
                    )
                    if src != "(none)":
                        mapping[src] = req
                if st.button(f"Apply mapping to {n}", key=f"apply-{n}"):
                    try:
                        rec = apply_mapping(ws.upload_dir / n, ws.data_dir / n, mapping, need)
                        ws.update_meta(column_mappings=[*meta.get("column_mappings", []), rec])
                        st.success(
                            f"Mapped copy written: {rec['renamed']}; still missing: {rec['still_missing'] or 'none'}"
                        )
                    except IngestError as exc:
                        st.error(str(exc))
        for n in ws.files():
            with st.expander(f"Preview {n}"):
                st.dataframe(
                    pd.read_csv(ws.data_dir / n, dtype=str, keep_default_na=False, nrows=20),
                    hide_index=True,
                    width="stretch",
                )

    with tabs[1]:
        if st.button("Run validation", type="primary", key="val_go"):
            rep = validate_bundle(ws.data_dir, cfg)
            ws.save_validation(rep.to_dict())
            st.session_state[f"val-md-{ws.id}"] = rep.to_markdown()
        v = ws.validation()
        if not v:
            T.empty_state("Not validated yet.")
        else:
            tone = STATUS_TONE[v["overall"]]
            T.kpi_row(
                [
                    ("Overall", v["overall"], "", T.badge_html(v["overall"], tone)),
                    ("Predict-only", "possible" if v["can_predict"] else "not possible", "feedback + reference files"),
                    (
                        "Train & evaluate",
                        "possible" if v["can_train"] else "not possible",
                        "needs valid labels in 2+ weeks",
                    ),
                    ("Rows", T.fmt_int(v["stats"].get("feedback_rows")), v["stats"].get("date_range", "")),
                ]
            )
            df = pd.DataFrame(v["checks"])
            st.dataframe(
                df.style.map(
                    lambda s: {PASS: "color:#1e7a3a", WARN: "color:#a15c00", FAIL: "color:#b42318;font-weight:600"}.get(
                        s, ""
                    ),
                    subset=["status"],
                ),
                hide_index=True,
                width="stretch",
                height=420,
            )
            st.json(v["stats"], expanded=False)
            dist = v.get("label_distribution", {}).get("issue_type_id")
            if dist:
                T.section("Label distribution (issue type)")
                T.show(
                    T.bar(
                        pd.DataFrame({"issue": list(dist), "labels": list(dist.values())}),
                        "issue",
                        "labels",
                        height=max(200, 14 * len(dist)),
                        title_val="Labels",
                    )
                )
            c1, c2 = st.columns(2)
            c1.download_button(
                "Download report (JSON)",
                json.dumps(v, indent=2),
                file_name=f"validation_{ws.id}.json",
                mime="application/json",
            )
            md = st.session_state.get(f"val-md-{ws.id}") or validate_bundle(ws.data_dir, cfg).to_markdown()
            c2.download_button(
                "Download report (Markdown)", md, file_name=f"validation_{ws.id}.md", mime="text/markdown"
            )

    with tabs[2]:
        v = ws.validation()
        if not v:
            T.empty_state("Validate the dataset first.")
        else:
            a, b = st.columns(2)
            with a, st.container(border=True):
                st.markdown(
                    f"**Mode A · Predict only** {T.badge_html('no labels needed', 'info')}", unsafe_allow_html=True
                )
                st.caption(
                    "The submitted model (trained on the official public labels) scores every uploaded record. Without labels "
                    "its accuracy cannot be checked. If labels are present, rows seen in official training are excluded and the "
                    "rest are scored as an external check."
                )
                if st.button("Run predict-only", disabled=not v["can_predict"], type="primary", key="run_a"):
                    with st.spinner("Scoring"):
                        st.session_state["lab_last"] = run_predict_only(ws, official_model())
            with b, st.container(border=True):
                st.markdown(
                    f"**Mode B · Train & evaluate** {T.badge_html('time split', 'info')}", unsafe_allow_html=True
                )
                st.caption(
                    f"The same fixed configuration (no tuning) is trained on the earliest labelled weeks and scored once on the "
                    f"latest {cfg.test_week_share:.0%} of labelled weeks (at least {cfg.min_test_weeks}). Every test row is later "
                    "than every training row."
                )
                if st.button("Run train & evaluate", disabled=not v["can_train"], type="primary", key="run_b"):
                    with st.spinner("Training and evaluating"):
                        try:
                            st.session_state["lab_last"] = run_train_evaluate(ws, cfg)
                        except (ValueError, AssertionError) as exc:
                            st.error(str(exc))
            runs = ws.runs()
            if runs:
                T.section("Runs of this dataset")
                st.dataframe(pd.DataFrame(runs).drop(columns=["path"]), hide_index=True, width="stretch")
                rid = st.selectbox("Show run", [r["run_id"] for r in runs], key=f"runpick-{ws.id}")
                run = ws.run(rid)
                _render_custom_run(run["metrics"])
                c1, c2 = st.columns(2)
                c1.download_button(
                    "Download predictions (CSV)",
                    run["predictions_path"].read_bytes(),
                    file_name=f"{rid}_predictions.csv",
                    mime="text/csv",
                )
                c2.download_button(
                    "Download metrics (JSON)",
                    json.dumps(run["metrics"], indent=2),
                    file_name=f"{rid}_metrics.json",
                    mime="application/json",
                )

    with tabs[3]:
        tbl = workspace_table(items)
        st.dataframe(tbl, hide_index=True, width="stretch")
        all_runs = {f"{w.meta().get('name')} · {r['run_id']}": (w, r["run_id"]) for w in items for r in w.runs()}
        if len(all_runs) >= 2:
            T.section("Compare two runs")
            c1, c2 = st.columns(2)
            ka = c1.selectbox("Run A", list(all_runs), key="cmp_a")
            kb = c2.selectbox("Run B", list(all_runs), index=1, key="cmp_b")
            ma = all_runs[ka][0].run(all_runs[ka][1])["metrics"]
            mb = all_runs[kb][0].run(all_runs[kb][1])["metrics"]
            st.dataframe(compare_runs(ma, mb).astype(str), hide_index=True, width="stretch")
            st.caption("Runs on different datasets are not comparable as model quality: they measure different data.")
        with st.expander("Delete the active dataset"):
            ok = st.checkbox(
                f"Yes, delete '{ws.meta().get('name')}' and its runs from the local workspace", key="del_ok"
            )
            if st.button("Delete", disabled=not ok):
                delete_workspace(ws)
                st.session_state.pop("lab_ws", None)
                st.rerun()
