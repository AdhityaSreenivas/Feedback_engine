"""Browser tests for role-based sign-in (``ENABLE_PERSONAS=1``): every persona signs in and lands on its own
page, sees only its pages, is refused other pages, stays in its scope, can act, and the screens pass an axe scan
on desktop and mobile. The flag-off app is covered by ``test_regional_manager_smoke`` and ``test_flag_off``.
"""

from __future__ import annotations

import re

import pytest

pytestmark = pytest.mark.e2e

# username (or prefix) -> (landing title, sidebar pages)
PERSONAS = {
    "vp.retail": (
        "All five regions this week",
        ["Executive overview", "Regional brief", "Emerging issues", "Issue taxonomy", "Model credibility",
         "Model & evaluation lab"],
    ),
    "rm.": ("Regional brief: ", ["Regional brief", "Issue taxonomy"]),
    "sm.": (None, ["My store", "Issue taxonomy"]),
    "fo.store-ops": ("Store Ops work queue", ["My work queue", "Reroute requests", "Issue taxonomy"]),
    "fo.hr": ("HR work queue", ["My work queue", "Reroute requests", "Issue taxonomy"]),
    "cc.supervisor": ("Call-centre desk", ["Call-centre desk", "Duplicate groups", "Issue taxonomy"]),
    "admin.analyst": ("Admin console", ["Admin console", "Users and roles", "Audit log", "Reroute requests"]),
}  # fmt: skip
LANDED = "h1.pe-title, :text('Regional brief:')"
ROLE_OF = {"vp.": "Executive (VP Retail)", "rm.": "Regional Manager", "sm.": "Store Manager", "fo.": "Function Owner",
           "cc.": "Call-Centre Supervisor", "admin.": "Admin / Data Analyst"}  # fmt: skip


def _idle(page) -> None:
    """Wait until the app run has finished (Streamlit keeps stale elements on screen while a run is going)."""
    for _ in range(2):
        page.wait_for_timeout(400)
        page.locator("[data-testid='stStatusWidget']").wait_for(state="detached", timeout=120_000)
        page.locator("[data-testid='stSpinner']").first.wait_for(state="detached", timeout=120_000)


def _open_signin(page, url: str, path: str = "/") -> None:
    page.goto(url + path)
    page.get_by_text("Choose your role").first.wait_for(timeout=120_000)
    _idle(page)


def _home(page) -> None:
    """Every sign-in opens Home first: wait for its animated hero."""
    _idle(page)
    page.locator(".vs-hero .fe-stage, .pe-state.denied").first.wait_for(timeout=120_000)
    _idle(page)


def _to_start(page) -> None:
    """From Home to the role's own start page (the judge: the Judge hub)."""
    go = page.locator(".st-key-pe_home_go_0 button")
    if go.count():
        go.click()
    else:
        # in-app navigation (the sidebar is collapsed on a phone)
        page.evaluate("history.pushState({}, '', '/judge_hub'); window.dispatchEvent(new PopStateEvent('popstate'))")
    _idle(page)
    page.locator(LANDED).first.wait_for(timeout=120_000)
    _idle(page)


def _demo_sign_in(page, username: str, start: bool = True) -> None:
    if username == "judge.demo":
        page.get_by_role("button", name="Sign in as the judge").click()
    else:
        _choose_role(page, next(r for p, r in ROLE_OF.items() if username.startswith(p)))
        page.locator(f"[class*='st-key-pe_lg_row_{username.replace('.', '_')}'] button").first.click()
    _home(page)
    if start:
        _to_start(page)


def _choose_role(page, label: str) -> None:
    page.locator("[data-testid='stRadioOption']", has_text=label).click()
    _idle(page)
    page.get_by_text(f"Signing in as {label}").wait_for(timeout=60_000)


def _sidebar_links(page) -> list[str]:
    """The sidebar's page links after Home (Home is always first once signed in)."""
    links = [t.strip() for t in page.locator("[data-testid='stSidebar'] [data-testid='stPageLink']").all_inner_texts()]
    return links[1:] if links[:1] == ["Home"] else links


def _no_exceptions(page) -> None:
    assert page.locator("[data-testid='stException']").count() == 0
    assert page.locator(".pe-state.error").count() == 0


