"""SPEC-022/NFR-778: запуск с чек-листом против архива, состава и владения."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta, time
from threading import Barrier, Event
from uuid import uuid4

import pytest
from django.db import connections, transaction

from tests import support, support_tasks
from tests.test_task_flow_templates import START


@pytest.fixture
def race_template(django_db_setup, django_db_blocker, monkeypatch):
    from apps.tasks.services import templates, template_runs, template_recurrence
    with django_db_blocker.unblock():
        users = [support_tasks.staff_user(full_name=name) for name in ("Владелец", "Альфа", "Бета")]
        group = support.model("groups.Group").objects.create(title=f"Шаблон {uuid4().hex}", owner=users[0])
        for i, user in enumerate(users):
            support.model("groups.GroupMember").objects.create(
                group=group, user=user, role="owner" if i == 0 else "member")
        flow = support.model("groups.TaskFlow").objects.create(group=group, enabled=True, workdays=2)
        template = templates.save_template(users[0], title="Гонка шаблона", assignee=users[0],
                                           checklist_data=[{"title": "Список", "items": ["Пункт"]}])
        support.model("tasks.TaskTemplate").objects.filter(pk=template.pk).update(group=group)
        monkeypatch.setattr(template_runs, "_now", lambda: START - timedelta(days=1))
        schedule = template_runs.save_schedule(users[0], template.pk, rule=template_recurrence.Rule(
            start_date=START.date(), at=time(9), frequency="daily"))
        try:
            yield group, users, flow, template, schedule
        finally:
            ids = [user.pk for user in users]
            with transaction.atomic(using="migrate"):
                support.model("tasks.TaskTemplate").objects.using("migrate").filter(pk=template.pk).delete()
                support.model("tasks.Task").objects.using("migrate").filter(author_id__in=ids).delete()
                support.model("notify.Notification").objects.using("migrate").filter(user_id__in=ids).delete()
                support.model("core.AuditEvent").objects.using("migrate").filter(actor_id__in=ids).delete()
                support.model("groups.Group").objects.using("migrate").filter(pk=group.pk).delete()
                support.model("core.User").objects.using("migrate").filter(pk__in=ids).delete()


def race_change(team, monkeypatch, operation):
    from apps.groups.services import groups, members
    from apps.tasks.services import templates, template_runs
    group, users, flow, _, schedule = team
    copying, changing = Event(), Event()
    original = templates.copy_checklists
    def held_copy(*args):
        copying.set()
        assert changing.wait(timeout=10)
        return original(*args)
    monkeypatch.setattr(templates, "copy_checklists", held_copy)
    def change():
        assert copying.wait(timeout=10)
        changing.set()
        if operation == "archive":
            groups.archive(users[0], group)
        elif operation == "remove":
            members.remove_member(users[0], group, users[1])
        else:
            groups.transfer_owner(users[0], group, users[2])
        return "changed"
    def run(call):
        try:
            return call()
        finally:
            connections.close_all()
    with ThreadPoolExecutor(max_workers=2) as pool:
        tick = pool.submit(run, lambda: template_runs._run_one(schedule.pk, START))
        mutation = pool.submit(run, change)
        assert tick.result(timeout=20) == 1
        assert mutation.result(timeout=20) == "changed"
    task = schedule.runs.get(result="created").task
    assert (task.group_id, task.assignee_id) == (group.pk, users[1].pk)
    assert task.checklists.get().items.get().title == "Пункт"
    assert schedule.runs.count() == 1
    flow.refresh_from_db()
    assert flow.last_assignee_id == users[1].pk
    group.refresh_from_db()
    if operation == "archive":
        assert group.archived_at is not None
    elif operation == "remove":
        assert not group.members.filter(user=users[1]).exists()
    else:
        assert group.owner_id == users[2].pk


def test_template_run_with_checklist_vs_archive(race_template, monkeypatch):
    race_change(race_template, monkeypatch, "archive")


def test_template_run_vs_member_removal(race_template, monkeypatch):
    race_change(race_template, monkeypatch, "remove")


def test_template_run_vs_owner_transfer(race_template, monkeypatch):
    race_change(race_template, monkeypatch, "transfer")


def test_parallel_ticks_one_schedule_with_flow_no_duplicate(race_template):
    """Два независимых соединения обрабатывают один и тот же момент расписания."""
    from apps.tasks.services import template_runs
    group, users, flow, _, schedule = race_template
    barrier = Barrier(2)
    def tick():
        try:
            barrier.wait(timeout=10)
            return template_runs._run_one(schedule.pk, START)
        finally:
            connections.close_all()
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(tick) for _ in range(2)]
        assert sorted(future.result(timeout=20) for future in futures) == [0, 1]
    assert group.tasks.count() == 1
    assert schedule.runs.count() == 1
    assert schedule.runs.get().task.assignee_id == users[1].pk
    schedule.refresh_from_db()
    flow.refresh_from_db()
    assert (schedule.processed_at, schedule.success_count) == (START, 1)
    assert flow.last_assignee_id == users[1].pk
