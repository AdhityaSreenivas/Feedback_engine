"""Browser tests for the redesigned sign-in page (DESIGN.md "Sign-in redesign"): the six roles as one radio-card
group, each role landing on its own dashboard, the chosen role never deciding access, keyboard use, inline
validation, lock-out, the signed-out notice, mobile and desktop, reduced motion and an axe scan.
"""

from __future__ import annotations

import pytest

from .test_personas_e2e import LANDED, ROLE_OF, _choose_role, _home, _idle, _open_signin, _to_start

pytestmark = pytest.mark.e2e

# role card -> (a demo account of that role, the title it lands on (None: the store's name), its landing page)
LANDINGS = {
    "Executive (VP Retail)": ("vp.retail", "All five regions this week", "Executive overview"),
    "Regional Manager": ("rm.", "Regional brief: ", "Regional brief"),
    "Store Manager": ("sm.", None, "My store"),
    "Function Owner": ("fo.store-ops", "Store Ops work queue", "My work queue"),
    "Call-Centre Supervisor": ("cc.supervisor", "Call-centre desk", "Call-centre desk"),
    "Admin / Data Analyst": ("admin.analyst", "Admin console", "Admin console"),
}


def _landed(page) -> str:
    """Sign-in opened Home; go on to the role's start page and return its title."""
    _on_home(page)
    _to_start(page)
    return page.locator(LANDED).first.inner_text()


def _on_home(page) -> None:
    _home(page)
    assert page.url.rstrip("/").count("/") == 2, page.url  # the app's root: Home
    assert page.locator(".vs-hero .fe-stage").count() == 1


def _password_sign_in(page, username: str, password: str) -> None:
    page.get_by_role("textbox", name="Username").fill(username)
    page.get_by_role("textbox", name="Password").fill(password)
    page.get_by_test_id("stBaseButton-primaryFormSubmit").click()


@pytest.mark.parametrize("role", list(LANDINGS))
def test_each_role_signs_in_from_its_card_and_lands_on_its_dashboard(page, persona_app, role):
    url, _ = persona_app
    _open_signin(page, url)
    _choose_role(page, role)
    rows = page.locator("[class*='st-key-pe_lg_row_']")
    assert rows.count() >= 1 and page.get_by_text("Demo data only").count() == 1
    prefix, title, landing = LANDINGS[role]
    rows.filter(has_text=prefix).first.get_by_role("button", name="Sign in").click()
    got = _landed(page)
    if title:
        assert got.startswith(title), got
    assert page.url.rstrip("/").endswith(("", landing.lower().replace(" ", "_").replace("-", "_")))
    links = page.locator("[data-testid='stSidebar'] [data-testid='stPageLink']").all_inner_texts()
    assert landing in [t.strip() for t in links]
    assert page.locator("[data-testid='stSidebar']").is_visible()  # the app shell comes back once signed in
    assert page.locator(".pe-state.info", has_text="You chose").count() == 0  # chosen card matched the account


def test_judge_bar_signs_in_to_the_judge_hub(page, persona_app):
    url, _ = persona_app
    _open_signin(page, url)
    assert page.get_by_role("button", name="Sign in as the judge").count() == 1
    page.get_by_role("button", name="Sign in as the judge").click()
    assert _landed(page) == "Everything in one account"


def test_the_account_not_the_card_decides_the_dashboard(page, persona_app):
    url, password = persona_app
    _open_signin(page, url)
    _choose_role(page, "Store Manager")
    _password_sign_in(page, "fo.hr", password)
    _on_home(page)
    note = page.locator(".pe-state.info", has_text="You chose").inner_text()  # said once, on Home
    assert "Store Manager" in note and "Function Owner" in note
    _to_start(page)
    assert page.locator(LANDED).first.inner_text() == "HR work queue"  # the account's role wins
    assert page.locator("[data-testid='stSidebar'] [data-testid='stPageLink']", has_text="My store").count() == 0


def test_function_owner_shows_five_functions_with_hr_restricted(page, persona_app):
    url, _ = persona_app
    _open_signin(page, url)
    _choose_role(page, "Function Owner")
    chips = page.locator(".pe-lg-chip").all_inner_texts()
    assert len(chips) == 5 and [c for c in chips if "privacy-restricted" in c] == ["HR · privacy-restricted"]


def test_role_cards_are_a_keyboard_radio_group(page, persona_app):
    url, _ = persona_app
    _open_signin(page, url)
    group = page.get_by_role("radiogroup", name="Choose your role")
    assert group.get_by_role("radio").count() == 6
    group.get_by_role("radio").first.focus()
    page.keyboard.press("Space")
    _idle(page)
    page.get_by_text("Signing in as Executive (VP Retail)").wait_for()
    page.keyboard.press("ArrowDown")
    _idle(page)
    page.get_by_text("Signing in as Regional Manager").wait_for()
    checked = [r.is_checked() for r in group.get_by_role("radio").all()]
    assert checked.count(True) == 1 and checked[1]
    # the selected card is marked by more than colour: a check icon drawn only on the checked card
    marks = page.evaluate(
        """() => [...document.querySelectorAll('[role=radiogroup] > div')].map(
             d => getComputedStyle(d, '::after').opacity)"""
    )
    assert marks.count("1") == 1