def test_signin_page_shows_role_cards_and_demo_accounts(page, persona_app):
    url, _ = persona_app
    _open_signin(page, url)
    assert page.locator("[data-testid='stRadioOption']").count() == 6  # the six roles, as one radio group
    assert page.locator("[class*='st-key-pe_lg_row_']").count() == 0  # demo accounts only once a role is chosen
    users = []
    for label in ROLE_OF.values():
        _choose_role(page, label)
        users += page.locator("[class*='st-key-pe_lg_row_']").all_inner_texts()
    assert len(users) == 10 and not any("judge" in u for u in users)
    assert page.get_by_role("button", name="Sign in as the judge").count() == 1  # one slim judge bar
    assert _sidebar_links(page) == []  # nothing to open before sign-in
    assert not page.locator("[data-testid='stSidebar']").is_visible()  # no app shell on the sign-in page
    assert page.get_by_text("You are signed out.").count() == 0  # only after a real sign-out
    assert "unverified" in page.locator(".pe-lg-foot").inner_text()


@pytest.mark.parametrize("username", list(PERSONAS))
def test_each_persona_lands_on_its_page_and_sees_only_its_pages(page, persona_app, username):
    url, _ = persona_app
    _open_signin(page, url)
    _demo_sign_in(page, username)
    title, links = PERSONAS[username]
    heading = page.locator(LANDED).first.inner_text()
    if title:
        assert heading.startswith(title), heading
    links_now = _sidebar_links(page)
    assert links_now[: len(links)] == links
    if username != "admin.analyst":
        assert links_now == links
    else:
        assert "Users and roles" in links_now and "Regional brief" in links_now and "My store" not in links_now
    _no_exceptions(page)


@pytest.mark.parametrize(("username", "path"), [("sm.", "/users"), ("sm.", "/brief"), ("cc.supervisor", "/my_store"),
                                                ("fo.digital", "/audit"), ("vp.retail", "/users")])  # fmt: skip
def test_forbidden_pages_show_no_permission(page, persona_app, username, path):
    url, _ = persona_app
    _open_signin(page, url, path)  # the address is typed first; the sign-in still opens Home
    _demo_sign_in(page, username, start=False)
    page.evaluate(f"history.pushState({{}}, '', '{path}'); window.dispatchEvent(new PopStateEvent('popstate'))")
    _idle(page)
    page.locator(".pe-state.denied").wait_for(timeout=120_000)
    assert page.locator(".pe-state.denied").count() == 1
    assert "You do not have access to this page" in page.locator(".pe-state.denied").inner_text()
    assert page.locator("[data-testid='stDataFrame']").count() == 0  # no data behind the refusal


def test_regional_manager_sees_only_their_region_and_gets_the_pdf(page, persona_app):
    url, _ = persona_app
    _open_signin(page, url)
    _demo_sign_in(page, "rm.")
    region = page.locator(":text('Regional brief:')").first.inner_text().split(":", 1)[1].strip()
    page.get_by_role("combobox", name=re.compile("Region")).first.click()
    page.get_by_role("option").first.wait_for()
    assert [t.strip() for t in page.get_by_role("option").all_inner_texts()] == [region]
    page.keyboard.press("Escape")
    with page.expect_download() as dl:
        page.get_by_role("button", name="Download one-page PDF").click()
    with open(dl.value.path(), "rb") as fh:
        assert fh.read(5) == b"%PDF-"


def test_store_manager_scope_and_actions(page, persona_app):
    url, _ = persona_app
    _open_signin(page, url)
    _demo_sign_in(page, "sm.")
    scope = page.locator(".pe-scope").first.inner_text()
    store_id = scope.split()[1]
    assert page.locator(".pe-user").first.inner_text().count(store_id) >= 1
    for ev in page.locator(".pe-evidence").all_inner_texts()[:3]:
        assert "Evidence:" in ev or ev
    page.get_by_role("button", name="Skip").click()
    _idle(page)
    first = page.locator("[data-testid='stExpander']").first
    assert "Unverified feedback" in first.inner_text()
    first.get_by_role("button", name="Save").click()  # default action: acknowledge
    _idle(page)
    page.get_by_text(re.compile(r"^acknowledged \(1\)$")).first.wait_for(timeout=60_000)


