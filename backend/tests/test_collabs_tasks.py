"""T-33015: задачи коллабы — видимость, назначение гостю и уведомления (FR-1194, NFR-862)."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.collabs.models import CollabMember
from apps.collabs.services import collabs
from apps.core.models import UserKind, UserState
from apps.messenger.models import ChatMember
from apps.tasks.models import Task, TaskMember, TaskReminder
from apps.tasks.services import access as task_access
from apps.tasks.services import list as task_list
from apps.tasks.services import notify_rules, reminders
from apps.tasks.services import tasks as task_service
from apps.tasks.services.errors import TasksError
from tests import support

pytestmark = pytest.mark.django_db


def _employee():
    return support.make_employee(totp=False)


def _guest():
    return support.make_employee(totp=False, kind="guest", state=UserState.ACTIVE)


def _join(collab, user, role=CollabMember.Role.MEMBER):
    CollabMember.objects.create(collab=collab, user=user, role=role)
    ChatMember.objects.create(chat=collab.chat, user=user, joined_at=timezone.now())


def test_task_visible_only_to_collab_members_and_disappears_with_collab():
    """FR-1194: задача коллабы видна участникам, а удалённая коллаба скрывает её."""
    owner, member, outsider = _employee(), _employee(), _employee()
    collab = collabs.create(owner, title="Задачи")
    _join(collab, member)
    task = Task.objects.create(title="Сделать", author=owner, assignee=member, collab=collab)
    assert task_access.visible(owner, task) and task_access.visible(member, task)
    assert not task_access.visible(outsider, task)
    assert task in list(task_list.rows(member)["rows"])
    collabs.delete(collab)
    assert not task_access.visible(owner, task)
    assert not task_list.rows(member)["rows"]


def test_create_task_for_collab_assigns_any_member_including_guest():
    """FR-1194: исполнителем может быть любой участник коллабы, включая гостя."""
    owner, guest = _employee(), _guest()
    collab = collabs.create(owner, title="Назначение")
    _join(collab, guest)
    task = task_service.create(owner, title="Гостю", assignee=guest, collab=collab,
                               deadline=(timezone.localdate() + timedelta(days=3)))
    assert task.collab_id == collab.pk and task.assignee_id == guest.pk
    assert task_access.visible(guest, task)
    assert guest.pk not in {user.pk for user in notify_rules.targets(task, "assigned")}
    assert not TaskReminder.objects.filter(task=task, user=guest).exists()


def test_guest_creates_task_and_changes_status():
    """FR-1194: гость создаёт задачу своей коллабы и меняет её статус."""
    owner, guest = _employee(), _guest()
    collab = collabs.create(owner, title="Гость работает")
    _join(collab, guest)
    task = task_service.create(guest, title="От гостя", assignee=guest, collab=collab)
    assert task.author_id == guest.pk
    task_service.change_status(guest, task, Task.Status.IN_PROGRESS)
    task.refresh_from_db()
    assert task.status == Task.Status.IN_PROGRESS


def test_guest_cannot_get_task_without_collab_and_outsider_cannot_be_assignee():
    """FR-1194: задача без коллабы гостя не принимает; чужой не становится исполнителем."""
    owner, guest, outsider = _employee(), _guest(), _employee()
    collab = collabs.create(owner, title="Границы")
    _join(collab, guest)
    with pytest.raises(TasksError):
        task_service.create(guest, title="Без коллабы", assignee=guest)
    with pytest.raises(TasksError):
        task_service.create(owner, title="Чужому", assignee=outsider, collab=collab)


def test_http_task_create_status_and_card():
    """FR-1194: создание, смена статуса и карточка задачи на странице коллабы."""
    owner, guest = support.make_employee(), _guest()
    collab = collabs.create(owner, title="Через страницу")
    _join(collab, guest)
    client = support.logged_in(owner)
    done = client.post(f"/collab/{collab.pk}/tasks/",
                       {"title": "Через форму", "assignee": guest.pk})
    assert done.status_code == 302
    task = Task.objects.get(collab=collab, title="Через форму")
    assert task.assignee_id == guest.pk
    assert client.get(f"/collab/{collab.pk}/tasks/{task.pk}/").status_code == 200
    assert client.post(f"/collab/{collab.pk}/tasks/{task.pk}/status/",
                       {"status": "in_progress"}).status_code == 302
    task.refresh_from_db()
    assert task.status == "in_progress"


def test_notifications_and_reminders_only_for_employees():
    """NFR-862: уведомления и напоминания адресуются сотрудникам; имя гостя не уходит."""
    owner, guest_assignee, employee_member = _employee(), _guest(), _employee()
    guest_assignee.full_name = "Секретное Имя"
    guest_assignee.save(update_fields=["full_name"])
    collab = collabs.create(owner, title="Тишина")
    _join(collab, guest_assignee)
    _join(collab, employee_member)
    task = Task.objects.create(title="Уведомления", author=owner, assignee=guest_assignee,
                               collab=collab, deadline=timezone.localdate() + timedelta(days=2))
    TaskMember.objects.create(task=task, user=employee_member, role=TaskMember.Role.COEXECUTOR)
    targets = {user.pk for user in notify_rules.targets(task, "assigned")}
    assert guest_assignee.pk not in targets
    recipients = notify_rules.recipients(task, "assigned")
    assert guest_assignee.pk not in recipients
    assert all("Секретное Имя" not in text for text in recipients.values())
    reminders.plan(task)
    assert not TaskReminder.objects.filter(task=task, user__kind=UserKind.GUEST).exists()
    assert TaskReminder.objects.filter(task=task, user=employee_member).exists()