"""Срез 016: страницы встреч на 360 px (T-16038)."""
import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e


def test_t16_mobile_grid_and_form(admin_page):
    page = admin_page
    page.set_viewport_size({"width": 360, "height": 640})
    for path in ("/meetings/", "/meetings/events/new/", "/meetings/invitations/"):
        page.goto(path)
        assert page.evaluate("() => document.documentElement.scrollWidth <= document.documentElement.clientWidth"), (
            f"на 360 px горизонтальная прокрутка: {path}"
        )
    page.goto("/meetings/events/new/")
    expect(page.locator("[data-event-form]")).to_be_visible()
    labels = page.locator("form[data-event-form] label")
    assert labels.count() >= 5
    page.keyboard.press("Tab")
    assert page.evaluate("() => Boolean(document.activeElement && document.activeElement.tagName)")
