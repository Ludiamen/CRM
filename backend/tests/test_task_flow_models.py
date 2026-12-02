"""Срез 022: модель потока, группа шаблона и сброс (T-22001…T-22003)."""
import contextlib

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connections, transaction
from django.db.models.deletion import ProtectedError
from django.test.utils import CaptureQueriesContext

from tests import factories, support, support_tasks

pytestmark = pytest.mark.django_db


@contextlib.contextmanager
def _integrity():
    """Ожидаемая ошибка БД без отравления внешней транзакции теста."""
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            yield


def _group(**extra):
    from apps.groups.models import Group, GroupMember

    owner = extra.pop("owner", None) or support_tasks.staff_user()
    group = Group.objects.create(title="Группа потока", owner=owner, **extra)
    GroupMember.objects.create(group=group, user=owner, role="owner")
    return group


def test_one_flow_per_group():
    """FR-998: одна группа — один поток, включая записи в обход валидации."""
    from apps.groups.models import TaskFlow

    group = _group()
    flow = TaskFlow.objects.create(group=group, mode="queue", workdays=3)
    assert group.flow == flow
    with _integrity():
        TaskFlow.objects.create(group=group, mode="manual", workdays=1)


def test_workdays_range_and_manual_requires_distributor():
    """FR-999: границы проверяются моделью и БД; распределитель — действующий участник."""
    from apps.groups.models import GroupMember, TaskFlow

    group = _group()
    for workdays in (0, 366):
        flow = TaskFlow(group=group, mode="queue", workdays=workdays)
        with pytest.raises(ValidationError):
            flow.full_clean()
        with _integrity():
            flow.save()
    for workdays in (1, 365):
        TaskFlow(group=group, mode="queue", workdays=workdays).full_clean()
    flow = TaskFlow(group=group, mode="manual", enabled=True, workdays=1)
    with pytest.raises(ValidationError):
        flow.full_clean()
    with _integrity():
        flow.save()
    flow.enabled = False
    flow.full_clean()
    flow.save()
    flow.enabled = True
    flow.manual_distributor = group.owner
    flow.full_clean()
    flow.save()
    outsider = support_tasks.staff_user()
    flow.manual_distributor = outsider
    with pytest.raises(ValidationError):
        flow.full_clean()
    GroupMember.objects.create(group=group, user=outsider, role="member")
    flow.full_clean()
    outsider.state = "dismissed"
    outsider.save(update_fields=["state"])
    with pytest.raises(ValidationError):
        flow.full_clean()
    flow.mode = "unknown"
    with pytest.raises(ValidationError):
        flow.full_clean()


def test_flow_model_defaults():
    """FR-998: поток выключен, курсор и автор правки пусты; FK соблюдают удаление."""
    from apps.groups.models import TaskFlow

    group = _group()
    flow = TaskFlow.objects.create(group=group, mode="queue", workdays=2)
    assert flow.enabled is False
    assert flow.manual_distributor_id is None
    assert flow.last_assignee_id is None
    assert flow.updated_by_id is None
    assert flow.created_at is not None
    assert flow.updated_at is not None
    assert all(len(constraint.name) <= 30 for constraint in TaskFlow._meta.constraints)
    user = support_tasks.staff_user()
    flow.last_assignee = user
    flow.updated_by = user
    flow.save()
    user.delete()
    flow.refresh_from_db()
    assert flow.last_assignee_id is None
    assert flow.updated_by_id is None
    distributor = support_tasks.staff_user()
    flow.manual_distributor = distributor
    flow.save()
    with pytest.raises(ProtectedError):
        distributor.delete()


def test_template_group_fk_and_set_null():
    """FR-1006: необязательная группа, обратная связь, индекс и SET_NULL."""
    from apps.tasks.models import TaskTemplate

    group = _group()
    template = TaskTemplate.objects.create(
        title="Шаблон потока", owner=group.owner, assignee=group.owner, group=group)
    ungrouped = TaskTemplate.objects.create(
        title="Без группы", owner=group.owner, assignee=group.owner)
    assert ungrouped.group_id is None
    assert list(group.task_templates.all()) == [template]
    index = next(index for index in TaskTemplate._meta.indexes
                 if index.name == "tasks_template_group")
    assert list(index.fields) == ["group"]
    group.delete()
    template.refresh_from_db()
    assert template.group_id is None


@pytest.mark.django_db(databases=["default", "migrate"])
def test_stand_reset_flow_after_group():
    """T-22003: сброс групп на migrate удаляет поток, сохраняет шаблон без группы."""
    from apps.groups.models import Group, TaskFlow
    from apps.groups.stand import stand_reset
    from apps.tasks.models import TaskTemplate

    alias = "migrate"
    owner = support.model("core.User").objects.using(alias).create(
        email=factories.new_email(), full_name="Владелец потока", state="active")
    group = Group.objects.using(alias).create(title="Сброс потока", owner=owner)
    TaskFlow.objects.using(alias).create(group=group, mode="queue", workdays=1)
    template = TaskTemplate.objects.using(alias).create(
        title="Сохраняемый шаблон", owner=owner, assignee=owner, group=group)
    with CaptureQueriesContext(connections["default"]) as default_log:
        stand_reset()
    assert not default_log.captured_queries
    assert not TaskFlow.objects.using(alias).exists()
    assert not Group.objects.using(alias).exists()
    template.refresh_from_db(using=alias)
    assert template.group_id is None
