"""Изменения чек-листов задачи под блокировкой её строки."""
from django.db import transaction

from apps.core.services import audit
from apps.tasks.models import Task, TaskChecklist, TaskChecklistItem

from . import access
from .errors import TasksError


def _locked_task(actor, task_id, *, marking=False):
    access.lock_groups_read()
    task = Task.objects.select_for_update().filter(pk=task_id, deleted_at__isnull=True).first()
    if task is None or not access.visible(actor, task):
        raise TasksError("checklist_missing")
    if access.group_read_only(task):
        raise TasksError("group_archived")
    if not access.can_edit_fields(actor, task) and not (marking and actor.pk == task.assignee_id):
        raise TasksError("edit_forbidden")
    return task


def _checklist(task, checklist_id):
    checklist = task.checklists.filter(pk=checklist_id).first()
    if checklist is None:
        raise TasksError("checklist_missing")
    return checklist


def _item(task, item_id):
    item = TaskChecklistItem.objects.filter(pk=item_id, checklist__task=task).first()
    if item is None:
        raise TasksError("checklist_missing")
    return item


def _title(title):
    title = (title or "").strip()
    if not 1 <= len(title) <= 300:
        raise TasksError("checklist_title_range", "title")
    return title


def _record(actor, task, action, row, *, before=None, after=None):
    if isinstance(row, TaskChecklistItem):
        ids = {"checklist_id": row.checklist_id, "item_id": row.pk}
    else:
        ids = {"checklist_id": row.pk}
    audit.record(action, actor=actor, object_type="tasks.task", object_id=task.pk,
                 before=ids | before if before is not None else None,
                 after=ids | after if after is not None else None)


def _rename(actor, task, action, row, title):
    title = _title(title)
    if row.title != title:
        previous = row.title
        row.title = title
        row.save(update_fields=["title"])
        _record(actor, task, action, row, before={"title": previous}, after={"title": title})
    return row


@transaction.atomic
def create_checklist(actor, task_id, *, title):
    task = _locked_task(actor, task_id)
    row = task.checklists.create(title=_title(title))
    _record(actor, task, "tasks.checklist_created", row, after={"title": row.title})
    return row


@transaction.atomic
def rename_checklist(actor, task_id, checklist_id, *, title):
    task = _locked_task(actor, task_id)
    return _rename(actor, task, "tasks.checklist_renamed", _checklist(task, checklist_id), title)


@transaction.atomic
def delete_checklist(actor, task_id, checklist_id):
    task = _locked_task(actor, task_id)
    row = _checklist(task, checklist_id)
    _record(actor, task, "tasks.checklist_deleted", row, before={"title": row.title})
    row.delete()


@transaction.atomic
def add_item(actor, task_id, checklist_id, *, title):
    task = _locked_task(actor, task_id)
    row = _checklist(task, checklist_id).items.create(title=_title(title))
    _record(actor, task, "tasks.checklist_item_added", row, after={"title": row.title, "done": row.done})
    return row


@transaction.atomic
def rename_item(actor, task_id, item_id, *, title):
    task = _locked_task(actor, task_id)
    return _rename(actor, task, "tasks.checklist_item_renamed", _item(task, item_id), title)


@transaction.atomic
def delete_item(actor, task_id, item_id):
    task = _locked_task(actor, task_id)
    row = _item(task, item_id)
    _record(actor, task, "tasks.checklist_item_deleted", row, before={"title": row.title, "done": row.done})
    row.delete()


@transaction.atomic
def set_item_done(actor, task_id, item_id, *, done):
    task = _locked_task(actor, task_id, marking=True)
    row = _item(task, item_id)
    if row.done != done:
        previous = row.done
        row.done = done
        row.save(update_fields=["done"])
        _record(actor, task, "tasks.checklist_item_marked", row,
                before={"done": previous}, after={"done": done})
    return row
