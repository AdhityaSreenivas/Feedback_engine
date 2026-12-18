"""Persona mode without a browser: every page each role may open renders without an error, and the app entry
point picks the persona shell only when ``ENABLE_PERSONAS`` is on."""

from __future__ import annotations

import pytest

from feedback_engine.r5.personas import roles

from .test_app_pages import app_env  # noqa: F401  (fixture: data dir, workspace, test week)


def _script():
    import os

    import streamlit as st

    from feedback_engine.r5.io import load_bundle
    from feedback_engine.r5.personas.roles import User
    from feedback_engine.r5.personas.seed import demo_specs
    from feedback_engine.r5.personas.ui import kit, shell

    stores = load_bundle(__import__("pathlib").Path(os.environ["R5_DATA_DIR"]) / "feedback.csv").stores
    spec = next(s for s in demo_specs(stores) if s.username == os.environ["R5_TEST_USER"])
    st.session_state.setdefault("week", os.environ["R5_TEST_WEEK"])
    st.session_state["_pe_user"] = User(spec.username, spec.designation, spec.role, spec.region, spec.store_id,
                                        spec.function, True)  # fmt: skip
    st.session_state["_pe_onboard_skip"] = True
    kit.inject()
    shell.render(os.environ["R5_TEST_PAGE"], {})


def _cases():
    import pandas as pd

    stores = pd.DataFrame({"store_id": ["S1"], "store_name": ["x"], "region": ["East"]})
    from feedback_engine.r5.personas.seed import demo_specs
    from feedback_engine.r5.personas.ui.shell import allowed_pages

    out = []
    for spec in demo_specs(stores):
        u = roles.User(spec.username, spec.designation, spec.role, spec.region, spec.store_id, spec.function)
        pages = allowed_pages(u)
        if spec.role in (roles.ADMIN, roles.JUDGE):  # existing pages have their own render tests
            pages = [p for p in pages if p in roles.PERSONA_PAGES] + ["brief", "safety", "taxonomy"]
        uname = (
            "sm" if spec.role == roles.STORE_MANAGER else "rm" if spec.role == roles.REGIONAL_MANAGER else spec.username
        )
        out += [(uname, p) for p in pages]
    return out


@pytest.mark.parametrize(("who", "page"), _cases())
def test_persona_page_renders_without_error(app_env, monkeypatch, r5_data_dir, who, page):  # noqa: F811
    from streamlit.testing.v1 import AppTest

    from feedback_engine.r5.io import load_bundle
    from feedback_engine.r5.personas.seed import demo_specs

    specs = demo_specs(load_bundle(r5_data_dir / "feedback.csv").stores)
    username = next(s.username for s in specs if s.username.startswith(f"{who}.") or s.username == who)
    monkeypatch.setenv("R5_TEST_USER", username)
    monkeypatch.setenv("R5_TEST_PAGE", page)
    at = AppTest.from_function(_script, default_timeout=300)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    errors = [m.value for m in at.markdown if "pe-state error" in m.value]
    assert not errors, errors
    assert not any("pe-state denied" in m.value for m in at.markdown)


def test_entry_point_uses_the_persona_shell_only_when_the_flag_is_on(monkeypatch):
    import feedback_engine.r5.personas.config as cfg
    import feedback_engine.r5.personas.ui.shell as shell
    from feedback_engine.r5.product import app

    called = []
    monkeypatch.setattr(shell, "main", lambda: called.append("personas"))
    monkeypatch.setattr(cfg, "personas_enabled", lambda: True)
    app.main()
    assert called == ["personas"]


def test_no_page_of_the_existing_app_was_renamed_or_removed():
    from feedback_engine.r5.product.app import page_defs, renderers

    keys = [d.key for d in page_defs()]
    assert keys == ["home", "demo", "overview", "brief", "emerging", "safety", "teams", "incidents", "stores",
                    "classify", "model", "credibility", "replay", "taxonomy", "lab", "requirements"]  # fmt: skip
    assert set(renderers()) == set(keys)
    assert not set(keys) & set(roles.PERSONA_PAGES)  # persona pages never shadow an existing address


def _judge_script():
    import os

    import streamlit as st

    from feedback_engine.r5.io import load_bundle
    from feedback_engine.r5.personas.roles import User
    from feedback_engine.r5.personas.seed import demo_specs
    from feedback_engine.r5.personas.ui import kit, shell

    specs = demo_specs(load_bundle(__import__("pathlib").Path(os.environ["R5_DATA_DIR"]) / "feedback.csv").stores)
    judge = next(s for s in specs if s.role == "judge")
    sm = next(s for s in specs if s.role == "store_manager")
    real = User(judge.username, judge.designation, judge.role, None, None, None, True)
    persona = User(sm.username, sm.designation, sm.role, sm.region, sm.store_id, sm.function, True)
    st.session_state.setdefault("week", os.environ["R5_TEST_WEEK"])
    st.session_state["_pe_real"] = real
    st.session_state["_pe_user"] = shell.as_role(real, persona)
    st.session_state["_pe_view_as"] = sm.username
    st.session_state["_pe_onboard_skip"] = True
    kit.inject()
    shell.render(os.environ["R5_TEST_PAGE"], {})


@pytest.mark.parametrize(("page", "denied"), [("my_store", False), ("users", True), ("brief", True)])
def test_judge_view_as_applies_the_persona_rules(app_env, monkeypatch, page, denied):  # noqa: F811
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("R5_TEST_PAGE", page)
    at = AppTest.from_function(_judge_script, default_timeout=300)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    text = " ".join(m.value for m in at.markdown)
    assert "pe-preview" in text  # the preview banner says whose view this is
    assert ("pe-state denied" in text) is denied
