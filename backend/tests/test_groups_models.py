"""Срез 021: модели групп и права (T-21001…T-21003; FR-979…988, NFR-771)."""
import contextlib
import datetime

import pytest
from django.db import IntegrityError, connections, transaction
from django.test.utils import CaptureQueriesContext
from django.db.models import Q
from django.db.utils import ProgrammingError

from tests import support, support_tasks

pytestmark = pytest.mark.django_db


@contextlib.contextmanager
def _integrity():
    """Ожидаемая ошибка БД без отравления внешней транзакции теста."""
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            yield


def groups():
    from apps.groups import models as module
    return module


def _group(**extra):
    Group = groups().Group
    owner = extra.pop("owner", None) or support_tasks.staff_user()
    defaults = {"title": "Группа", "kind": "group", "privacy": "open", "owner": owner}
    defaults.update(extra)
    group = Group.objects.create(**defaults)
    groups().GroupMember.objects.create(group=group, user=owner, role="owner")
    return group


def test_kind_privacy_and_project_deadline_checks():
    """FR-979: вид и конфиденциальность из белого списка, срок только у проекта."""
    owner = support_tasks.staff_user()
    project = _group(owner=owner, kind="project", title="Проект", deadline=datetime.date(2026, 12, 31))
    assert project.deadline == datetime.date(2026, 12, 31)
    group = _group(owner=owner, title="Без срока")
    assert group.deadline is None
    with _integrity():
        _group(owner=owner, title="Группа со сроком", deadline=datetime.date(2026, 12, 31))
    with _integrity():
        _group(owner=owner, title="Плохой вид", kind="scrum")
    with _integrity():
        _group(owner=owner, title="Плохая тайна", privacy="secret")


def test_text_bounds_model_validation():
    """FR-979: название 1–200, описание ≤5000, текст заявки ≤500 — модельная валидация."""
    from django.core.exceptions import ValidationError

    owner = support_tasks.staff_user()
    group = _group(owner=owner, title="Границы")
    group.title = "x" * 200
    group.description = "я" * 5000
    group.full_clean()
    group.title = ""
    with pytest.raises(ValidationError):
        group.full_clean()
    group.title = "x" * 201
    with pytest.raises(ValidationError):
        group.full_clean()
    group.title = "Границы"
    group.description = "я" * 5001
    with pytest.raises(ValidationError):
        group.full_clean()
    request = groups().GroupRequest(group=group, user=support_tasks.staff_user(), message="я" * 501)
    with pytest.raises(ValidationError):
        request.full_clean()


def test_title_unique_case_insensitive_among_active():
    """FR-980: название уникально без учёта регистра среди неудалённых; после удаления можно повторно."""
    owner = support_tasks.staff_user()
    first = _group(owner=owner, title="Проект Альфа")
    with _integrity():
        _group(owner=owner, title="проект альфа")
    first.deleted_at = datetime.datetime.now(datetime.timezone.utc)
    first.save(update_fields=["deleted_at"])
    _group(owner=owner, title="проект альфа")


def test_one_owner_and_unique_membership():
    """FR-982/983: одна строка участника и один владелец на группу."""
    owner = support_tasks.staff_user()
    group = _group(owner=owner)
    member = support_tasks.staff_user()
    groups().GroupMember.objects.create(group=group, user=member, role="member")
    with _integrity():
        groups().GroupMember.objects.create(group=group, user=member, role="moderator")
    with _integrity():
        groups().GroupMember.objects.create(group=group, user=support_tasks.staff_user(), role="owner")
    assert group.members.filter(role="owner").count() == 1


def test_invite_and_request_unique_pair():
    """FR-984/985: одна пара «группа — сотрудник» для приглашения и заявки."""
    owner = support_tasks.staff_user()
    group = _group(owner=owner)
    invitee = support_tasks.staff_user()
    groups().GroupInvite.objects.create(group=group, user=invitee, invited_by=owner)
    with _integrity():
        groups().GroupInvite.objects.create(group=group, user=invitee, invited_by=owner)
    groups().GroupRequest.objects.create(group=group, user=invitee, message="Хочу в группу")
    with _integrity():
        groups().GroupRequest.objects.create(group=group, user=invitee)


