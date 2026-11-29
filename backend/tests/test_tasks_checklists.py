from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from django.db import connection, connections, transaction

from apps.core.services.audit import AuditEvent
from apps.tasks.services.errors import TasksError
from tests.support_tasks import add_member, make_task, staff_user

@pytest.mark.django_db
@pytest.mark.parametrize("title", ["  ", "а" * 301])
def test_checklist_title_validation(title):
    from apps.tasks.services import checklists

    task = make_task()

    with pytest.raises(TasksError):
        checklists.create_checklist(task.author, task.pk, title=title)

    assert not task.checklists.exists()


@pytest.mark.django_db
def test_flat_items_in_insertion_order():
    from apps.tasks.services import checklists

    task = make_task()
    checklist = checklists.create_checklist(task.author, task.pk, title=" Список ")
    checklists.add_item(task.author, task.pk, checklist.pk, title="Я")
    checklists.add_item(task.author, task.pk, checklist.pk, title="А")

    assert checklist.title == "Список"
    assert list(checklist.items.values_list("title", flat=True)) == ["Я", "А"]


@pytest.mark.django_db
def test_item_wrong_task_is_hidden():
    from apps.tasks.services import checklists

    task = make_task()
    other = make_task(author=task.author)
    checklist = checklists.create_checklist(task.author, task.pk, title="Список")
    item = checklists.add_item(task.author, task.pk, checklist.pk, title="Пункт")

    with pytest.raises(TasksError):
        checklists.rename_item(task.author, other.pk, item.pk, title="Подмена")

    item.refresh_from_db()
    assert item.title == "Пункт"


@pytest.mark.django_db
def test_checklist_permissions_and_assignment_change():
    from apps.tasks.services import checklists, tasks

    previous, current, observer, coexecutor = [staff_user() for _ in range(4)]
    task = make_task(author=current, assignee=previous)
    add_member(task, observer, role="observer")
    add_member(task, coexecutor)
    checklist = checklists.create_checklist(current, task.pk, title="Список")
    item = checklists.add_item(current, task.pk, checklist.pk, title="Пункт")

    for viewer in (observer, coexecutor):
        with pytest.raises(TasksError, match="Нет права"):
            checklists.set_item_done(viewer, task.pk, item.pk, done=True)
    with pytest.raises(TasksError, match="Нет права"):
        checklists.delete_item(previous, task.pk, item.pk)
    assert checklists.set_item_done(previous, task.pk, item.pk, done=True).done

    tasks.update(current, task, assignee=current)

    with pytest.raises(TasksError):
        checklists.set_item_done(previous, task.pk, item.pk, done=False)
    assert not checklists.set_item_done(current, task.pk, item.pk, done=False).done


@pytest.mark.django_db
def test_duplicate_mark_audits_once():
    from apps.tasks.services import checklists

    task = make_task()
    checklist = checklists.create_checklist(task.author, task.pk, title="Список")
    item = checklists.add_item(task.author, task.pk, checklist.pk, title="Пункт")

    for _ in range(2):
        checklists.set_item_done(task.author, task.pk, item.pk, done=True)

    event = AuditEvent.objects.get(action="tasks.checklist_item_marked", object_type="tasks.task",
                                   object_id=str(task.pk))
    assert event.before == {"checklist_id": checklist.pk, "item_id": item.pk, "done": False}
    assert event.after == {"checklist_id": checklist.pk, "item_id": item.pk, "done": True}


@pytest.mark.django_db
def test_mark_all_keeps_task_status():
    from apps.tasks.services import checklists

    task = make_task(status="in_progress")
    checklist = checklists.create_checklist(task.author, task.pk, title="Список")
    item = checklists.add_item(task.author, task.pk, checklist.pk, title="Пункт")

    checklists.set_item_done(task.author, task.pk, item.pk, done=True)

    task.refresh_from_db()
    assert task.status == "in_progress"


@pytest.fixture
def committed_task(django_db_setup, django_db_blocker):
    # Запросы гонки идут под ролью приложения. Для уборки дописываемого
    # аудита нужен владелец схемы; общий TRUNCATE от роли приложения запрещён.
    with django_db_blocker.unblock():
        task = make_task()
        try:
            yield task
        finally:
            with transaction.atomic(using="migrate"):
                AuditEvent.objects.using("migrate").filter(
                    object_type="tasks.task", object_id=str(task.pk),
                ).delete()
                type(task).objects.using("migrate").filter(pk=task.pk).delete()
                type(task.author).objects.using("migrate").filter(pk=task.author_id).delete()


@pytest.mark.parametrize("delete_first", [True, False])
def test_delete_and_mark_cannot_restore_item(delete_first, committed_task):
    from apps.tasks.models import TaskChecklistItem
    from apps.tasks.services import checklists

    task = committed_task
    checklist = checklists.create_checklist(task.author, task.pk, title="Список")
    item = checklists.add_item(task.author, task.pk, checklist.pk, title="Пункт")
    started = Event()

    def mark():
        checklists.set_item_done(task.author, task.pk, item.pk, done=True)

    def delete():
        checklists.delete_checklist(task.author, task.pk, checklist.pk)

    first, second = (delete, mark) if delete_first else (mark, delete)

    def run_second():
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '5s'")
            started.set()
            second()
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            first()
            pending = pool.submit(run_second)
            assert started.wait(5)
        if delete_first:
            with pytest.raises(TasksError) as error:
                pending.result(timeout=10)
            assert error.value.code == "checklist_missing"
        else:
            pending.result(timeout=10)

    assert not TaskChecklistItem.objects.filter(pk=item.pk).exists()
