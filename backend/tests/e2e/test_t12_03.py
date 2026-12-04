"""T-12110, сценарий 3: собственная недоступность через отсутствие (FR-764, FR-765)."""
from datetime import date, timedelta

import pytest
from playwright.sync_api import expect

from tests.e2e import helpers_t12

pytestmark = pytest.mark.e2e


def test_t12_03_absence_marks_and_removes_unavailability(stand_admin, new_context):
    page = helpers_t12._session(new_context(), stand_admin)
    page.goto("/absences/new/")
    page.locator("#id_type").select_option("sick_leave")
    future = (date.today() + timedelta(days=1)).strftime("%d.%m.%Y")
    page.locator("input[name=start_date]").fill(future)
    page.locator("input[name=end_date]").fill(future)
    page.locator("form[data-form=absence] button[type=submit]").click()
    expect(page).to_have_url(lambda url: "/absences/" in url and "/new/" not in url)
    expect(page.locator("dl")).to_contain_text("Согласовано")
    page.locator("form[action$='/cancel/'] button[type=submit]").click()
    expect(page.locator("dl")).to_contain_text("Отменено")
