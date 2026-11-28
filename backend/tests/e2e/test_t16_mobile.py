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


def test_t16_mobile_card_and_meeting(admin_page):
    import secrets

    page = admin_page
    page.set_viewport_size({"width": 360, "height": 640})
    title = f"Мобильная {secrets.token_hex(3)}"
    page.goto("/meetings/events/new/")
    page.select_option("select[name=kind]", "user")
    page.fill("input[name=title]", title)
    page.fill("input[name=date]", "2030-12-02")
    page.fill("input[name=start_time]", "10:00")
    page.fill("input[name=end_time]", "11:00")
    page.click("button[type=submit]")
    expect(page.locator("[data-event-card]")).to_be_visible()
    assert page.evaluate("() => document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    page.click("text=Сделать планёркой")
    expect(page.get_by_role("heading", name="Повестка")).to_be_visible()
    assert page.evaluate("() => document.documentElement.scrollWidth <= document.documentElement.clientWidth")


def test_t16_mobile_keyboard_focus_is_visible(admin_page):
    page = admin_page
    page.set_viewport_size({"width": 360, "height": 640})
    page.goto("/meetings/events/new/")
    page.keyboard.press("Tab")
    focused = page.evaluate("() => document.activeElement && document.activeElement.tagName")
    assert focused not in (None, "BODY")
    outline = page.evaluate("() => getComputedStyle(document.activeElement).outlineStyle")
    assert outline != "none"
