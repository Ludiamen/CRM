"""Срез 039: канбан заявок, правило смены статуса и робот стадии в браузере.

Минимальный проход по T-39022/FR-1264: доска заявок, страница роботов и журнал,
форма правила со сменой статуса, 360 px. Стенд между тестами не сбрасывается;
имена уникальны.
"""
from uuid import uuid4

from playwright.sync_api import expect



def _name(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:6]}"


def test_board_robot_and_status_rule(admin_page):
    page = admin_page
    page.goto("/tickets/board/")
    expect(page.locator("[data-ticket-board]")).to_be_visible()

    name = _name("Робот")
    page.goto("/automation/robots/new/")
    page.fill('input[name="name"]', name)
    page.select_option('select[name="stage"]', "waiting")
    page.fill('input[name="priority"]', "100")
    page.fill('input[name="actions-0-order"]', "1")
    page.select_option('select[name="actions-0-kind"]', "comment")
    page.fill('textarea[name="actions-0-params_text"]', '{"text": "вошла в стадию"}')
    page.fill('input[name="actions-0-delay_seconds"]', "0")
    with page.expect_navigation():
        page.click('form.automation-form button[type="submit"]')
    expect(page).to_have_url("/automation/robots/")
    expect(page.locator("body")).to_contain_text(name)

    row = page.locator("tr", has_text=name)
    with page.expect_navigation():
        row.locator("button", has_text="Включить").click()
    expect(page.locator("tr", has_text=name)).to_contain_text("включено")

    page.goto("/automation/robots/runs/")
    expect(page.locator("h1")).to_contain_text("Журнал роботов")

    rule_name = _name("Статус")
    page.goto("/automation/new/")
    page.fill('input[name="name"]', rule_name)
    page.select_option('select[name="subject_type"]', "task")
    page.select_option('select[name="scope"]', "global")
    page.select_option('select[name="trigger"]', "task_status_changed")
    page.fill('input[name="priority"]', "100")
    page.fill('textarea[name="conditions_text"]', '[{"field": "status", "op": "=", "value": "waiting"}]')
    page.fill('input[name="actions-0-order"]', "1")
    page.select_option('select[name="actions-0-kind"]', "comment")
    page.fill('textarea[name="actions-0-params_text"]', '{"text": "правило сработало"}')
    page.fill('input[name="actions-0-delay_seconds"]', "0")
    with page.expect_navigation():
        page.click('form.automation-form button[type="submit"]')
    expect(page.locator("body")).to_contain_text(rule_name)


def test_robot_pages_have_no_horizontal_scroll_at_360(admin_page):
    page = admin_page
    page.set_viewport_size({"width": 360, "height": 640})
    for url in ("/automation/robots/", "/automation/robots/new/", "/automation/robots/runs/"):
        page.goto(url)
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), url