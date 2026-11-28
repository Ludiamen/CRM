"""Срез 016: встреча и планёрка (T-16039)."""
import secrets

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e


def test_t16_create_event_and_meeting(admin_page):
    page = admin_page
    title = f"Встреча {secrets.token_hex(3)}"
    page.goto("/meetings/events/new/")
    expect(page.locator("[data-event-form]")).to_be_visible()
    page.select_option("select[name=kind]", "user")
    page.fill("input[name=title]", title)
    page.fill("input[name=date]", "2030-12-01")
    page.fill("input[name=start_time]", "10:00")
    page.fill("input[name=end_time]", "11:00")
    page.click("button[type=submit]")
    expect(page.locator("h1.page-title")).to_have_text(title)
    expect(page.locator("[data-event-card]")).to_be_visible()

    page.click("text=Сделать планёркой")
    expect(page.locator("[data-agenda]")).to_be_visible()
    page.fill("[data-agenda-form] input[name=title]", "Первый вопрос")
    page.click("[data-agenda-form] button[type=submit]")
    expect(page.locator("[data-agenda]")).to_contain_text("Первый вопрос")

    page.fill("[data-protocol-form] textarea[name=text]", "Решение по вопросу")
    page.check("[data-protocol-form] input[name=outside]")
    page.click("[data-protocol-form] button[type=submit]")
    expect(page.locator("[data-protocol]")).to_contain_text("Решение по вопросу")
