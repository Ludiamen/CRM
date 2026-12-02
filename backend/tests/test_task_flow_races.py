"""Срез 022: транзакционный курсор и обычные гонки создания, не шаблоны."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from uuid import uuid4

import pytest
from django.db import connections, transaction

from tests import support, support_tasks


@pytest.fixture
def race_team(django_db_setup, django_db_blocker):
    from apps.groups.models import Group, GroupMember, TaskFlow
    with django_db_blocker.unblock():
        users = [support_tasks.staff_user(full_name=name) for name in ("Владелец", "Альфа", "Бета")]
        group = Group.objects.create(title=f"Гонка потока {uuid4().hex}", owner=users[0])
        for i, user in enumerate(users):
            GroupMember.objects.create(group=group, user=user, role="owner" if i == 0 else "member")
        flow = TaskFlow.objects.create(group=group, enabled=True, workdays=2)
        try:
            yield group, users, flow
        finally:
            ids = [user.pk for user in users]
            with transaction.atomic(using="migrate"):
                support.model("tasks.Task").objects.using("migrate").filter(group=group).delete()
                support.model("notify.Notification").objects.using("migrate").filter(user_id__in=ids).delete()
                support.model("core.AuditEvent").objects.using("migrate").filter(actor_id__in=ids).delete()
                Group.objects.using("migrate").filter(pk=group.pk).delete()
                support.model("core.User").objects.using("migrate").filter(pk__in=ids).delete()


def _create(team, **extra):
    from apps.tasks.services.tasks import create
    group, users, _ = team
    return create(users[0], title="Гонка", assignee=users[0], group=group,
                  suppress_notification=True, **extra)


def _parallel(*calls):
    barrier = Barrier(len(calls))
    def run(call):
        try:
            barrier.wait(timeout=10)
            return call()
        finally:
            connections.close_all()
    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        futures = [pool.submit(run, call) for call in calls]
        return [future.result(timeout=20) for future in futures]


def test_two_creates_get_next_two(race_team):
    tasks = _parallel(lambda: _create(race_team), lambda: _create(race_team))
    assert {task.assignee_id for task in tasks} == {u.pk for u in race_team[1][1:]}
    race_team[2].refresh_from_db()
    assert race_team[2].last_assignee_id == race_team[1][2].pk


def test_failed_create_does_not_advance_queue(race_team):
    from apps.tasks.services.errors import TasksError
    with pytest.raises(TasksError) as raised:
        _create(race_team, members=[race_team[1][2], race_team[1][2]])
    assert raised.value.code == "member_duplicate"
    race_team[2].refresh_from_db()
    assert race_team[2].last_assignee_id is None
    assert not race_team[0].tasks.exists()
    assert _create(race_team).assignee_id == race_team[1][1].pk


def test_single_candidate_concurrent_repeats_allowed(race_team):
    race_team[0].members.filter(user=race_team[1][2]).delete()
    tasks = _parallel(lambda: _create(race_team), lambda: _create(race_team))
    assert [task.assignee_id for task in tasks] == [race_team[1][1].pk] * 2
    assert race_team[0].tasks.count() == 2


def test_member_change_serializes_with_assignment(race_team, monkeypatch):
    from apps.groups.services import flow, members
    from apps.tasks.services import access

    selected, removal_started, read_lock_requested = Event(), Event(), Event()
    original, read_lock = flow.assign_for_task, access.lock_groups_read

    def held_assignment(*args, **kwargs):
        result = original(*args, **kwargs)
        selected.set()
        assert removal_started.wait(timeout=10)
        return result

    def observed_read_lock():
        read_lock_requested.set()
        return read_lock()

    def remove():
        assert selected.wait(timeout=10)
        removal_started.set()
        members.remove_member(race_team[1][0], race_team[0], race_team[1][1])
        return "removed"

    monkeypatch.setattr(flow, "assign_for_task", held_assignment)
    monkeypatch.setattr(access, "lock_groups_read", observed_read_lock)
    task, result = _parallel(lambda: _create(race_team), remove)
    assert read_lock_requested.is_set()
    assert result == "removed" and task.assignee_id == race_team[1][1].pk
    assert not race_team[0].members.filter(user=race_team[1][1]).exists()
    task.refresh_from_db()
    assert task.assignee_id == race_team[1][1].pk
    monkeypatch.setattr(flow, "assign_for_task", original)
    assert _create(race_team).assignee_id == race_team[1][2].pk
