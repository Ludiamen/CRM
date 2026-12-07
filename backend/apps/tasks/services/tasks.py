"""Создание, правка, статусы и удаление задач (срез 009, T-9203; FR-674…679, FR-694, FR-695).

Все проверки — службы: текст, срок-дата, состав, права (`access`). Изменения пишутся в журнал «было/стало»
(`core.AuditEvent`), `updated_at` обновляется; «Готово» ставит `completed_at` и снимает напоминания, возврат —
снимает `completed_at`. Удаление мягкое: минимальный снимок без названия, описания и комментариев.
"""
import datetime

from django.db import transaction
from django.utils import timezone

from apps.core.models import UserKind
from apps.core.services import audit
from apps.core.widgets import moscow_today
from apps.tasks.models import Task, TaskComment, TaskMember
from apps.tasks.services import access
from apps.tasks.services.errors import TasksError

TITLE_MAX, DESCRIPTION_MAX = 300, 10_000
EDITABLE = ("title", "description", "deadline", "assignee", "members", "category", "plan_column", "group")


def _clean_title(value) -> str:
    title = (value or "").strip()
    if not 1 <= len(title) <= TITLE_MAX:
        raise TasksError("title_range", "title")
    return title


def _clean_description(value) -> str:
    text = value or ""
    if len(text) > DESCRIPTION_MAX:
        raise TasksError("description_long", "description")
    return text


def _clean_deadline(value, *, allow_past: bool = False) -> datetime.date | None:
    if value in (None, ""):
        return None
    if isinstance(value, str):
        parsed = None
        for fmt in ("%Y-%m-%d", "%d.%m.%Y"):
            try:
                parsed = datetime.datetime.strptime(value, fmt).date()
                break
            except ValueError:
                continue
        if parsed is None:
            raise TasksError("deadline_past", "deadline")
        value = parsed
    if not isinstance(value, datetime.date):
        raise TasksError("deadline_past", "deadline")
    if not allow_past and value < moscow_today():
        raise TasksError("deadline_past", "deadline")
    return value


def _active(user, code: str, field: str):
    if user is None or getattr(user, "state", None) == "dismissed":
        raise TasksError(code, field)
    return user


def _members(task, users, *, assignee, observers=()) -> list[TaskMember]:
    """Проверить состав: действующие, без повторов и без исполнителя."""
    seen: set[int] = set()
    result = []
    for user in list(users or ()) + list(observers or ()):
        _active(user, "member_dismissed", "members")
        if getattr(user, "kind", None) != UserKind.EMPLOYEE:
            raise TasksError("member_guest", "members")
        if user.pk == assignee.pk:
            raise TasksError("member_is_assignee", "members")
        if user.pk in seen:
            raise TasksError("member_duplicate", "members")
        seen.add(user.pk)
        role = TaskMember.Role.OBSERVER if user in observers else TaskMember.Role.COEXECUTOR
        result.append(TaskMember(task=task, user=user, role=role))
    return result


def _allowed_assignee(actor, assignee, *, ticket_number=None, assignee_authorized=False) -> None:
    authorized = False
    if assignee_authorized and ticket_number:
        from apps.core import extensions
        providers = extensions.registered("ticket_task_seed")
        seed = providers[0](actor, ticket_number) if providers else None
        authorized = (seed is not None and getattr(seed.get("assignee"), "pk", None) == assignee.pk
                      and getattr(assignee, "state", None) != "dismissed")
    if not authorized and not access.can_set_task(actor, assignee):
        raise TasksError("assignee_forbidden", "assignee")


def _collab_for(actor, collab, assignee=None):
    """Живая коллаба, участником которой является автор; гость без коллабы не создаёт задач (FR-1194)."""
    if collab in (None, ""):
        if getattr(actor, "kind", None) == UserKind.GUEST:
            raise TasksError("tasks_forbidden")
        return None
    from apps.collabs.models import Collab, CollabMember

    try:
        collab_pk = collab.pk if getattr(collab, "pk", None) else int(collab)
    except (TypeError, ValueError):
        raise TasksError("collab_missing", "collab") from None
    row = Collab.objects.filter(pk=collab_pk, deleted_at__isnull=True).first()
    if row is None or not CollabMember.objects.filter(collab=row, user=actor).exists():
        raise TasksError("collab_missing", "collab")
    if assignee is not None and not CollabMember.objects.filter(collab=row, user=assignee).exists():
        raise TasksError("assignee_forbidden", "assignee")
    return row