def test_inline_validation_lockout_and_signed_out_notice(page, persona_app):
    url, password = persona_app
    _open_signin(page, url)
    assert page.get_by_text("You are signed out.").count() == 0  # never on a first load
    page.get_by_test_id("stBaseButton-primaryFormSubmit").click()
    _idle(page)
    assert page.locator(".pe-lg-err").all_inner_texts() == ["Enter your username.", "Enter your password."]
    for _ in range(6):  # five failures lock the username for 60 s; the sixth try reports it
        _password_sign_in(page, "nobody.here", "wrong password here")
        _idle(page)
    assert "Try again in" in page.locator(".st-key-pe_lg_error").inner_text()
    _password_sign_in(page, "vp.retail", password)
    assert _landed(page).startswith("All five regions")
    page.get_by_role("button", name="Sign out").click()
    _idle(page)
    page.get_by_text("You are signed out.").wait_for(timeout=60_000)
    assert not page.locator("[data-testid='stSidebar']").is_visible()
    page.reload()
    page.get_by_text("Choose your role").first.wait_for(timeout=120_000)
    _idle(page)
    assert page.get_by_text("You are signed out.").count() == 0  # shown once, right after the sign-out


def test_login_alias_and_a_deep_link_still_opens_home_first(page, persona_app):
    url, _ = persona_app
    _open_signin(page, url, "/login")
    assert page.get_by_role("radiogroup", name="Choose your role").count() == 1
    _open_signin(page, url, "/audit")
    _choose_role(page, ROLE_OF["admin."])
    page.locator("[class*='st-key-pe_lg_row_']").first.get_by_role("button", name="Sign in").click()
    _on_home(page)  # every sign-in opens Home first, whatever address was typed


@pytest.mark.parametrize("viewport", [(1440, 900), (390, 844)], ids=["desktop", "mobile"])
@pytest.mark.parametrize("motion", ["no-preference", "reduce"])
def test_signin_layout_axe_and_motion(browser, persona_app, viewport, motion):
    from axe_playwright_python.sync_playwright import Axe

    url, _ = persona_app
    ctx = browser.new_context(viewport={"width": viewport[0], "height": viewport[1]}, reduced_motion=motion)
    page = ctx.new_page()
    page.set_default_timeout(60_000)
    try:
        _open_signin(page, url)
        _choose_role(page, "Function Owner")
        page.wait_for_timeout(600)
        bad = [
            (v["id"], [n["target"] for n in v["nodes"]][:3])
            for v in Axe().run(page).response["violations"]
            if v["impact"] in ("serious", "critical")
        ]
        assert bad == [], bad
        overflow = page.evaluate("document.querySelector('[data-testid=stMain]').scrollWidth - window.innerWidth")
        assert overflow <= 1, f"wider than the screen by {overflow}px"
        cols = page.evaluate(
            "getComputedStyle(document.querySelector('[role=radiogroup]')).gridTemplateColumns.split(' ').length"
        )
        assert cols == (2 if viewport[0] > 520 else 1)
        anim = page.evaluate("getComputedStyle(document.querySelector('.pe-lg-head')).animationName")
        assert anim == ("none" if motion == "reduce" else "pe-lg-in")
        # demo rows keep the account and its button on one line, also on a phone
        row = page.locator("[class*='st-key-pe_lg_row_']").first
        btn = row.get_by_role("button").bounding_box()
        txt = row.locator(".pe-lg-acct").bounding_box()
        assert btn["y"] < txt["y"] + txt["height"]
    finally:
        ctx.close()


def test_caps_lock_hint_and_show_password(page, persona_app):
    url, _ = persona_app
    _open_signin(page, url)
    pw = page.get_by_role("textbox", name="Password")
    pw.fill("secret")
    pw.focus()
    key = "document.activeElement.dispatchEvent(new KeyboardEvent('keydown', {key: '%s', bubbles: true%s}))"
    page.evaluate(key % ("A", ", modifierCapsLock: true"))
    page.wait_for_timeout(300)
    assert "on" in page.locator(".pe-caps").get_attribute("class").split()
    page.evaluate(key % ("a", ""))
    page.wait_for_timeout(300)
    assert "on" not in page.locator(".pe-caps").get_attribute("class").split()
    assert pw.get_attribute("type") == "password"
    page.locator(".st-key-pe_lg_formbox [data-testid='stTextInputRootElement'] button").last.click()
    assert pw.get_attribute("type") == "text"  # show password


