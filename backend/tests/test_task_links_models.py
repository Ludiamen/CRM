"""Срез 023, этап 1: хранение связей задач (FR-1014, FR-1015; T-23001…23003)."""
import contextlib

import pytest
from django.db import IntegrityError, connection, connections, transaction
from django.db.models.deletion import ProtectedError
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from tests import support, support_tasks

pytestmark = pytest.mark.django_db


@contextlib.contextmanager
def _integrity():
    """Ожидаемая ошибка БД без отравления внешней транзакции теста."""
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            yield


def test_unique_pair_and_not_self():
    """FR-1014: направленная пара уникальна независимо от типа, себя связать нельзя."""
    Link = support.model("tasks.TaskLink")
    task = support_tasks.make_task()
    predecessor = support_tasks.make_task(author=task.author)
    creator = support_tasks.staff_user()
    link = Link.objects.create(task=task, depends_on=predecessor, created_by=creator)
    link.refresh_from_db()
    assert link.created_by == creator
    assert timezone.is_aware(link.created_at)
    assert list(task.outgoing_links.all()) == [link]
    assert list(predecessor.incoming_links.all()) == [link]
    with _integrity():
        Link.objects.create(task=task, depends_on=predecessor, created_by=creator, type="ss")
    with _integrity():
        Link.objects.create(task=task, depends_on=task, created_by=creator)
    with pytest.raises(ProtectedError):
        creator.delete()
    assert Link.objects.count() == 1
    constraints = {item.name for item in Link._meta.constraints}
    assert constraints == {"tasks_link_pair_uniq", "tasks_link_not_self", "tasks_link_type_valid"}


def test_default_type_and_choices():
    """FR-1015: четыре типа с русскими подписями, fs по умолчанию и белый список БД."""
    Link = support.model("tasks.TaskLink")
    field = Link._meta.get_field("type")
    assert list(field.choices) == [
        ("ss", "Начало ↔ Начало"), ("sf", "Начало → Завершение"),
        ("fs", "Завершение → Начало"), ("ff", "Завершение ↔ Завершение"),
    ]
    assert field.default == "fs"
    task = support_tasks.make_task()
    predecessor = support_tasks.make_task(author=task.author)
    link = Link.objects.create(task=task, depends_on=predecessor, created_by=task.author)
    link.refresh_from_db()
    assert link.type == "fs"
    for value in ("ss", "sf", "fs", "ff"):
        Link.objects.filter(pk=link.pk).update(type=value)
        link.refresh_from_db()
        assert link.type == value
    for invalid in ("", "xx"):
        with _integrity():
            Link.objects.filter(pk=link.pk).update(type=invalid)


@pytest.mark.parametrize("deleted_end", ["task", "depends_on"])
def test_cascade_on_task_delete(deleted_end):
    """FR-1014: мягкое удаление сохраняет связь, физическое удаляет с любого конца."""
    Link = support.model("tasks.TaskLink")
    task = support_tasks.make_task()
    predecessor = support_tasks.make_task(author=task.author)
    link = Link.objects.create(task=task, depends_on=predecessor, created_by=task.author)
    end = getattr(link, deleted_end)
    end.deleted_at = timezone.now()
    end.save(update_fields=["deleted_at"])
    assert Link.objects.filter(pk=link.pk).exists()
    end.delete()
    assert not Link.objects.filter(pk=link.pk).exists()
    survivor = predecessor if deleted_end == "task" else task
    assert support.model("tasks.Task").objects.filter(pk=survivor.pk).exists()


def test_indexes_and_stand_table():
    """T-23001/23002: индексы обоих концов существуют в модели и БД, сброс в порядке FK."""
    from apps.tasks.stand import TABLES

    Link = support.model("tasks.TaskLink")
    indexes = {tuple(index.fields): index.name for index in Link._meta.indexes}
    assert {("depends_on",), ("task",)} <= indexes.keys()
    with connection.cursor() as cursor:
        constraints = connection.introspection.get_constraints(cursor, Link._meta.db_table)
    for fields in (("depends_on",), ("task",)):
        index = constraints[indexes[fields]]
        assert index["index"] and index["columns"] == [f"{fields[0]}_id"]
    assert all(len(item.name) <= 30 for item in [*Link._meta.indexes, *Link._meta.constraints])
    assert TABLES.count("tasks_tasklink") == 1
    assert TABLES.index("tasks_tasklink") < TABLES.index("tasks_task")


def test_no_default_permissions():
    """T-23001: миграция не создаёт стандартных add/change/delete/view прав."""
    from django.contrib.auth.models import Permission

    Link = support.model("tasks.TaskLink")
    assert Link._meta.default_permissions == ()
    assert not Permission.objects.filter(
        content_type__app_label="tasks", content_type__model="tasklink",
        codename__in=["add_tasklink", "change_tasklink", "delete_tasklink", "view_tasklink"],
    ).exists()


@pytest.mark.django_db(databases=["default", "migrate"])
def test_stand_removes_links(protected_root, django_capture_on_commit_callbacks):
    """T-23002: сброс тестовых данных на migrate удаляет связи и задачи, не автора."""
    from apps.tasks.stand import stand_reset

    Link = support.model("tasks.TaskLink")
    alias = "migrate"
    creator = support.model("core.User").objects.using(alias).create(
        email="link-creator@example.test", full_name="Автор связи", state="active")
    Task = support.model("tasks.Task")
    task = Task.objects.using(alias).create(title="Задача", author=creator, assignee=creator)
    predecessor = Task.objects.using(alias).create(title="Предшественник", author=creator, assignee=creator)
    Link.objects.using(alias).create(task=task, depends_on=predecessor, created_by=creator)
    assert Link.objects.using(alias).count() == 1
    with CaptureQueriesContext(connections["default"]) as default_log:
        with django_capture_on_commit_callbacks(using=alias, execute=True):
            stand_reset()
    assert not default_log.captured_queries
    assert not Link.objects.using(alias).exists()
    assert not Task.objects.using(alias).exists()
    assert support.model("core.User").objects.using(alias).filter(pk=creator.pk).exists()