def test_password_sign_in_with_the_keyboard_and_sign_out(page, persona_app):
    url, password = persona_app
    _open_signin(page, url)
    page.get_by_label("Username").click()
    page.keyboard.type("vp.retail")
    page.keyboard.press("Tab")
    page.keyboard.type(password)
    page.keyboard.press("Enter")
    _home(page)
    _to_start(page)
    assert page.locator(LANDED).first.inner_text().startswith("All five regions")
    page.get_by_role("button", name="Sign out").click()
    _idle(page)
    page.get_by_text("You are signed out.").wait_for(timeout=60_000)


def test_wrong_password_is_refused_without_saying_which_part_was_wrong(page, persona_app):
    url, _ = persona_app
    _open_signin(page, url)
    page.get_by_role("textbox", name="Username").fill("vp.retail")
    page.get_by_role("textbox", name="Password").fill("not the password")
    page.get_by_role("textbox", name="Password").press("Enter")  # submits the sign-in form
    _idle(page)
    msg = page.locator(".pe-state.error").inner_text()
    assert "do not match an active account" in msg


def test_admin_sees_actions_in_the_audit_log(page, persona_app):
    url, _ = persona_app
    _open_signin(page, url)
    page.get_by_role("textbox", name="Username").fill("cc.supervisor")
    page.get_by_role("textbox", name="Password").fill("wrong password here")
    page.get_by_role("textbox", name="Password").press("Enter")  # submits the sign-in form
    _idle(page)
    page.locator(".pe-state.error").wait_for(timeout=60_000)
    _demo_sign_in(page, "admin.analyst")
    page.locator("[data-testid='stSidebar']").get_by_text("Audit log", exact=True).click()
    _idle(page)
    page.locator("h1.pe-title", has_text="Audit log").wait_for(timeout=60_000)
    pills = " ".join(page.get_by_role("button").all_inner_texts())
    assert "login_demo" in pills and "login_failed" in pills


@pytest.mark.parametrize("viewport", [(1440, 900), (390, 844)], ids=["desktop", "mobile"])
@pytest.mark.parametrize("username", ["", "judge.demo", "vp.retail", "sm.", "fo.hr", "cc.supervisor", "admin.analyst"])
def test_axe_scan_and_no_horizontal_overflow(browser, persona_app, viewport, username):
    from axe_playwright_python.sync_playwright import Axe

    url, _ = persona_app
    ctx = browser.new_context(viewport={"width": viewport[0], "height": viewport[1]})
    page = ctx.new_page()
    page.set_default_timeout(60_000)
    try:
        _open_signin(page, url)
        if username:
            _demo_sign_in(page, username)
        page.wait_for_timeout(1500)
        result = Axe().run(page).response
        bad = [
            (v["id"], [n["target"] for n in v["nodes"]][:3])
            for v in result["violations"]
            if v["impact"] in ("serious", "critical")
        ]
        assert bad == [], bad
        overflow = page.evaluate("document.querySelector('[data-testid=stMain]').scrollWidth - window.innerWidth")
        assert overflow <= 1, f"main area wider than the screen by {overflow}px"
    finally:
        ctx.close()


def test_judge_account_has_every_page_and_previews_each_role(page, persona_app):
    url, _ = persona_app
    _open_signin(page, url)
    _demo_sign_in(page, "judge.demo")
    assert page.locator("h1.pe-title").first.inner_text() == "Everything in one account"
    links = _sidebar_links(page)
    for name in ("Judge hub", "Executive overview", "My store", "Admin console", "Audit log", "Judge demo",
                 "Regional brief", "Custom dataset lab", "Requirement coverage"):  # fmt: skip
        assert name in links, name
    assert len(links) == 25  # 10 persona pages + the other 15 existing pages (Home is first, above them)
    _no_exceptions(page)

    # Preview the store manager: that role's pages, scope and refusals, under the judge's own username.
    page.locator(".st-key-pe_hub_store_manager").get_by_role("button").click()
    _idle(page)
    page.locator(".pe-preview").wait_for(timeout=120_000)
    _idle(page)
    assert _sidebar_links(page) == ["My store", "Issue taxonomy"]
    assert "Store Manager" in page.locator(".pe-preview").inner_text()
    _no_exceptions(page)
    page.goto(url + "/users")  # reloading signs out (the session lives in the tab), and with it the preview
    page.get_by_text("Choose your role").first.wait_for(timeout=120_000)
    _idle(page)
    _demo_sign_in(page, "judge.demo", start=False)
    assert page.locator(".pe-preview").count() == 0  # all access again, on Home first
    assert page.get_by_role("button", name="Start the judge demo").count() == 1  # the judge's full Home
    page.locator("[data-testid='stSidebar']").get_by_text("Judge hub", exact=True).click()
    _idle(page)
    page.locator("h1.pe-title", has_text="Everything in one account").wait_for(timeout=120_000)

    # Back on all access, the audit log shows the preview.
    page.locator(".st-key-pe_hub_call_centre_supervisor").get_by_role("button").click()
    _idle(page)
    page.locator(".pe-preview").wait_for(timeout=120_000)
    page.get_by_role("button", name="Back to all access").click()
    _idle(page)
    page.locator("h1.pe-title", has_text="Everything in one account").wait_for(timeout=120_000)
    page.locator("[data-testid='stSidebar']").get_by_text("Audit log", exact=True).click()
    _idle(page)
    page.locator("h1.pe-title", has_text="Audit log").wait_for(timeout=60_000)
    pills = " ".join(page.get_by_role("button").all_inner_texts())
    assert "view_as" in pills