# ------------------------------------------------------------------------------------------------ Home first
HOME_ACCOUNTS = ["judge.demo", "vp.retail", "rm.", "sm.", "fo.hr", "cc.supervisor", "admin.analyst"]


def _home_kpi(page, label: str) -> int:
    """The value of the Home metric card whose label is ``label``."""
    val = page.evaluate(
        """(label) => { for (const l of document.querySelectorAll('.vs-kpi-label')) {
             if (l.innerText.trim().toLowerCase() === label.toLowerCase()) {
               return l.parentElement.querySelector('.vs-kpi-value').innerText; } } return null; }""",
        label,
    )
    assert val is not None, label
    return int(val.replace(",", ""))


@pytest.mark.parametrize("username", HOME_ACCOUNTS)
def test_every_sign_in_opens_the_animated_home_and_its_buttons_stay_in_the_role(page, persona_app, username):
    from .test_personas_e2e import _demo_sign_in, _sidebar_links

    url, _ = persona_app
    _open_signin(page, url)
    _demo_sign_in(page, username, start=False)
    assert page.locator(".vs-hero .fe-stage").count() == 1  # the Home hero animation
    links = page.locator("[data-testid='stSidebar'] [data-testid='stPageLink']").all_inner_texts()
    assert links[0].strip() == "Home"
    allowed = set(_sidebar_links(page))
    if username == "judge.demo":
        assert page.get_by_role("button", name="Start the judge demo").count() == 1  # the full Home
        return
    assert page.get_by_role("button", name="Start the judge demo").count() == 0
    buttons = [b.strip() for b in page.locator("[class*='st-key-pe_home_go_'] button").all_inner_texts()]
    assert buttons, "Home offers the role's own pages"
    for b in buttons[1:]:
        assert b in allowed, b  # every Home button leads to a page the role may open
    assert page.locator("[class*='st-key-cap-']").count() == 0  # no buttons to pages outside the role
    from axe_playwright_python.sync_playwright import Axe

    bad = [v["id"] for v in Axe().run(page).response["violations"] if v["impact"] in ("serious", "critical")]
    assert bad == [], bad


def test_home_numbers_follow_the_scope(page, persona_app):
    from .test_personas_e2e import _demo_sign_in

    url, _ = persona_app
    seen = {}
    for username in ("vp.retail", "rm.", "sm.", "cc.supervisor"):
        _open_signin(page, url)
        _demo_sign_in(page, username, start=False)
        seen[username] = _home_kpi(page, "Records")
        page.get_by_role("button", name="Sign out").click()
        _idle(page)
    assert seen["vp.retail"] > seen["rm."] > seen["sm."]  # chain > region > store
    assert 0 < seen["cc.supervisor"] < seen["vp.retail"]  # call-centre tickets only


def test_home_for_hr_shows_counts_but_no_feedback_text(page, persona_app):
    from .test_personas_e2e import _demo_sign_in

    url, _ = persona_app
    _open_signin(page, url)
    _demo_sign_in(page, "fo.hr", start=False)
    assert page.locator(".vs-quote, .pe-quote, [data-testid='stDataFrame']").count() == 0
    text = page.locator("[data-testid='stMain']").inner_text()
    assert "Function: HR" in text and "Illustration" in text


@pytest.mark.parametrize("viewport", [(1440, 790), (1470, 846), (1280, 800)], ids=lambda v: f"{v[0]}x{v[1]}")
def test_signin_fits_a_laptop_screen_without_scrolling_and_is_centred(browser, persona_app, viewport):
    """MacBook browser windows (screen minus menu bar and browser toolbar): the page, centred, needs no scroll,
    also with the role that shows the most demo accounts (Function Owner, five)."""
    url, _ = persona_app
    ctx = browser.new_context(viewport={"width": viewport[0], "height": viewport[1]})
    page = ctx.new_page()
    try:
        _open_signin(page, url)
        measure = """(() => { const m = document.querySelector('[data-testid=stMain]');
          const c = document.querySelector('.st-key-pe_lg_card').getBoundingClientRect();
          return [m.scrollHeight - m.clientHeight, c.top, window.innerHeight - c.bottom]; })()"""
        for role in (None, "Function Owner", "Store Manager"):
            if role:
                _choose_role(page, role)
            over, top, bottom = page.evaluate(measure)
            assert over <= 1, f"{role or 'no role'}: page scrolls by {over}px at {viewport}"
            assert top >= 0 and bottom >= 0, f"{role or 'no role'}: card cut off at {viewport}"
            if role is None:
                assert abs(top - bottom) <= 24, f"card not centred vertically: {top}px above, {bottom}px below"
    finally:
        ctx.close()
