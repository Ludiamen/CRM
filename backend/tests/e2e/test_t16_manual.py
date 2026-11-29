"""Срез 016: ручной чек-лист через браузер (T-16045) — экраны для осмотра."""
import secrets
from pathlib import Path

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e
OUT = Path("/home/gpgr/Документы/CRM/crm-work/slice016/manual/screens")


def _shot(page, name):
    OUT.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(OUT / f"{name}.png"), full_page=True)


def test_t16_manual_checklist(admin_page):
    page = admin_page
    title = f"Ручной проход {secrets.token_hex(3)}"
    page.goto("/meetings/")
    _shot(page, "01-grid")
    page.goto("/meetings/events/new/")
    page.select_option("select[name=kind]", "user")
    page.fill("input[name=title]", title)
    page.fill("input[name=date]", "10.12.2030")
    page.fill("input[name=start_time]", "10:00")
    page.fill("input[name=end_time]", "11:00")
    page.select_option("select[name=recurrence]", "weekly")
    page.locator("input[name=recurrence_until]").first.fill("10.02.2031")
    _shot(page, "02-form-series")
    page.click("button[type=submit]")
    expect(page.locator("h1.page-title")).to_have_text(title)
    expect(page.get_by_text("всем вхождениям")).to_be_visible()
    _shot(page, "03-card-series")
    page.click("text=Сделать планёркой")
    expect(page.get_by_role("heading", name="Повестка")).to_be_visible()
    page.fill("[data-agenda-form] input[name=title]", "Первый вопрос")
    page.click("[data-agenda-form] button[type=submit]")
    expect(page.locator("[data-agenda]")).to_contain_text("Первый вопрос")
    _shot(page, "04-meeting-agenda")
    page.fill("[data-protocol-form] textarea[name=text]", "Решение")
    page.click("[data-protocol-form] button[type=submit]")
    expect(page.locator("[data-protocol]")).to_contain_text("Решение")
    _shot(page, "05-meeting-protocol")
    page.click("text=Начать собрание")
    expect(page.get_by_text("Идёт")).to_be_visible()
    page.click("text=Завершить собрание")
    expect(page.get_by_text("Завершена")).to_be_visible()
    _shot(page, "06-meeting-finished")
    page.set_viewport_size({"width": 360, "height": 640})
    page.goto("/meetings/")
    assert page.evaluate("() => document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    _shot(page, "07-mobile-grid")
