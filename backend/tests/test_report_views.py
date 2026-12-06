"""Срез 026, этап 4: страницы отчётов, права и настройки (SPEC-026, FR-1065…FR-1071)."""
import uuid
from datetime import date, datetime, timedelta

import pytest
from django.utils import timezone

from apps.core.models import AuditEvent
from apps.org.models import Membership, WorkReport, WorkReportSettings
from apps.org.services import reports
from tests import support, support_org

pytestmark = pytest.mark.django_db

MOSCOW = timezone.get_default_timezone()
START = date(2026, 11, 23)
NOW = datetime(2026, 11, 30, 10, 0, tzinfo=MOSCOW)


def _org():
    tree = support_org.make_tree({f"Отдел {uuid.uuid4().hex[:6]}": {}})
    unit = next(iter(tree.values()))
    employee = support.make_with_permissions("staff.view")
    head = support.make_with_permissions("staff.view", full_name="Руководитель")
    support_org.make_member(employee, unit)
    support_org.make_member(head, unit, mark="head")
    return employee, head, unit


def _login(client, user):
    support.login(client, user)
    return client


def _report(author, *, week=START, text="Текст"):
    return reports.create(author, week_start=week, text=text, now=NOW)


def test_list_and_card_visibility():
    employee, head, _unit = _org()
    row = _report(employee)
    client = _login(support.make_client(), employee)
    response = client.get("/reports/?week=23.11.2026")
    assert response.status_code == 200
    assert f"/reports/{row.pk}/".encode() in response.content
    assert client.get(f"/reports/{row.pk}/").status_code == 200

    head_client = _login(support.make_client(), head)
    assert head_client.get(f"/reports/{row.pk}/").status_code == 200
    stranger = support.make_with_permissions("staff.view")
    stranger_client = _login(support.make_client(), stranger)
    assert stranger_client.get(f"/reports/{row.pk}/").status_code == 404
    assert f"/reports/{row.pk}/".encode() not in stranger_client.get("/reports/?week=23.11.2026").content


def test_form_create_edit_and_late_flag():
    employee, _head, _unit = _org()
    client = _login(support.make_client(), employee)
    response = client.post("/reports/new/", {"week": "23.11.2026", "text": "Сделано", "plans": "Планы"})
    assert response.status_code == 302
    row = WorkReport.objects.get(author=employee, week_start=START)
    assert row.text == "Сделано"
    response = client.post(f"/reports/{row.pk}/edit/", {"version": row.version, "text": "Исправлено", "plans": ""})
    assert response.status_code == 302
    row.refresh_from_db()
    assert row.text == "Исправлено" and row.version == 2


def test_confirm_and_reopen_flow():
    employee, head, _unit = _org()
    row = _report(employee)
    head_client = _login(support.make_client(), head)
    response = head_client.post(f"/reports/{row.pk}/confirm/",
                                {"version": row.version, "rating": "positive", "comment": "Хорошо"})
    assert response.status_code == 302
    row.refresh_from_db()
    assert row.state == "confirmed" and row.rating == "positive"
    employee_client = _login(support.make_client(), employee)
    assert "положительная".encode() in employee_client.get(f"/reports/{row.pk}/").content
    response = head_client.post(f"/reports/{row.pk}/reopen/", {"version": row.version})
    assert response.status_code == 302
    row.refresh_from_db()
    assert row.state == "submitted" and row.comment == ""


def test_missing_only_latest_week():
    employee, head, unit = _org()
    silent = support.make_with_permissions("staff.view", full_name="Молчащий")
    support_org.make_member(silent, unit)
    old = datetime(2026, 11, 1, 10, 0, tzinfo=MOSCOW)
    for person in (employee, silent):
        person.activated_at = old
        person.save(update_fields=["activated_at"])
        Membership.objects.filter(user=person).update(created_at=old)
    _report(employee)
    client = _login(support.make_client(), head)
    body = client.get("/reports/").content.decode()
    assert "Не сдан" in body and "Молчащий" in body
    body = client.get(f"/reports/?week={(START - timedelta(days=7)).isoformat()}").content.decode()
    assert "Не сдан" not in body


def test_settings_rights_ranges_and_audit():
    admin = support.make_admin()
    employee = support.make_with_permissions("staff.view")
    assert _login(support.make_client(), employee).get("/reports/settings/").status_code == 403
    client = _login(support.make_client(), admin)
    assert client.get("/reports/settings/").status_code == 200
    response = client.post("/reports/settings/", {"text_months": 6, "history_months": 24})
    assert response.status_code == 200
    row = WorkReportSettings.objects.get(pk=1)
    assert (row.text_retention_months, row.history_retention_months) == (6, 24)
    assert AuditEvent.objects.filter(action="report.settings_changed").exists()
    response = client.post("/reports/settings/", {"text_months": 0, "history_months": 24})
    assert response.status_code == 200
    assert WorkReportSettings.objects.get(pk=1).text_retention_months == 6


def test_360_assets_and_portal_week_field():
    employee, _head, _unit = _org()
    client = _login(support.make_client(), employee)
    body = client.get("/reports/").content.decode()
    assert "org/reports.css" in body and "table-responsive" in body
    form = client.get("/reports/new/").content.decode()
    assert "id_report_week" in form and "datefield" in form
    assert "<style" not in form