def _group_for(actor, group, *, lock=False):
    """Группа для задачи: активная, не архивная, actor — участник с `groups.use`."""
    if group in (None, ""):
        return None
    from apps.groups.models import Group
    from apps.groups.services import access as group_access

    try:
        group_pk = group.pk if getattr(group, "pk", None) else int(group)
    except (TypeError, ValueError):
        raise TasksError("group_missing", "group") from None
    group = Group.objects.filter(pk=group_pk).first()
    query = Group.objects.select_for_update() if lock else Group.objects
    group = query.filter(pk=group.pk).first() if group is not None else None
    if group is None or group.deleted_at is not None:
        raise TasksError("group_missing", "group")
    if group.archived_at is not None:
        raise TasksError("group_archived", "group")
    if not group_access.is_member(actor, group):
        raise TasksError("group_member_required", "group")
    return group


@transaction.atomic
def create(actor, *, title, description="", deadline=None, assignee, members=(), category=None,
           plan_column=None, assignee_authorized=False, ticket_number=None, group=None, collab=None,
           suppress_notification=False, past_deadline_ok=False, flow_authorized=False,
           observers=(), source_type="", source_id=None) -> Task:
    """Создать задачу; проверки текста, срока, исполнителя, состава и прав.

    `suppress_notification` и `past_deadline_ok` — только для планового создания
    по шаблону: форма и HTTP их не передают; уведомление ставит планировщик.
    `collab` — задача коллабы: исполнителем может быть любой её участник,
    включая гостя, а группа туда не входит (FR-1194).
    """
    collab = _collab_for(actor, collab)
    if collab is not None:
        if group not in (None, ""):
            raise TasksError("collab_group_conflict", "group")
        group = None
    if group not in (None, ""):
        access.lock_groups_read()
    group = _group_for(actor, group, lock=True)
    # Флаг не является разрешением на произвольное назначение: основание
    # возникает только из включённого потока проверенной группы.
    flow_authorized, fallback = False, False
    if group is not None:
        from apps.groups.services import flow as group_flow

        settings = group_flow.settings_for(group)["flow"]
        if settings is not None and settings.enabled:
            from apps.core.services import permissions
            from apps.tasks.services import flow

            if "tasks.use" not in permissions.permissions_of(actor, fresh=True):
                raise TasksError("tasks_forbidden")
            assignee, fallback, deadline = flow.apply(group, actor, deadline=deadline)
            assignee = group_flow.active_member(group, assignee)
            if assignee is None:
                raise TasksError("flow_no_assignee", "assignee")
            flow_authorized = True
            members = [user for user in members or () if user.pk != assignee.pk]
            observers = [user for user in observers or () if user.pk != assignee.pk]
    if collab is None and not flow_authorized:
        _allowed_assignee(actor, assignee, ticket_number=ticket_number,
                          assignee_authorized=assignee_authorized)
        _active(assignee, "assignee_dismissed", "assignee")
        if getattr(assignee, "kind", None) != UserKind.EMPLOYEE:
            raise TasksError("assignee_guest", "assignee")
    elif collab is not None:
        _active(assignee, "assignee_dismissed", "assignee")
        _collab_for(actor, collab, assignee)
    now = timezone.now()
    task = Task.objects.create(
        title=_clean_title(title), description=_clean_description(description),
        deadline=_clean_deadline(deadline, allow_past=past_deadline_ok), author=actor, assignee=assignee,
        status=Task.Status.NEW, category=category, plan_column=plan_column, group=group, collab=collab,
        source_type=source_type or "", source_id=source_id if source_type else None,
        created_at=now, updated_at=now)
    task.ticket_number = ticket_number
    if ticket_number is not None:
        task.save(update_fields=["ticket_number"])
    TaskMember.objects.bulk_create(_members(task, members, assignee=assignee, observers=observers))
    # Для уведомления этапа 5; это результат создания, а не новое поле БД.
    task.flow_fallback = fallback
    audit.record("tasks.created", actor=actor, object_type="tasks.task", object_id=task.pk,
                 after={"title": task.title, "assignee": assignee.display_name,
                        "deadline": _iso(task.deadline)})
    if flow_authorized:
        audit.record("tasks.flow_distributed", actor=actor, object_type="tasks.task", object_id=task.pk,
                     after={"group": group.pk, "mode": settings.mode,
                            "assignee": assignee.pk, "fallback": fallback})
    from . import events as task_events

    task_events.task_created(task)
    if task.deadline is not None:
        from apps.tasks.services import reminders

        reminders.plan(task)
    if not suppress_notification:
        from apps.tasks.services import notify_rules
        from apps.tasks import tasks as jobs

        jobs.notify(task, "tasks.assigned", [user for user in notify_rules.targets(task, "assigned")
                                             if user.pk != actor.pk])
        if fallback:
            jobs.notify(task, "tasks.flow_no_assignee", [group.owner])
    return task


