"""Срез 044: календарь выбора даты периода в отчётах по эффективности."""
from pathlib import Path

import pytest

from tests import support

pytestmark = pytest.mark.django_db

BACKEND = Path(__file__).resolve().parents[1]


def _report(client, **params):
    response = client.get("/tasks/reports/", params)
    assert response.status_code == 200
    return response.content.decode("utf-8")


def test_report_date_uses_portal_calendar_and_keeps_period_range():
    user = support.make_with_permissions("tasks.use", full_name="Отчётный Календарь")
    client = support.logged_in(user)
    html = _report(client, period="week", date="11.03.2026")
    assert 'data-datefield' in html
    assert 'data-datefield-range="period"' in html
    assert 'id="id_report_date"' in html
    assert 'name="date" value="11.03.2026"' in html
    assert 'data-datefield-open' in html
    assert 'aria-controls="id_report_date-picker"' in html
    assert 'hx-get="/ui/date-picker/?month=2026-03"' in html
    assert 'id="id_report_date-picker"' in html
    assert 'data-datefield-picker' in html
    assert 'data-report-period="week"' in html
    assert "09.03.2026" in html and "15.03.2026" in html

    month = _report(client, period="month", date="11.03.2026")
    assert 'data-report-period="month"' in month
    assert 'hx-get="/ui/date-picker/?month=2026-03"' in month
    assert "01.03.2026" in month and "31.03.2026" in month


def test_datefield_script_marks_week_and_month_ranges():
    source = (BACKEND / "static" / "js" / "datefield.js").read_text(encoding="utf-8")
    assert "data-datefield-range" in source
    assert "date-day-range" in source and "date-day-range-start" in source
    assert "kind === 'week'" in source and "kind === 'month'" in source
    assert "form.querySelectorAll('[data-datefield-range]')" in source
    assert "eval(" not in source and "new Function" not in source


def test_report_range_styles_use_theme_tokens():
    css = (BACKEND / "static" / "theme" / "portal.css").read_text(encoding="utf-8")
    assert ".datefield[data-datefield-range] .date-day[aria-pressed=\"true\"]" in css
    assert ".datefield[data-datefield-range] .date-day.date-day-range-start" in css