def test_task_group_fk_set_null_and_index():
    """FR-988: задача ссылается на одну группу; удаление группы обнуляет ссылку; индекс есть."""
    owner = support_tasks.staff_user()
    group = _group(owner=owner)
    task = support_tasks.make_task(author=owner, assignee=owner, group=group)
    assert task.group_id == group.pk
    group.delete()
    task.refresh_from_db()
    assert task.group_id is None
    names = {index.name for index in support.model("tasks.Task")._meta.indexes}
    assert "tasks_task_group_status" in names
    index = next(index for index in support.model("tasks.Task")._meta.indexes
                 if index.name == "tasks_task_group_status")
    assert list(index.fields) == ["group", "status"]


def test_permissions_seeded_and_idempotent():
    """FR-991: groups.use и groups.create выданы двум встроенным ролям; повтор не создаёт дублей."""
    from apps.core.models import Permission

    for code in ("groups.use", "groups.create"):
        assert Permission.objects.filter(code=code).count() == 1
    for role_name in ("Сотрудник ИТ", "Администратор портала"):
        role = support.role_by_name(role_name)
        codes = set(role.permissions.values_list("code", flat=True))
        assert {code for code in codes if code.startswith("groups.")} == {"groups.use", "groups.create"}
    # Повторный запуск миграционной функции идемпотентен.
    from importlib import import_module
    from types import SimpleNamespace

    module = import_module("apps.core.migrations.0020_groups_permissions")
    from django.apps import apps
    from django.db import connection

    manager_before = set(support.role_by_name("Руководитель").permissions.values_list("code", flat=True))
    module.seed(apps, SimpleNamespace(connection=connection))
    assert Permission.objects.filter(code__in=("groups.use", "groups.create")).count() == 2
    assert set(support.role_by_name("Руководитель").permissions.values_list("code", flat=True)) == manager_before


@pytest.mark.django_db(databases=["default", "migrate"])
def test_stand_reset_wipes_groups_and_keeps_task_without_group():
    """T-21003: сброс на `migrate` стирает группы и зависимости, задача остаётся с `group=None`."""
    from apps.groups.stand import stand_reset

    alias = "migrate"
    User = support.model("core.User")
    owner = User.objects.using(alias).create(email="g-owner@example.test", full_name="Владелец",
                                             state="active")
    member = User.objects.using(alias).create(email="g-member@example.test", full_name="Участник",
                                              state="active")
    group = groups().Group.objects.using(alias).create(title="Сброс", kind="group", privacy="open",
                                                       owner=owner)
    groups().GroupMember.objects.using(alias).create(group=group, user=owner, role="owner")
    groups().GroupMember.objects.using(alias).create(group=group, user=member, role="member")
    groups().GroupInvite.objects.using(alias).create(group=group, user=member, invited_by=owner)
    groups().GroupRequest.objects.using(alias).create(group=group, user=member, message="Заявка")
    task = support.model("tasks.Task").objects.using(alias).create(
        title="Задача группы", author=owner, assignee=member, group=group)

    with CaptureQueriesContext(connections["default"]) as default_log:
        stand_reset()
    assert not default_log.captured_queries
    for model in (groups().GroupRequest, groups().GroupInvite, groups().GroupMember, groups().Group):
        assert not model.objects.using(alias).exists(), model.__name__
    task.refresh_from_db()
    assert task.group_id is None


def test_stand_reset_order_groups_before_tasks():
    """T-21003: обратный сброс стирает группы первыми, затем задачи."""
    from apps.core import extensions

    order = [func.__module__ for func in extensions.registered("stand_reset")]
    groups_at = next(i for i, name in enumerate(order) if name == "apps.groups.stand")
    tasks_at = next(i for i, name in enumerate(order) if name == "apps.tasks.stand")
    assert groups_at > tasks_at, order