def _audit_pills(page) -> str:
    page.locator("[data-testid='stSidebar']").get_by_text("Audit log", exact=True).click()
    _idle(page)
    page.locator("h1.pe-title", has_text="Audit log").wait_for(timeout=60_000)
    return " ".join(page.get_by_role("button").all_inner_texts())


def test_two_people_at_once_reroute_workflow_end_to_end(browser, persona_app):
    """A function owner and an admin work at the same time in two browsers: request, decision, audit."""
    url, _ = persona_app
    fo_ctx, ad_ctx = browser.new_context(), browser.new_context()
    fo, ad = fo_ctx.new_page(), ad_ctx.new_page()
    for pg in (fo, ad):
        pg.set_default_timeout(120_000)
    try:
        _open_signin(fo, url)
        _open_signin(ad, url)
        _demo_sign_in(fo, "fo.store-ops")
        _demo_sign_in(ad, "admin.analyst")
        fo.get_by_role("button", name="Skip").click()
        _idle(fo)
        fo.get_by_role("textbox", name="Reason").fill("customer describes a payment failure, not this issue")
        fo.get_by_role("button", name="Request reroute").click()
        fo.get_by_text("Reroute requested").first.wait_for(timeout=60_000)
        _idle(fo)
        fo.locator("[data-testid='stSidebar']").get_by_text("Reroute requests", exact=True).click()
        _idle(fo)
        assert fo.get_by_text("You have not requested any reroutes").count() == 0  # the table holds the request

        ad.locator("[data-testid='stSidebar']").get_by_text("Reroute requests", exact=True).click()
        _idle(ad)
        ad.get_by_role("button", name="Save decision").click()  # default: approve the pending request
        ad.get_by_text("Request approved").first.wait_for(timeout=60_000)
        _idle(ad)
        pills = _audit_pills(ad)
        for event in ("reroute_request", "reroute_decision", "label_correction", "login_demo"):
            assert event in pills, event

        # The function owner's session is untouched by the admin's work.
        fo.locator("[data-testid='stSidebar']").get_by_text("My work queue", exact=True).click()
        _idle(fo)
        assert fo.locator("h1.pe-title").first.inner_text().endswith("work queue")
        assert fo.locator(".pe-state.denied, .pe-state.error").count() == 0
    finally:
        fo_ctx.close()
        ad_ctx.close()


def test_back_button_keeps_the_session_and_reload_signs_out(page, persona_app):
    url, _ = persona_app
    _open_signin(page, url)
    _demo_sign_in(page, "cc.supervisor")
    page.locator("[data-testid='stSidebar']").get_by_text("Duplicate groups", exact=True).click()
    _idle(page)
    page.locator("h1.pe-title", has_text="Duplicate").wait_for(timeout=60_000)
    page.go_back()
    _idle(page)
    page.locator("h1.pe-title").first.wait_for(timeout=60_000)
    assert page.get_by_text("Choose your role").count() == 0  # still signed in after Back
    assert _sidebar_links(page) == ["Call-centre desk", "Duplicate groups", "Issue taxonomy"]
    page.reload()
    page.get_by_text("Choose your role").first.wait_for(timeout=120_000)  # a reload starts a new session
    assert _sidebar_links(page) == []
