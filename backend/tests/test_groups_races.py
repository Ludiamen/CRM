"""Срез 021: конкурентные операции состава и владения (T-21006/7; NFR-771)."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.db import connections, transaction

from tests import support, support_tasks

_CREATED_USERS: list[int] = []
_CREATED_GROUPS: list[int] = []

@pytest.fixture
def unlocked(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock():
        yield
        Group = support.model("groups.Group")
        Task = support.model("tasks.Task")
        AuditEvent = support.model("core.AuditEvent")
        Notification = support.model("notify.Notification")
        User = support.model("core.User")
        group_ids, user_ids = list(_CREATED_GROUPS), list(_CREATED_USERS)
        with transaction.atomic(using="migrate"):
            Task.objects.using("migrate").filter(group_id__in=group_ids).delete()
            Notification.objects.using("migrate").filter(user_id__in=user_ids).delete()
            AuditEvent.objects.using("migrate").filter(actor_id__in=user_ids).delete()
            Group.objects.using("migrate").filter(pk__in=group_ids).delete()
            User.objects.using("migrate").filter(pk__in=user_ids).delete()
        _CREATED_GROUPS.clear()
        _CREATED_USERS.clear()


_NEXT = 0


def _user(name):
    global _NEXT
    _NEXT += 1
    user = support_tasks.staff_user(full_name=name, email=f"race021-{_NEXT}@example.test")
    _CREATED_USERS.append(user.pk)
    return user


def _group(owner, title, **extra):
    from apps.groups.services import groups

    group = groups.create(owner, title=title, **extra)
    _CREATED_GROUPS.append(group.pk)
    return group


def _run(*calls):
    barrier = Barrier(len(calls))

    def run(call):
        barrier.wait()
        try:
            call()
            return "ok"
        except Exception as exc:  # noqa: BLE001 — код ошибки важен для исхода
            return getattr(exc, "code", type(exc).__name__)
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        return [future.result(timeout=20) for future in [pool.submit(run, call) for call in calls]]


def test_two_owner_transfers_one_owner(unlocked):
    from apps.groups.models import GroupMember
    from apps.groups.services import groups, members

    owner, first, second = _user("Владелец"), _user("Первый"), _user("Второй")
    group = _group(owner, "Гонка владения", privacy="closed")
    for user in (first, second):
        members.invite(owner, group, user)
        members.accept_invite(user, group)
    outcomes = _run(lambda: groups.transfer_owner(owner, group, first),
                    lambda: groups.transfer_owner(owner, group, second))
    assert sorted(outcomes) == ["group_edit_forbidden", "ok"], outcomes
    group.refresh_from_db()
    assert group.members.filter(role=GroupMember.Role.OWNER).count() == 1
    assert group.members.get(role=GroupMember.Role.OWNER).user_id == group.owner_id


def test_join_and_approve_one_member(unlocked):
    from apps.groups.services import groups, members

    owner, guest = _user("Владелец"), _user("Гость")
    group = _group(owner, "Гонка заявки", privacy="closed")
    members.request_join(guest, group, message="Заявка")
    outcomes = _run(lambda: members.join(guest, group),
                    lambda: members.approve_request(owner, group, guest))
    assert sorted(outcomes) in (["group_closed", "ok"], ["ok", "ok"]), outcomes
    assert group.members.filter(user=guest, role="member").count() == 1


def test_two_approvals_one_member(unlocked):
    """P2-05: два одновременных одобрения дают одного участника и одну запись решения."""
    from apps.groups.services import groups, members

    owner, guest = _user("Владелец"), _user("Гость")
    group = _group(owner, "Гонка одобрений", privacy="closed")
    members.request_join(guest, group)
    outcomes = _run(lambda: members.approve_request(owner, group, guest),
                    lambda: members.approve_request(owner, group, guest))
    assert sorted(outcomes) == ["group_request_missing", "ok"], outcomes
    assert group.members.filter(user=guest).count() == 1


def test_two_revocations_serialize(unlocked):
    from apps.groups.services import groups, members
    from tests import support, support_tasks as tasks

    owner, first, second = _user("Владелец"), _user("Первый"), _user("Второй")
    group = _group(owner, "Гонка отзыва", privacy="open")
    for user in (first, second):
        members.join(user, group)
    tasks.make_task(author=owner, assignee=first, group=group)
    outcomes = _run(lambda: members.remove_member(owner, group, first),
                    lambda: members.remove_member(owner, group, second))
    assert sorted(outcomes) == ["ok", "ok"], outcomes
    assert not group.members.filter(user__in=(first, second)).exists()
    from apps.core.models import AuditEvent
    from apps.notify.models import Notification
    assert AuditEvent.objects.filter(action="groups.member_removed", actor_id=owner.pk).count() == 2
    assert Notification.objects.filter(kind="groups.removed", user_id__in=(first.pk, second.pk)).count() == 2


def test_join_before_approve_is_closed_and_after_is_idempotent(unlocked):
    """P2-05: оба порядка join/approve дают одного участника."""
    from apps.groups.services import groups, members

    owner, guest = _user("Владелец"), _user("Гость")
    group = _group(owner, "Гонка порядка", privacy="closed")
    members.request_join(guest, group)
    try:
        members.join(guest, group)
    except Exception as exc:  # noqa: BLE001 — ожидаем предметный код
        assert getattr(exc, "code", None) == "group_closed"
    else:
        raise AssertionError("join в закрытую группу не отклонён")
    members.approve_request(owner, group, guest)
    members.join(guest, group)
    assert group.members.filter(user=guest).count() == 1


def test_archive_and_task_create_one_outcome(unlocked):
    """Интеграционная гонка: архив и создание задачи не оставляют противоречия."""
    from apps.groups.services import groups
    from apps.tasks.services import tasks as task_service

    owner = _user("Владелец")
    group = _group(owner, "Гонка архива")
    outcomes = _run(lambda: groups.archive(owner, group),
                    lambda: task_service.create(owner, title="Гонка", assignee=owner, group=group))
    assert outcomes[0] == "ok", outcomes
    assert outcomes[1] in ("ok", "group_archived"), outcomes
    group.refresh_from_db()
    assert group.archived_at is not None
    assert group.tasks.count() == (1 if outcomes[1] == "ok" else 0)


def test_delete_and_task_group_one_outcome(unlocked):
    """Гонка удаления архивной группы и назначения ей задачи."""
    from apps.groups.services import groups
    from apps.tasks.models import Task
    from apps.tasks.services import tasks as task_service

    owner = _user("Владелец")
    group = _group(owner, "Гонка удаления")
    task = task_service.create(owner, title="Гонка удаления", assignee=owner, group=group)
    groups.archive(owner, group)
    outcomes = _run(lambda: groups.delete(owner, group),
                    lambda: task_service.update(owner, task, group=None))
    assert sorted(outcomes) == ["edit_forbidden", "group_has_tasks"], outcomes
    group.refresh_from_db()
    assert group.deleted_at is None
    assert Task.objects.filter(group_id=group.pk).exists()


def test_remove_member_and_timer_start_one_outcome(unlocked):
    """Гонка исключения участника и старта его таймера: активного таймера не остаётся."""
    from apps.groups.services import members
    from apps.tasks.models import TimeEntry
    from apps.tasks.services import tasks as task_service
    from apps.tasks.services import time_entries

    owner, member = _user("Владелец"), _user("Участник")
    group = _group(owner, "Гонка таймера", privacy="open")
    members.join(member, group)
    task = task_service.create(owner, title="Таймер", assignee=owner, group=group)
    outcomes = _run(lambda: members.remove_member(owner, group, member),
                    lambda: time_entries.start_timer(member, task.pk, expected_version=0, expected_token=None))
    assert outcomes[0] == "ok", outcomes
    assert outcomes[1] in ("ok", "time_task_missing"), outcomes
    assert not group.members.filter(user=member).exists()
    assert not TimeEntry.objects.filter(task=task, user=member, ended_at__isnull=True).exists()