@transaction.atomic
def create_subtask(actor, parent_id, *, title, assignee, description="", deadline=None, members=()) -> Task:
    parent = Task.objects.select_for_update().filter(pk=parent_id, deleted_at__isnull=True).first()
    if parent is None or not access.visible(actor, parent):
        raise TasksError("task_parent_missing")
    if not access.can_edit_fields(actor, parent):
        raise TasksError("edit_forbidden")

    child = create(actor, title=title, assignee=assignee, description=description,
                   deadline=deadline, members=members)
    child.parent = parent
    child.save(update_fields=["parent"])
    audit.record("tasks.subtask_linked", actor=actor, object_type="tasks.subtask_link", object_id=child.pk,
                 before={"parent_id": None}, after={"parent_id": parent.pk})
    return child


def _iso(day) -> str:
    return day.isoformat() if day else ""


@transaction.atomic
def update(actor, task, **fields) -> Task:
    """Изменить поля задачи; неизвестные ключи игнорируются, журнал — по фактическим изменениям."""
    from apps.tasks.services import time_entries as _time

    # Смена исполнителя или состава может отзывать доступ: исключительный режим
    # ключа берётся до строк, чтобы не повышать разделяемый позже (T-19007).
    _time._advisory(not ({"assignee", "members", "group"} & set(fields)))
    if "group" in fields:
        access.lock_groups_write()
    else:
        access.lock_groups_read()
    target_group = _group_for(actor, fields["group"], lock=True) if "group" in fields else None
    task.refresh_from_db(from_queryset=Task.objects.select_for_update())
    old_group_id = task.group_id
    if not access.can_edit_fields(actor, task):
        raise TasksError("edit_forbidden", "title")
    changes = {key: value for key, value in fields.items() if key in EDITABLE}
    before, after = {}, {}
    if "title" in changes:
        title = _clean_title(changes["title"])
        if title != task.title:
            before["title"], after["title"] = task.title, title
            task.title = title
    if "description" in changes:
        description = _clean_description(changes["description"])
        if description != task.description:
            before["description"], after["description"] = task.description, description
            task.description = description
    if "deadline" in changes:
        deadline = _clean_deadline(changes["deadline"])
        if deadline != task.deadline:
            before["deadline"], after["deadline"] = _iso(task.deadline), _iso(deadline)
            task.deadline = deadline
    removed_assignee = None
    removed_members = []
    if "assignee" in changes:
        assignee = changes["assignee"]
        _active(assignee, "assignee_dismissed", "assignee")
        if task.collab_id is not None:
            from apps.collabs.models import CollabMember

            if not CollabMember.objects.filter(collab_id=task.collab_id, user=assignee).exists():
                raise TasksError("assignee_forbidden", "assignee")
        elif getattr(assignee, "kind", None) != UserKind.EMPLOYEE:
            raise TasksError("assignee_guest", "assignee")
        if assignee.pk != task.assignee_id:
            if task.collab_id is None:
                _allowed_assignee(actor, assignee)
            before["assignee"], after["assignee"] = task.assignee.display_name, assignee.display_name
            removed_assignee = task.assignee_id
            task.assignee = assignee
    group_changed = False
    if "group" in changes:
        if target_group is not None and target_group.pk != task.group_id:
            before["group"] = task.group.title if task.group_id else ""
            after["group"] = target_group.title
            task.group = target_group
            group_changed = True
        elif target_group is None and task.group_id is not None:
            before["group"] = task.group.title
            after["group"] = ""
            task.group = None
            group_changed = True
    if "category" in changes:
        category = changes["category"]
        if getattr(category, "pk", None) != task.category_id:
            before["category"] = task.category.title if task.category_id else ""
            after["category"] = category.title if category else ""
            task.category = category
    if "plan_column" in changes:
        column = changes["plan_column"]
        if getattr(column, "pk", None) != task.plan_column_id:
            before["plan_column"] = task.plan_column.title if task.plan_column_id else ""
            after["plan_column"] = column.title if column else ""
            task.plan_column = column
    if "members" in changes:
        members = list(changes["members"] or ())
        wanted = {user.pk for user in members}
        current = {row.user_id: row for row in task.members.filter(role=TaskMember.Role.COEXECUTOR)}
        if wanted != set(current):
            removed_members.extend(set(current) - wanted)
            _active_members = _members(task, members, assignee=task.assignee)
            before["members"] = sorted(row.user.full_name for row in current.values())
            after["members"] = sorted(row.user.full_name for row in _active_members)
            task.members.filter(role=TaskMember.Role.COEXECUTOR).delete()
            TaskMember.objects.bulk_create(_active_members)
    if after:
        task.updated_at = timezone.now()
        task.save()
        event = audit.record("tasks.changed", actor=actor, object_type="tasks.task", object_id=task.pk,
                             before=before, after=after)
        from . import events as task_events

        task_events.task_field_changed(task, changed=list(after), audit_id=event.pk)
    if {"deadline", "assignee", "members"} & set(after):
        from apps.tasks.services import reminders

        reminders.plan(task)
    if removed_members:
        from apps.tasks.services import time_entries as time_service

        # Явное исключение закрывает таймер при любых оставшихся ролях.
        time_service.close_task_timers(task, user_ids=removed_members, force=True)
        time_service.record_revocation(removed_members, task_ids=[task.pk])
    if removed_assignee:
        from apps.tasks.services import time_entries as time_service

        # Прежний исполнитель может сохранить доступ: закрываем только утративших его,
        # а изменённую задачу передаём явно, чтобы заявку получил и её руководитель.
        time_service.record_revocation([removed_assignee], task_ids=[task.pk])
        time_service.close_lost_access(task, [removed_assignee])
    if group_changed and old_group_id is not None:
        from apps.groups.models import GroupMember
        from apps.tasks.services import time_entries as time_service

        lost = list(GroupMember.objects.filter(group_id=old_group_id).values_list("user_id", flat=True))
        if lost:
            time_service.record_revocation(lost, task_ids=[task.pk])
            for user_id in lost:
                from apps.core.models import User
                user = User.objects.filter(pk=user_id).first()
                if user is not None:
                    time_service.close_lost_access(task, [user_id])
    return task


