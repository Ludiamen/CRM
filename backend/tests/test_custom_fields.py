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

def test_task_entity_and_card_save():
    """FR-1095/1096: поле задачи сохраняется из карточки автором и видно в карточке."""
    from tests import support_tasks

    admin = support.make_admin()
    author = support.make_with_permissions("tasks.use")
    task = support_tasks.make_task("Задача с полем", author=author, assignee=author)
    field = _field(admin, entity="task", code="inventory", title="Инвентарный номер", kind="text")
    assert "task" in custom_fields.entities()
    client = support.logged_in(author)
    page = client.get(f"/tasks/{task.pk}/")
    assert page.status_code == 200 and "Инвентарный номер" in page.content.decode()
    response = client.post(f"/tasks/{task.pk}/custom/", {"inventory": "INV-7"})
    assert response.status_code == 302
    assert custom_fields.values_for("task", task.pk)[0]["value"] == "INV-7"
    card = client.get(f"/tasks/{task.pk}/").content.decode()
    assert "INV-7" in card
    assert model("core.AuditEvent").objects.filter(action="tasks.custom_changed").exists()
    # обязательное поле не пропускается
    custom_fields.update_field(field, title="Инвентарный номер", kind="text", required=True, actor=admin)
    response = client.post(f"/tasks/{task.pk}/custom/", {"inventory": ""})
    assert response.status_code == 200 and "Заполните обязательное поле" in response.content.decode()


def test_employee_card_save_by_manager():
    """FR-1096: значение поля сотрудника правит держатель accounts.manage в карточке."""
    admin = support.make_admin()
    employee = support.make_employee(full_name="Сотрудник с полем")
    _field(admin, code="badge", title="Пропуск", kind="text")
    client = support.logged_in(admin)
    page = client.get(f"/staff/{employee.pk}/")
    assert "Пропуск" in page.content.decode()
    response = client.post(f"/staff/{employee.pk}/edit/", {
        "full_name": employee.full_name, "position": "Инженер", "email": employee.email, "badge": "B-9"})
    assert response.status_code == 302
    assert custom_fields.values_for("employee", employee.pk)[0]["value"] == "B-9"
    assert "B-9" in client.get(f"/staff/{employee.pk}/").content.decode()


def test_fields_page_create_update_and_permissions():
    """FR-1094: страница определений под fields.manage, создание, правка, выключение."""
    employee = support.make_employee()
    assert support.logged_in(employee).get("/settings/fields/").status_code == 403
    admin = support.make_admin()
    client = support.logged_in(admin)
    assert client.get("/settings/fields/").status_code == 200
    response = client.post("/settings/fields/", {"action": "create", "entity": "employee", "code": "car",
                                                 "title": "Автомобиль", "kind": "text", "order": "5"})
    assert response.status_code == 302
    field = model("core.CustomField").objects.get(entity="employee", code="car")
    client.post("/settings/fields/", {"action": "update", "field_id": field.pk, "title": "Служебный автомобиль",
                                      "order": "6", "active": "1"})
    field.refresh_from_db()
    assert field.title == "Служебный автомобиль" and field.order == 6
    client.post("/settings/fields/", {"action": "deactivate", "field_id": field.pk})
    field.refresh_from_db()
    assert field.active is False
    assert model("core.AuditEvent").objects.filter(action="custom_field.deactivated").exists()



def test_empty_optional_field_not_shown_in_card():
    """FR-1096: пустое необязательное поле не показывается в карточке, но остаётся в форме правки."""
    admin = support.make_admin()
    employee = support.make_employee(full_name="Пустое Поле")
    _field(admin, code="empty_optional", title="Пустое необязательное", kind="text", required=False)
    html = support.logged_in(admin).get(f"/staff/{employee.pk}/").content.decode()
    assert 'data-custom-field="empty_optional"' not in html
    assert 'id_custom_employee_empty_optional' in html


def test_twenty_fields_two_queries(django_assert_num_queries):
    """NFR-813: карточка с 20 полями читает определения и значения двумя запросами."""
    admin = support.make_admin()
    employee = support.make_employee()
    for number in range(20):
        _field(admin, code=f"f{number}", title=f"Поле {number}", kind="text")
    with django_assert_num_queries(2):
        rows = custom_fields.values_for("employee", employee.pk)
    assert len(rows) == 20

