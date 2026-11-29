from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from django.db import connection, connections, transaction

from apps.core.models import AuditEvent
from apps.tasks.models import Task
from apps.tasks.services import card, tasks
from apps.tasks.services.errors import TasksError
from tests.support_tasks import add_member, make_task, staff_user

@pytest.mark.django_db
def test_observer_cannot_create_even_for_self():
    parent = make_task()
    observer = staff_user()
    add_member(parent, observer, role="observer")

    with pytest.raises(TasksError):
        tasks.create_subtask(observer, parent.pk, title="Подзадача", assignee=observer)

    assert not parent.subtasks.exists()


@pytest.mark.django_db
def test_assignment_rules_apply():
    parent = make_task()
    outsider = staff_user()

    with pytest.raises(TasksError) as error:
        tasks.create_subtask(parent.author, parent.pk, title="Подзадача", assignee=outsider)

    assert error.value.code == "assignee_forbidden"
    assert not parent.subtasks.exists()


@pytest.mark.django_db
def test_child_can_be_parent():
    parent = make_task()
    actor = parent.author
    child = tasks.create_subtask(actor, parent.pk, title="Подзадача", assignee=actor)
    grandchild = tasks.create_subtask(actor, child.pk, title="Следующий уровень", assignee=actor)

    assert child.parent_id == parent.pk
    assert grandchild.parent_id == child.pk
    assert card.visible_relations(actor, parent) == (None, [child])


@pytest.mark.django_db
def test_statuses_independent():
    parent = make_task()
    actor = parent.author
    child = tasks.create_subtask(actor, parent.pk, title="Подзадача", assignee=actor)

    tasks.change_status(actor, parent, "done")
    child.refresh_from_db()
    assert child.status == "new"
    tasks.change_status(actor, parent, "new")
    tasks.change_status(actor, child, "done")
    parent.refresh_from_db()
    assert parent.status == "new"


@pytest.mark.django_db
def test_parent_deleted_before_create_is_rejected():
    parent = make_task()
    actor = parent.author
    tasks.soft_delete(actor, parent)

    with pytest.raises(TasksError):
        tasks.create_subtask(actor, parent.pk, title="Подзадача", assignee=actor)

    assert not parent.subtasks.exists()


@pytest.mark.django_db
def test_relations_filter_both_directions():
    parent = make_task()
    child = make_task(parent=parent)
    deleted = make_task(author=parent.author, parent=parent)
    tasks.soft_delete(parent.author, deleted)

    assert card.visible_relations(parent.author, parent) == (None, [])
    assert card.visible_relations(child.author, child) == (None, [])
    add_member(child, parent.author, role="observer")
    add_member(parent, child.author, role="observer")
    assert card.visible_relations(parent.author, parent) == (None, [child])
    assert card.visible_relations(child.author, child) == (parent, [])


@pytest.mark.django_db
def test_relations_query_count_does_not_grow_with_children(django_assert_max_num_queries):
    parent = make_task()
    children = [make_task(author=parent.author, parent=parent) for _ in range(6)]

    with django_assert_max_num_queries(6):
        actual = card.visible_relations(parent.author, parent)

    assert actual == (None, children)


@pytest.mark.django_db
def test_relation_audit_persists_outside_task_feed():
    parent = make_task()
    actor = parent.author
    child = tasks.create_subtask(actor, parent.pk, title="Подзадача", assignee=actor)

    event = AuditEvent.objects.get(action="tasks.subtask_linked", object_type="tasks.subtask_link",
                                   object_id=str(child.pk))
    assert event.before == {"parent_id": None}
    assert event.after == {"parent_id": parent.pk}
    assert not AuditEvent.objects.filter(action=event.action, object_type="tasks.task").exists()


@pytest.mark.django_db
def test_create_side_effects_do_not_expose_parent(monkeypatch):
    from apps.core import events as bus
    from apps.tasks import tasks as jobs
    from apps.tasks.services import reminders
    from django.utils import timezone

    parent = make_task()
    actor = parent.author
    notices = []
    planned = []
    emitted = []
    monkeypatch.setattr(jobs, "notify", lambda task, code, users: notices.append((task.pk, code, list(users))))
    monkeypatch.setattr(reminders, "plan", lambda task: planned.append((task.pk, task.parent_id)))
    monkeypatch.setattr(bus, "publish", lambda event, **data: emitted.append((event, data)))

    child = tasks.create_subtask(actor, parent.pk, title="Подзадача", assignee=actor,
                                 deadline=timezone.localdate() + timezone.timedelta(days=2))

    assert planned == [(child.pk, None)]
    assert notices == [(child.pk, "tasks.assigned", [])]
    assert emitted == [("tasks.task_created", {
        "id": child.pk, "author_id": actor.pk, "event_id": f"task-created:{child.pk}",
    })]


@pytest.mark.parametrize("delete_first", [True, False])
def test_create_and_delete_lock_parent(delete_first, django_db_setup, django_db_blocker):
    with django_db_blocker.unblock():
        parent = make_task()
        actor = parent.author
        started = Event()

        def create():
            return tasks.create_subtask(actor, parent.pk, title="Подзадача", assignee=actor)

        def delete():
            return tasks.soft_delete(actor, parent)

        first, second = (delete, create) if delete_first else (create, delete)

        def run_second():
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SET lock_timeout = '5s'")
                started.set()
                return second()
            finally:
                connections.close_all()

        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                with transaction.atomic():
                    result = first()
                    pending = pool.submit(run_second)
                    assert started.wait(5)
                if delete_first:
                    with pytest.raises(TasksError) as error:
                        pending.result(timeout=10)
                    assert error.value.code == "task_parent_missing"
                    assert not parent.subtasks.exists()
                else:
                    pending.result(timeout=10)
                    assert list(parent.subtasks.values_list("pk", flat=True)) == [result.pk]
            assert Task.objects.get(pk=parent.pk).deleted_at is not None
        finally:
            with transaction.atomic(using="migrate"):
                task_ids = Task.objects.using("migrate").filter(author=actor).values_list("pk", flat=True)
                AuditEvent.objects.using("migrate").filter(
                    object_type__in=("tasks.task", "tasks.subtask_link"),
                    object_id__in=[str(pk) for pk in task_ids],
                ).delete()
                Task.objects.using("migrate").filter(author=actor).delete()
                type(actor).objects.using("migrate").filter(pk=actor.pk).delete()