@transaction.atomic
def change_status(actor, task, status) -> Task:
    """Сменить статус; «Готово» ставит `completed_at` и снимает напоминания."""
    from apps.tasks.services import time_entries as _time

    _time._advisory(True)
    access.lock_groups_read()
    task = Task.objects.select_for_update().get(pk=task.pk)
    if status not in Task.Status.values:
        raise TasksError("status_invalid", "status")
    if not access.can_change_status(actor, task):
        raise TasksError("status_forbidden", "status")
    if status == task.status:
        return task
    before = task.status
    task.status = status
    task.completed_at = timezone.now() if status == Task.Status.DONE else None
    task.updated_at = timezone.now()
    task.save(update_fields=["status", "completed_at", "updated_at"])
    event = audit.record("tasks.changed", actor=actor, object_type="tasks.task", object_id=task.pk,
                         before={"status": before}, after={"status": status})
    from . import events as task_events

    task_events.task_status_changed(task, before=before, after=status, audit_id=event.pk)
    if status == Task.Status.DONE:
        from apps.tasks.services import reminders, time_entries as time_service

        time_service.close_task_timers(task, force=True)
        reminders.cancel_all(task, reason="done")
    return task


@transaction.atomic
def soft_delete(actor, task) -> Task:
    """Мягко удалить задачу: `deleted_at`, снятие напоминаний и минимальный снимок в журнале."""
    from apps.tasks.services import time_entries as _time

    _time._advisory(True)
    access.lock_groups_read()
    locked = Task.objects.select_for_update().filter(pk=task.pk).first()
    if locked is None or not access.can_delete(actor, locked):
        raise TasksError("delete_forbidden", "confirm")
    now = timezone.now()
    task.deleted_at = now
    task.updated_at = now
    task.save(update_fields=["deleted_at", "updated_at"])
    from apps.tasks.services import reminders

    from apps.tasks.services import time_entries as time_service

    time_service.close_task_timers(locked, force=True)
    reminders.cancel_all(task, reason="deleted")
    audit.record("tasks.deleted", actor=actor, object_type="tasks.task", object_id=task.pk,
                 after={"number": task.pk, "author": locked.author.display_name,
                        "assignee": locked.assignee.display_name, "status": locked.status})
    return task


def feed(task) -> list[dict]:
    """Лента карточки: журнал по объекту и комментарии, от старых к новым (FR-693)."""
    events = list(audit.AuditEvent.objects.filter(object_type="tasks.task", object_id=str(task.pk)).order_by("at", "id"))
    comments = list(TaskComment.objects.filter(task=task).select_related("author").order_by("created_at", "pk"))
    return [{"kind": "event", "event": event} for event in events] + [
        {"kind": "comment", "comment": comment} for comment in comments]
