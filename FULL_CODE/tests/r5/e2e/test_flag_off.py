"""With ``ENABLE_PERSONAS`` off the dashboard is the one that shipped: no sign-in, the full grouped navigation."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.e2e


def test_flag_off_has_no_sign_in_and_the_full_navigation(page, app_url):
    page.goto(app_url + "/")
    page.get_by_text("Start the judge demo").first.wait_for(timeout=120_000)
    assert page.get_by_text("Sign in to Feedback Engine").count() == 0
    assert page.locator(".pe-user, .pe-rolecard").count() == 0
    links = page.locator("[data-testid='stSidebarNav'] [data-testid='stSidebarNavLink']").all_inner_texts()
    assert len(links) == 16 and links[0].strip().endswith("Home")


def test_flag_off_persona_addresses_do_not_exist(page, app_url):
    page.goto(app_url + "/users")
    page.wait_for_timeout(4000)
    assert page.get_by_text("Users and roles").count() == 0
    assert page.locator(".pe-state").count() == 0
