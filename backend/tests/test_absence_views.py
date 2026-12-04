"""Срез 025, этап 4: страницы отсутствий, права и CSV (SPEC-025, FR-1044/1045/1052)."""
from datetime import date, timedelta

import pytest

from apps.org.services import absences
from tests import support, support_org

pytestmark = pytest.mark.django_db

D1, D2 = date(2027, 1, 10), date(2027, 1, 12)


def _org():
    tree = support_org.make_tree({"Отдел": {}})
    employee = support.make_with_permissions("staff.view")
    head = support.make_with_permissions("staff.view", full_name="Руководитель")
    support_org.make_member(employee, tree["Отдел"])
    support_org.make_member(head, tree["Отдел"], mark="head")
    return employee, head


def _login(client, user):
    support.login(client, user)
    return client


def test_employee_sees_own_pending_created_by_head_and_author_keeps_read():
    employee, head = _org()
    higher = support.make_employee()
    support_org.make_member(higher, support_org.root_unit(), mark="head")
    row = absences.create(head, user=employee, type_code="vacation", start_date=D1, end_date=D2)
    client = _login(support.make_client(), employee)
    response = client.get("/absences/")
    assert response.status_code == 200 and f"/absences/{row.pk}/".encode() in response.content
    assert client.get(f"/absences/{row.pk}/").status_code == 200


def test_foreign_employee_does_not_see_absence():
    employee, head = _org()
    row = absences.create(employee, user=employee, type_code="sick_leave", start_date=D1, end_date=D2)
    stranger = support.make_with_permissions("staff.view")
    client = _login(support.make_client(), stranger)
    assert client.get(f"/absences/{row.pk}/").status_code == 404
    assert f"/absences/{row.pk}/".encode() not in client.get("/absences/").content


def test_form_creates_and_decide_cancel_flow():
    employee, head = _org()
    client = _login(support.make_client(), employee)
    response = client.post("/absences/new/", {"user": employee.pk, "type": "vacation",
                                              "start_date": "10.01.2027", "end_date": "12.01.2027",
                                              "reason": "отпуск"})
    assert response.status_code == 302
    row = absences.Absence.objects.get(user=employee)
    head_client = _login(support.make_client(), head)
    assert head_client.post(f"/absences/{row.pk}/decide/", {"version": row.version, "decision": "approve"}).status_code == 302
    row.refresh_from_db()
    assert row.state == "approved"
    assert head_client.post(f"/absences/{row.pk}/cancel/", {"version": row.version}).status_code == 302


def test_employee_does_not_see_settings():
    employee, _ = _org()
    client = _login(support.make_client(), employee)
    assert client.get("/settings/absences/").status_code in (302, 403)


def test_csv_has_no_reason_and_guards_formula():
    employee, _ = _org()
    employee.full_name = "=HYPERLINK()"
    employee.save(update_fields=["full_name"])
    absences.create(employee, user=employee, type_code="sick_leave", start_date=D1, end_date=D2,
                    reason="секретная причина")
    client = _login(support.make_client(), employee)
    body = client.get("/absences/export.csv").content.decode()
    assert "Сотрудник;Тип" in body
    assert "'=HYPERLINK()" in body and "секретная причина" not in body


def test_360_assets_and_no_native_date():
    employee, _ = _org()
    client = _login(support.make_client(), employee)
    body = client.get("/absences/").content.decode()
    assert "org/absences.css" in body
    assert 'type="date"' not in client.get("/absences/new/").content.decode()
