"""T-33005: сотруднические выборки `kind=employee` и подпись «Гость» (FR-1189, FR-1192, FR-1199, NFR-862)."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.collabs.models import CollabMember
from apps.collabs.services import collabs
from apps.core.models import AuditEvent, UserKind, UserState
from apps.core.services import accounts, audit_search, permissions
from apps.feed.services import notify_rules as feed_notify, recipients as feed_recipients
from apps.groups.models import Group, GroupMember
from apps.groups.services import members as group_members
from apps.messenger.models import Chat, ChatMember, Message
from apps.messenger.services import members as messenger_members
from apps.messenger.services import chats as messenger_chats
from apps.messenger.services import mentions, notify_rules as messenger_notify
from apps.org.models import Membership
from apps.org.services import structure
from apps.tasks.models import Task, TaskReminder
from apps.tasks.services import access as task_access
from apps.tasks.services import list as task_list
from apps.tasks.services import notify_rules as task_notify
from apps.tasks.services import reminders, tasks as task_tasks
from apps.tasks.services.errors import TasksError
from tests import support
from tests import support_org

pytestmark = pytest.mark.django_db


def _employee(**extra):
    return support.make_employee(totp=False, **extra)


def _guest(**extra):
    return support.make_employee(totp=False, kind=UserKind.GUEST, **extra)


def _join_collab(collab, user):
    CollabMember.objects.create(collab=collab, user=user)
    ChatMember.objects.create(chat=collab.chat, user=user, joined_at=timezone.now())


def test_directory_pickers_and_users_with_exclude_guests():
    """FR-1189, NFR-862: справочник, выбор людей и получатели прав не показывают гостя."""
    guest = _guest(full_name="Внешний Подрядчик", email="guest-visible@example.com")
    employee = _employee(full_name="Иванов Иван")
    assert guest not in list(accounts.pickable())
    assert guest not in list(accounts.directory_staff())
    assert guest not in list(accounts.pickable(query="Внешний"))
    permitted = support.make_with_permissions("collabs.use", totp=False)
    assert guest not in permissions.users_with("collabs.use")
    assert employee in list(accounts.pickable())


def test_org_structure_excludes_guest_even_if_membership_exists():
    """FR-1189: оргструктура и роли узлов не видят гостя."""
    unit = support_org.make_unit("Отдел")
    employee, guest = _employee(), _guest()
    support_org.make_member(employee, unit)
    Membership.objects.create(user=guest, unit=unit, created_by=employee)
    assert employee.pk in structure.subtree_member_ids([unit.pk])
    assert guest.pk not in structure.subtree_member_ids([unit.pk])
    assert [person.id for person in structure.direct_members(unit.pk)] == [employee.pk]
    assert structure.units_of(guest) == []


def test_groups_refuse_guest_member():
    """FR-1189: гость не входит в рабочие группы и участники групп не видят его."""
    owner = support.make_with_permissions("groups.use", totp=False)
    guest = _guest()
    group = Group.objects.create(title="Группа", owner=owner)
    GroupMember.objects.create(group=group, user=owner, role=GroupMember.Role.OWNER)
    with pytest.raises(Exception) as refused:
        group_members.invite(owner, group, guest)
    assert getattr(refused.value, "code", "") == "group_user_inactive"


def test_messenger_general_chat_hides_guest_and_guest_has_no_chats():
    """FR-1192: гость не в «Общем чате», а видимые чаты гостя пусты."""
    guest = _guest()
    Chat.objects.get_or_create(kind=Chat.Kind.GENERAL, defaults={"title": "Общий чат", "created_at": timezone.now()})
    general = Chat.objects.get(kind=Chat.Kind.GENERAL)
    assert guest.pk not in messenger_members.members(general)
    assert messenger_members.is_member(guest, general) is False
    assert messenger_members.visible_chats(guest).count() == 0
    assert messenger_chats.rows(guest) == []


def test_guest_message_signed_and_not_notified():
    """FR-1199, FR-1192: сообщение гостя подписано «Гость», уведомление сотруднику, гостю — нет."""
    owner, employee, guest = _employee(), _employee(), _guest(full_name="Скрытое Имя")
    collab = collabs.create(owner, title="Чат коллабы")
    _join_collab(collab, employee)
    _join_collab(collab, guest)
    message = Message.objects.create(chat=collab.chat, author=guest, text="Привет", created_at=timezone.now())
    decisions = messenger_notify.decide(message)
    assert guest.pk not in decisions
    assert employee.pk in decisions
    assert "Гость" in decisions[employee.pk][1]
    assert "Скрытое Имя" not in decisions[employee.pk][1]
    suggestions = mentions.suggest(employee, collab.chat, "Скрытое")
    assert all(row["value"] != f"u{guest.pk}" for row in suggestions)


def test_task_visibility_collab_and_guest_only():
    """FR-1194: задача коллабы видна участникам, после удаления — нет; гость не видит чужих задач."""
    owner, employee, guest, outsider = _employee(), _employee(), _guest(), _employee()
    collab = collabs.create(owner, title="Задачи коллабы")
    _join_collab(collab, employee)
    _join_collab(collab, guest)
    task = Task.objects.create(title="Коллаба", author=employee, assignee=guest, collab=collab)
    plain = Task.objects.create(title="Обычная", author=employee, assignee=employee)
    assert task_access.visible(guest, task) is True
    assert task_access.visible(outsider, task) is False
    assert task_access.visible(guest, plain) is False
    assert task.pk in [row.pk for row in task_list.rows(guest)["rows"]]
    collabs.delete(collab)
    assert task_access.visible(guest, task) is False
    assert task_list.rows(guest)["rows"] == []


def test_task_notifications_and_reminders_only_for_employees():
    """FR-1192, NFR-862: уведомления и напоминания задачи не адресуются гостю."""
    author, guest = _employee(), _guest()
    task = Task.objects.create(title="Гостю", author=author, assignee=guest)
    assert task_notify.targets(task, "assigned") == []
    comment_targets = task_notify.targets(task, "comment")
    assert all(person.kind == UserKind.EMPLOYEE for person in comment_targets)
    assert guest not in comment_targets and author in comment_targets
    task.deadline = timezone.localdate() + timedelta(days=3)
    task.save(update_fields=["deadline"])
    assert reminders.plan(task) == []
    assert not TaskReminder.objects.filter(task=task, user=guest).exists()


def test_guest_cannot_be_assignee_or_member_without_collab():
    """FR-1194: задача без коллабы гостя не принимает."""
    guest = _guest()
    author = _employee()
    with pytest.raises(TasksError) as refused:
        task_tasks.create(author, title="Гостю без коллабы", assignee=guest)
    assert refused.value.code == "assignee_forbidden"
    with pytest.raises(TasksError) as forbidden:
        task_tasks.create(guest, title="Гость сам", assignee=guest)
    assert forbidden.value.code == "tasks_forbidden"


def test_feed_and_audit_exclude_guest_signature():
    """FR-1192, FR-1199: лента не адресует гостю, журнал подписывает его «Гость»."""
    viewer = _employee()
    guest = _guest()
    with pytest.raises(Exception) as refused:
        feed_recipients.parse(viewer, [f"p{guest.pk}"])
    assert getattr(refused.value, "code", "") == "recipient_invalid"
    assert feed_notify._active_ids(frozenset({guest.pk})) == frozenset()
    event = AuditEvent.objects.create(actor=guest, action="collab.guest_login")
    assert audit_search.actor_text(event) == "Гость"