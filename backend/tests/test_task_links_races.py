"""SPEC-023: реальные отдельные соединения, барьеры и атомарные исходы."""
import importlib
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.db import connection, connections, transaction

from tests import support, support_tasks as helpers


@pytest.fixture
def unlocked(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock():
        users, groups = [], []

        def user():
            row = helpers.staff_user()
            users.append(row.pk)
            return row

        yield user, groups
        # Audit is append-only for app role: cleanup only via owner alias.
        with transaction.atomic(using="migrate"):
            support.model("tasks.Task").objects.using("migrate").filter(author_id__in=users).delete()
            support.model("notify.Notification").objects.using("migrate").filter(user_id__in=users).delete()
            support.model("core.AuditEvent").objects.using("migrate").filter(actor_id__in=users).delete()
            support.model("groups.Group").objects.using("migrate").filter(pk__in=groups).delete()
            support.model("core.User").objects.using("migrate").filter(pk__in=users).delete()


def links():
    return importlib.import_module("apps.tasks.services.links")


def race(*calls):
    barrier = Barrier(len(calls))

    def run(call):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '10s'")
                cursor.execute("SELECT pg_backend_pid()")
                pid = cursor.fetchone()[0]
            barrier.wait(timeout=10)
            try:
                call()
                return pid, "ok"
            except Exception as exc:  # outcome asserts reject unexpected DB/thread errors
                return pid, getattr(exc, "code", type(exc).__name__)
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        futures = [pool.submit(run, call) for call in calls]
        results = [future.result(timeout=30) for future in futures]
    assert len({pid for pid, _ in results}) == len(calls)
    return [result for _, result in results]


def world(unlocked, count=2, grouped=False):
    from apps.groups.services import groups

    new_user, tracked_groups = unlocked
    actor = new_user()
    group = groups.create(actor, title=f"Гонка связей {actor.pk}") if grouped else None
    if group:
        tracked_groups.append(group.pk)
    tasks = [helpers.make_task(author=actor, group=group) for _ in range(count)]
    return actor, group, tasks


def count_events(actor, action):
    return support.model("core.AuditEvent").objects.filter(actor=actor, action=action).count()


def assert_acyclic(tasks):
    pairs = list(support.model("tasks.TaskLink").objects.filter(task__in=tasks)
                 .values_list("task_id", "depends_on_id"))
    for task in tasks:
        pending, seen = [b for a, b in pairs if a == task.pk], set()
        while pending:
            node = pending.pop()
            assert node != task.pk
            if node not in seen:
                seen.add(node)
                pending.extend(b for a, b in pairs if a == node)


def test_concurrent_forward_and_reverse_one_survives(unlocked):
    actor, _, tasks = world(unlocked)
    a, b = tasks
    outcomes = race(lambda: links().create_link(actor, a, b),
                    lambda: links().create_link(actor, b, a))
    assert sorted(outcomes) == ["link_reverse", "ok"], outcomes
    assert count_events(actor, "tasks.link_created") == 1
    assert support.model("tasks.TaskLink").objects.count() == 1
    assert_acyclic(tasks)


def test_long_cycle_disjoint_ends_one_survives(unlocked):
    actor, _, tasks = world(unlocked, count=4)
    a, b, c, d = tasks
    links().create_link(actor, b, c)
    links().create_link(actor, d, a)
    outcomes = race(lambda: links().create_link(actor, a, b),
                    lambda: links().create_link(actor, c, d))
    assert sorted(outcomes) == ["link_cycle", "ok"], outcomes
    assert count_events(actor, "tasks.link_created") == 3
    assert support.model("tasks.TaskLink").objects.count() == 3
    assert_acyclic(tasks)


def test_two_same_direction_one_survives(unlocked):
    actor, _, tasks = world(unlocked)
    a, b = tasks
    outcomes = race(lambda: links().create_link(actor, a, b),
                    lambda: links().create_link(actor, a, b))
    assert sorted(outcomes) == ["link_duplicate", "ok"], outcomes
    assert count_events(actor, "tasks.link_created") == 1
    assert support.model("tasks.TaskLink").objects.count() == 1
    assert_acyclic(tasks)


def test_archive_vs_create_one_outcome(unlocked):
    from apps.groups.services import groups

    actor, group, tasks = world(unlocked, grouped=True)
    a, b = tasks
    outcomes = race(lambda: groups.archive(actor, group), lambda: links().create_link(actor, a, b))
    assert outcomes[0] == "ok" and outcomes[1] in ("ok", "group_archived"), outcomes
    group.refresh_from_db()
    assert group.archived_at is not None
    expected = int(outcomes[1] == "ok")
    assert count_events(actor, "tasks.link_created") == expected
    assert support.model("tasks.TaskLink").objects.count() == expected
    from apps.tasks.services.errors import TasksError
    with pytest.raises(TasksError, match="архив"):
        links().create_link(actor, a, b)


@pytest.mark.parametrize("end", [0, 1])
def test_soft_delete_both_ends_one_outcome(unlocked, end):
    from apps.tasks.services import tasks as task_service

    actor, _, tasks = world(unlocked)
    a, b = tasks
    outcomes = race(lambda: task_service.soft_delete(actor, tasks[end]),
                    lambda: links().create_link(actor, a, b))
    assert outcomes[0] == "ok" and outcomes[1] in ("ok", "link_task_missing"), outcomes
    expected = int(outcomes[1] == "ok")
    assert support.model("tasks.TaskLink").objects.count() == expected
    assert count_events(actor, "tasks.link_created") == expected
    assert list(links().visible_links(actor, a)) == []
    assert list(links().visible_links(actor, b)) == []
    from apps.tasks.services.errors import TasksError
    with pytest.raises(TasksError) as caught:
        links().create_link(actor, a, b)
    assert caught.value.code == "link_task_missing"


def test_membership_revocation_vs_create_one_outcome(unlocked):
    """Групповая видимость не даёт правки полей; отзыв не обходит права обеих."""
    from apps.groups.services import members

    actor, group, tasks = world(unlocked, grouped=True)
    member = unlocked[0]()
    members.join(member, group)
    a, b = tasks
    outcomes = race(lambda: members.remove_member(actor, group, member),
                    lambda: links().create_link(member, a, b))
    assert outcomes[0] == "ok" and outcomes[1] in ("link_forbidden", "link_task_missing"), outcomes
    assert not group.members.filter(user=member).exists()
    assert not support.model("tasks.TaskLink").objects.exists()
    assert count_events(member, "tasks.link_created") == 0


def test_delete_vs_archive_one_outcome(unlocked):
    from apps.groups.services import groups

    actor, group, tasks = world(unlocked, grouped=True)
    a, b = tasks
    link = links().create_link(actor, a, b)
    outcomes = race(lambda: groups.archive(actor, group), lambda: links().delete_link(actor, link))
    assert outcomes[0] == "ok" and outcomes[1] in ("ok", "group_archived"), outcomes
    assert support.model("tasks.TaskLink").objects.filter(pk=link.pk).exists() == (outcomes[1] != "ok")
    assert count_events(actor, "tasks.link_deleted") == int(outcomes[1] == "ok")


def test_delete_vs_create_one_outcome(unlocked):
    actor, _, tasks = world(unlocked)
    a, b = tasks
    link = links().create_link(actor, a, b)
    outcomes = race(lambda: links().delete_link(actor, link), lambda: links().create_link(actor, a, b))
    assert outcomes[0] == "ok" and outcomes[1] in ("ok", "link_duplicate"), outcomes
    assert count_events(actor, "tasks.link_deleted") == 1
    assert count_events(actor, "tasks.link_created") == 1 + int(outcomes[1] == "ok")
    assert support.model("tasks.TaskLink").objects.count() == int(outcomes[1] == "ok")
    assert_acyclic(tasks)
