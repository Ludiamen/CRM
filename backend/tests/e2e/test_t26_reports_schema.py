"""Срез 026, этап 7: схема и рабочие отчёты в браузере (SPEC-026, FR-1054…FR-1071)."""
import re
import uuid
from datetime import date, timedelta
from urllib.parse import urlencode

import pytest
from playwright.sync_api import expect

from tests.e2e import helpers, helpers_org, helpers_t12

pytestmark = pytest.mark.e2e


def _last_week():
    today = date.today()
    return today - timedelta(days=today.weekday() + 7)


def test_t26_schema_find_me_and_search(admin_page):
    page = admin_page
    unit_id = helpers_org.create_unit(page, f"Схема {uuid.uuid4().hex[:8]}")
    page.goto("/structure/schema/")
    expect(page.locator("[data-schema-canvas]")).to_be_visible()
    page.locator("[data-schema-action=zoom-in]").click()
    page.locator("[data-schema-search]").fill("Схема")
    expect(page.locator("[data-schema-status]")).to_contain_text("Совпадения")
    page.locator("[data-schema-action=find-me]").click()
    expect(page.locator("[data-schema-status]")).to_be_visible()
    page.set_viewport_size({"width": 360, "height": 800})
    assert page.evaluate("document.documentElement.scrollWidth") <= 360


def test_t26_schema_search_makes_no_network_requests(admin_page):
    page = admin_page
    page.goto("/structure/schema/")
    requests = []
    page.on("request", lambda request: requests.append(request.url))
    page.locator("[data-schema-search]").fill("ИТ")
    expect(page.locator("[data-schema-status]")).to_contain_text("Совпадения")
    assert not [url for url in requests if "/structure/schema/" in url and "search" in url]


def test_t26_report_submit_confirm_reopen(employee, admin_page):
    tag = uuid.uuid4().hex[:6]
    author = employee(full_name=f"Отчётный {tag}")
    head = employee(full_name=f"Руководитель {tag}")
    unit_id = helpers_org.create_unit(admin_page, f"Отчёты {uuid.uuid4().hex[:8]}")
    helpers_org.add_members(admin_page, unit_id, [author.id, head.id], q=tag)
    helpers_org.set_marks(admin_page, unit_id, "heads", [head.id])
    week = _last_week().strftime("%d.%m.%Y")
    author.page.goto(f"/reports/new/?{urlencode({'week': week})}")
    author.page.locator("#id_text").fill("Сделано за неделю")
    author.page.locator("form[data-form=report-form] button[type=submit]").click()
    author.page.wait_for_url(re.compile(r"/reports/\d+/$"))
    expect(author.page.locator("h1")).to_contain_text(f"Отчётный {tag}")

    report_url = author.page.url
    head.page.goto("/reports/")
    head.page.locator("a", has_text=f"Отчётный {tag}").first.click()
    head.page.locator("#id_rating").select_option("positive")
    head.page.locator("form[data-form=report-confirm] button[type=submit]").click()
    expect(head.page.locator("dl")).to_contain_text("подтверждён")
    head.page.locator("form[action$='/reopen/'] button[type=submit]").click()
    expect(head.page.locator("dl")).to_contain_text("сдан")
    author.page.goto(report_url)
    expect(author.page.locator("h1")).to_contain_text(f"Отчётный {tag}")


def test_t26_reports_360_no_horizontal_scroll(employee):
    person = employee(full_name="Мобильный Отчёт")
    person.page.set_viewport_size({"width": 360, "height": 800})
    person.page.goto("/reports/")
    assert person.page.evaluate("document.documentElement.scrollWidth") <= 360
