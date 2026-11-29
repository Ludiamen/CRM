import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.tasks.services.errors import TasksError
from tests import support
from tests.support_tasks import make_task, staff_user

pytestmark = pytest.mark.django_db


def test_template_model_constraints():
    old_task = make_task()
    member = staff_user()
    category = support.model("tasks.TaskCategory").objects.create(title="Работа")
    template_model = support.model("tasks.TaskTemplate")
    member_model = support.model("tasks.TaskTemplateMember")
    template = template_model.objects.create(owner=old_task.author, assignee=old_task.assignee,
                                             title="Шаблон", category=category)
    member_model.objects.create(template=template, user=member)

    with pytest.raises(IntegrityError), transaction.atomic():
        member_model.objects.create(template=template, user=member)

    category.delete()
    template.refresh_from_db()
    old_task.refresh_from_db()
    assert template.category_id is None
    assert template.checklist_data == []
    assert old_task.status == "new"


def test_only_owner_with_tasks_use():
    from apps.tasks.services import templates

    owner = staff_user()
    outsider = staff_user()
    template = templates.save_template(owner, title="Личный", assignee=owner)

    assert list(templates.visible_templates(owner)) == [template]
    assert not templates.visible_templates(outsider).exists()
    with pytest.raises(TasksError):
        templates.get_template(outsider, template.pk)
    owner.roles.clear()
    with pytest.raises(TasksError):
        templates.get_template(owner, template.pk)


def test_save_from_hidden_card_is_not_found():
    from apps.tasks.services import templates

    task = make_task()
    outsider = staff_user()

    with pytest.raises(TasksError) as error:
        templates.save_from_task(outsider, task.pk)

    assert error.value.code == "template_source_missing"


def test_snapshot_drops_state_deadline_and_links():
    from apps.tasks.services import checklists, templates

    parent = make_task()
    source = make_task(author=parent.author, parent=parent, status="done", deadline=timezone.localdate())
    owner = source.author
    checklist = checklists.create_checklist(owner, source.pk, title="Список")
    item = checklists.add_item(owner, source.pk, checklist.pk, title="Пункт")
    checklists.set_item_done(owner, source.pk, item.pk, done=True)

    template = templates.save_from_task(owner, source.pk)
    checklists.rename_item(owner, source.pk, item.pk, title="Изменённый пункт")
    result = templates.create_task_from_template(owner, template.pk)

    assert template.checklist_data == [{"title": "Список", "items": ["Пункт"]}]
    assert result.status == "new"
    assert result.deadline is None
    assert result.parent_id is None
    point = result.checklists.get().items.get()
    assert (point.title, point.done) == ("Пункт", False)


def test_template_audit_excludes_user_text():
    from apps.tasks.services import templates

    owner = staff_user()
    template = templates.save_template(owner, title="Личный текст", description="Описание шаблона", assignee=owner)
    templates.delete_template(owner, template.pk)

    rows = support.model("core.AuditEvent").objects.filter(
        object_type="tasks.template", object_id=str(template.pk),
    ).order_by("pk")
    assert [row.action for row in rows] == ["tasks.template_created", "tasks.template_deleted"]
    assert all("Личный текст" not in str(row.after) and "Описание шаблона" not in str(row.after) for row in rows)
    with pytest.raises(TasksError):
        templates.get_template(owner, template.pk)


def test_manual_create_uses_task_rules():
    from apps.tasks.services import templates

    owner = staff_user()
    outsider = staff_user()
    template = templates.save_template(owner, title="Оригинал", assignee=owner)

    with pytest.raises(TasksError) as error:
        templates.create_task_from_template(owner, template.pk, assignee=outsider)
    assert error.value.code == "assignee_forbidden"
    with pytest.raises(TasksError) as error:
        templates.create_task_from_template(owner, template.pk, deadline=timezone.localdate() - timezone.timedelta(days=2))
    assert error.value.code == "deadline_past"
    result = templates.create_task_from_template(owner, template.pk, title="Одноразовое имя")
    template.refresh_from_db()
    assert result.title == "Одноразовое имя"
    assert template.title == "Оригинал"


def test_instances_have_independent_checklists():
    from apps.tasks.services import checklists, templates

    owner = staff_user()
    data = [{"title": "Список", "items": ["Первый", "Второй"]}]
    template = templates.save_template(owner, title="Личный", assignee=owner, checklist_data=data)

    first = templates.create_task_from_template(owner, template.pk)
    second = templates.create_task_from_template(owner, template.pk)
    first_item = first.checklists.get().items.first()
    checklists.set_item_done(owner, first.pk, first_item.pk, done=True)

    assert list(second.checklists.get().items.values_list("title", "done")) == [
        ("Первый", False), ("Второй", False),
    ]
    template.refresh_from_db()
    assert template.checklist_data == data


def test_copy_failure_rolls_back(monkeypatch):
    from apps.tasks.services import checklists, templates

    owner = staff_user()
    template = templates.save_template(owner, title="Настройка", assignee=owner,
                                       checklist_data=[{"title": "Список", "items": ["Пункт"]}])
    original = checklists.add_item

    def fail_after_insert(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("Тестовый отказ записи")

    monkeypatch.setattr(checklists, "add_item", fail_after_insert)
    with pytest.raises(RuntimeError, match="Тестовый отказ"):
        templates.create_task_from_template(owner, template.pk)

    assert not support.model("tasks.Task").objects.filter(author=owner).exists()
    assert not support.model("tasks.TaskChecklist").objects.filter(task__author=owner).exists()
