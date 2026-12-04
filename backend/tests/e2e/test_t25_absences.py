"""Срез 025: отсутствия в браузере (SPEC-025, FR-1044/1052, NFR-798)."""
from datetime import date, timedelta

import pytest
from playwright.sync_api import expect

from tests.e2e import helpers_t12

pytestmark = pytest.mark.e2e


def _open(page):
    page.goto("/absences/")
    expect(page.locator("h1")).to_contain_text("Отсутствия")


def test_t25_create_and_cancel_sick_absence(stand_admin, new_context):
    page = helpers_t12._session(new_context(), stand_admin)
    page.goto("/absences/new/")
    page.locator("#id_type").select_option("sick_leave")
    day = (date.today() + timedelta(days=1)).strftime("%d.%m.%Y")
    page.locator("input[name=start_date]").fill(day)
    page.locator("input[name=end_date]").fill(day)
    page.locator("form[data-form=absence] button[type=submit]").click()
    expect(page.locator("dl")).to_contain_text("согласовано")
    page.locator("form[action$='/cancel/'] button[type=submit]").click()
    expect(page.locator("dl")).to_contain_text("отменено")


def test_t25_filter_and_csv(stand_admin, new_context):
    page = helpers_t12._session(new_context(), stand_admin)
    _open(page)
    expect(page.locator("form[data-form=absence-filter]")).to_be_visible()
    response = page.request.get("/absences/export.csv")
    assert response.ok and "text/csv" in response.headers.get("content-type", "")


def test_t25_360_no_horizontal_scroll(stand_admin, new_context):
    page = helpers_t12._session(new_context(), stand_admin)
    page.set_viewport_size({"width": 360, "height": 800})
    _open(page)
    width = page.evaluate("document.documentElement.scrollWidth")
    assert width <= 360
