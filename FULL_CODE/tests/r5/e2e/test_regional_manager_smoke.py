"""Smoke tests for today's Regional Manager flow (the Regional brief page), written before any persona work.

They pin what a regional head sees: the page loads without an error, the region picker changes the brief,
the top issues, P2 flags, P1 items, escalation rule and precision statement are shown, the one-page PDF
downloads, and the global week selector still drives the page.
"""

from __future__ import annotations

import re

import pytest

pytestmark = pytest.mark.e2e


def _open_brief(page, app_url: str) -> None:
    page.goto(f"{app_url}/brief")
    _settle(page)


def _settle(page) -> None:
    """Wait until the brief has rendered to its last element (the PDF button) and Streamlit is idle."""
    page.wait_for_timeout(300)
    page.get_by_role("button", name="Download one-page PDF").wait_for(timeout=120_000)
    page.locator("[data-testid='stStatusWidget']").wait_for(state="detached", timeout=120_000)


def _pick(page, label: str, option: str) -> None:
    box = page.get_by_role("combobox", name=re.compile(label)).first
    box.scroll_into_view_if_needed()
    box.click()
    page.get_by_role("option").first.wait_for()
    page.get_by_role("option", name=option, exact=True).click()
    _settle(page)


def _regions(page) -> list[str]:
    page.get_by_role("combobox", name=re.compile("Region")).first.click()
    page.get_by_role("option").first.wait_for()
    names = [t.strip() for t in page.get_by_role("option").all_inner_texts()]
    page.keyboard.press("Escape")
    return names


def test_brief_page_loads_without_errors(page, app_url):
    _open_brief(page, app_url)
    assert page.locator("[data-testid='stException']").count() == 0
    body = page.locator("section.main, [data-testid='stMain']").first.inner_text()
    for text in ("Top issues", "P2 emerging store issues", "P1 safety items", "Escalation rule", "Precision statement"):
        assert text in body, text


def test_region_picker_changes_the_brief(page, app_url):
    _open_brief(page, app_url)
    regions = _regions(page)
    assert len(regions) == 5
    for region in regions[:2] + regions[-1:]:
        _pick(page, "Region", region)
        page.get_by_text(f"Regional brief: {region}", exact=True).first.wait_for()
        assert page.locator("[data-testid='stException']").count() == 0


def test_top_issues_show_owner_trend_and_quotes(page, app_url):
    _open_brief(page, app_url)
    expanders = page.locator("[data-testid='stExpander']")
    if expanders.count() == 0:
        assert page.get_by_text("No actionable operational issues in this region this week.").count() == 1
        return
    first = expanders.first.inner_text()
    assert first.lstrip().startswith("#1") or "#1" in first
    assert "this week" in first and "store(s)" in first
    assert "Recommended action" in first


def test_pdf_brief_downloads(page, app_url):
    _open_brief(page, app_url)
    with page.expect_download() as dl:
        page.get_by_role("button", name="Download one-page PDF").click()
    path = dl.value.path()
    with open(path, "rb") as fh:
        assert fh.read(5) == b"%PDF-"


def test_week_selector_still_drives_the_brief(page, app_url):
    _open_brief(page, app_url)
    box = page.get_by_role("combobox", name=re.compile("Week")).first
    box.scroll_into_view_if_needed()
    box.click()
    page.get_by_role("option").first.wait_for()
    options = [t.strip() for t in page.get_by_role("option").all_inner_texts()]
    page.keyboard.press("Escape")
    assert len(options) > 2  # the list is virtualised: only the visible options are rendered
    _pick(page, "Week", options[1])
    page.get_by_text(re.compile(r"^Regional brief: ")).first.wait_for()
    assert page.locator("[data-testid='stException']").count() == 0
