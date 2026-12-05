"""Срез 027: пользовательские поля и значения (PLAN-027, T-27022/T-27023; FR-1094…FR-1097)."""
import pytest

from apps.core.services import custom_fields
from tests import support
from tests.support import model

pytestmark = pytest.mark.django_db


def _field(admin, **extra):
    data = {"entity": "employee", "code": "badge", "title": "Пропуск", "kind": "text", "actor": admin}
    data.update(extra)
    return custom_fields.create_field(**data)


def test_create_validate_and_duplicate():
    admin = support.make_admin()
    field = _field(admin)
    assert model("core.CustomField").objects.filter(pk=field.pk).exists()
    event = model("core.AuditEvent").objects.get(action="custom_field.created")
    assert event.after["entity"] == "employee" and event.after["field_code"] == "badge"
    with pytest.raises(custom_fields.CustomFieldError):
        _field(admin, code="Bad Code")
    with pytest.raises(custom_fields.CustomFieldError):
        _field(admin, entity="nope")
    with pytest.raises(custom_fields.CustomFieldError):
        _field(admin)
    with pytest.raises(custom_fields.CustomFieldError):
        _field(admin, code="choice", kind="choice", choices=[])
    choice = _field(admin, code="floor", title="Этаж", kind="choice", choices=["1", "2"])
    assert choice.choices == ["1", "2"]


def test_values_validate_and_audit_masks_employee_value():
    admin = support.make_admin()
    employee = support.make_employee()
    text = _field(admin, required=True)
    custom_fields.save_values("employee", employee.pk, {"badge": "A-17"}, actor=admin)
    assert custom_fields.values_for("employee", employee.pk)[0]["value"] == "A-17"
    event = model("core.AuditEvent").objects.get(action="user.custom_changed")
    assert event.after == {"field:badge": "изменено"} and event.before in ({}, None)
    with pytest.raises(custom_fields.CustomFieldError):
        custom_fields.save_values("employee", employee.pk, {"badge": ""}, actor=admin)
    custom_fields.update_field(text, title="Пропуск", kind="text", required=False, actor=admin)
    custom_fields.save_values("employee", employee.pk, {"badge": ""}, actor=admin)
    events = model("core.AuditEvent").objects.filter(action="user.custom_changed")
    assert events.count() == 2 and events.order_by("pk").last().after == {"field:badge": "очищено"}
    with pytest.raises(custom_fields.CustomFieldError):
        custom_fields.save_values("employee", 999999, {"badge": "x"}, actor=admin)
    assert text.required is False


def test_number_date_bool_and_choice_values():
    admin = support.make_admin()
    employee = support.make_employee()
    _field(admin, code="num", title="Число", kind="number")
    _field(admin, code="day", title="Дата", kind="date")
    _field(admin, code="flag", title="Флаг", kind="bool")
    _field(admin, code="floor", title="Этаж", kind="choice", choices=["1", "2"])
    custom_fields.save_values("employee", employee.pk,
                              {"num": "12.5", "day": "2026-12-05", "flag": "on", "floor": "2"}, actor=admin)
    values = {item["field"].code: item["value"] for item in custom_fields.values_for("employee", employee.pk)}
    assert values == {"num": 12.5, "day": "2026-12-05", "flag": True, "floor": "2"}
    with pytest.raises(custom_fields.CustomFieldError):
        custom_fields.save_values("employee", employee.pk, {"floor": "3"}, actor=admin)
    with pytest.raises(custom_fields.CustomFieldError):
        custom_fields.save_values("employee", employee.pk, {"day": "завтра"}, actor=admin)


def test_limit_deactivate_and_delete_with_values(monkeypatch):
    monkeypatch.setattr(custom_fields, "LIMIT", 2)
    admin = support.make_admin()
    employee = support.make_employee()
    first = _field(admin, code="one", title="Один")
    _field(admin, code="two", title="Два")
    with pytest.raises(custom_fields.CustomFieldError):
        _field(admin, code="three", title="Три")
    custom_fields.save_values("employee", employee.pk, {"one": "x"}, actor=admin)
    with pytest.raises(custom_fields.CustomFieldError):
        custom_fields.delete_field(first, actor=admin)
    custom_fields.deactivate_field(first, actor=admin)
    assert first.active is False
    assert [field.code for field in custom_fields.fields_for("employee")] == ["two"]
    third = _field(admin, code="three", title="Три")
    assert third.active is True