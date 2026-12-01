"""Учёт времени: записи, таймер, план и отзыв доступа (срез 019)."""
import math
from datetime import date, datetime, timedelta, timezone as dt_timezone
from zoneinfo import ZoneInfo

from django.db import connection, transaction
from django.db.models import Q, Sum
from django.utils import timezone

from apps.core.services import audit, permissions
from apps.core.widgets import moscow_today
from apps.tasks.models import Task, TimeClosureRequest, TimeEntry, TimerSlot

from . import access
from .errors import TasksError

MOSCOW = ZoneInfo("Europe/Moscow")
ACCESS_LOCK = 0x74_19_01  # ключ рекомендательной блокировки доступа
MAX_RETRIES = 3
MANUAL_MAX = 1440
WINDOW_DAYS = 6


def _advisory(shared=True):
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock_shared(%s)" if shared else
                       "SELECT pg_advisory_xact_lock(%s)", [ACCESS_LOCK])


def _use(actor):
    return permissions.permissions_of(actor, fresh=True)


def _require_use(actor):
    if "tasks.use" not in _use(actor):
        raise TasksError("tasks_forbidden")


def _locked_task(task_id):
    return Task.objects.select_for_update().filter(pk=task_id).first()


class _Retry(Exception):
    """Повторить попытку: состав блокировок изменился, нужен новый набор."""


def _lock_slots(user_ids, *, create=True):
    """Захватить слоты до строк записей времени; при `create` создать недостающие."""
    ids = sorted({int(pk) for pk in user_ids})
    if create:
        for user_id in ids:
            TimerSlot.objects.get_or_create(user_id=user_id)
    return list(TimerSlot.objects.select_for_update().filter(user_id__in=ids).order_by("user_id"))


def _slot(actor):
    slot, _ = TimerSlot.objects.get_or_create(user=actor)
    return TimerSlot.objects.select_for_update().get(pk=slot.pk)


def _bump(slot, **fields):
    slot.version += 1
    for name, value in fields.items():
        setattr(slot, name, value)
    slot.save()


def _entry_task(actor):
    row = TimerSlot.objects.filter(user=actor, active_entry__isnull=False).values_list(
        "active_entry__task_id", flat=True).first()
    return row


def _pending_revocation(entry):
    return TimeClosureRequest.objects.filter(timer=entry, token=entry.token).order_by("revoked_at").first()


def _close(actor, task, entry, end_at):
    """Закрыть активный таймер на `end_at`; короче минуты — записи нет."""
    minutes = math.floor((end_at - entry.started_at).total_seconds() / 60)
    slot = _slot(actor)
    if minutes < 1:
        TimeClosureRequest.objects.filter(timer=entry, token=entry.token).delete()
        audit.record("tasks.time_stopped", actor=actor, object_type="tasks.time_entry", object_id=entry.pk,
                     after={"task": task.pk, "minutes": 0, "source": entry.source})
        entry.delete()
        _bump(slot, active_entry=None, last_token=entry.token, last_closed_at=timezone.now())
        return None
    entry.ended_at = end_at
    entry.minutes = minutes
    entry.save(update_fields=["ended_at", "minutes"])
    TimeClosureRequest.objects.filter(timer=entry, token=entry.token).delete()
    _bump(slot, active_entry=None, last_token=entry.token, last_closed_at=end_at)
    audit.record("tasks.time_stopped", actor=actor, object_type="tasks.time_entry", object_id=entry.pk,
                 after={"task": task.pk, "minutes": minutes, "source": entry.source})
    return entry


def _close_for_revocation(entry):
    request = _pending_revocation(entry)
    end = request.revoked_at if request else timezone.now()
    return _close(entry.user, entry.task, entry, end)


def start_timer(actor, task_id, *, expected_version, expected_token):
    for _attempt in range(MAX_RETRIES):
        with transaction.atomic():
            _advisory(True)
            access.lock_groups_read()
            task = _locked_task(task_id)
            if task is None or not access.visible(actor, task):
                raise TasksError("time_task_missing")
            _require_use(actor)
            if task.deleted_at is not None or not task.tracking_enabled:
                raise TasksError("time_tracking_off")
            if access.group_read_only(task):
                raise TasksError("group_archived")
            slot = _slot(actor)
            if slot.version != expected_version:
                raise TasksError("timer_conflict")
            if slot.active_entry_id:
                current = TimeEntry.objects.get(pk=slot.active_entry_id)
                if current.token == expected_token:
                    return current
                raise TasksError("timer_conflict")
            if expected_token:
                raise TasksError("timer_conflict")
            now = timezone.now()
            entry = TimeEntry.objects.create(
                task=task, user=actor, source=TimeEntry.Source.TIMER,
                work_date=now.astimezone(MOSCOW).date(), started_at=now,
                token=__import__("uuid").uuid4())
            _bump(slot, active_entry=entry, last_token=None)
            audit.record("tasks.time_started", actor=actor, object_type="tasks.time_entry", object_id=entry.pk,
                         after={"task": task.pk, "source": entry.source})
            return entry
    raise TasksError("timer_conflict")


def stop_timer(actor, *, token, version):
    for _attempt in range(MAX_RETRIES):
        try:
            with transaction.atomic():
                _advisory(True)
                initial = _entry_task(actor)
                task = _locked_task(initial) if initial else None
                slot = _slot(actor)
                if slot.active_entry_id is None:
                    if slot.last_token == token:
                        return None
                    raise TasksError("timer_conflict")
                row = TimeEntry.objects.filter(pk=slot.active_entry_id).values_list(
                    "task_id", "token").first()
                if row is None:
                    raise TasksError("timer_conflict")
                if row[0] != initial:
                    raise _Retry
                if row[1] != token:
                    raise TasksError("timer_conflict")
                if slot.version != version:
                    raise TasksError("timer_conflict")
                entry = TimeEntry.objects.select_for_update().get(pk=slot.active_entry_id)
                return _close(actor, task, entry, _end_for(entry))
        except _Retry:
            continue
    raise TasksError("timer_conflict")


def _end_for(entry):
    request = _pending_revocation(entry)
    return min(timezone.now(), request.revoked_at) if request else timezone.now()


def switch_timer(actor, *, from_token, expected_version, task_id):
    for _attempt in range(MAX_RETRIES):
        try:
            with transaction.atomic():
                _advisory(True)
                access.lock_groups_read()
                current_task = _entry_task(actor)
                ids = sorted({pk for pk in (current_task, task_id) if pk})
                tasks = {row.pk: row for row in Task.objects.select_for_update().filter(
                    pk__in=ids).order_by("pk")}
                target = tasks.get(task_id)
                if target is None or not access.visible(actor, target):
                    raise TasksError("time_task_missing")
                _require_use(actor)
                if target.deleted_at is not None or not target.tracking_enabled:
                    raise TasksError("time_tracking_off")
                if access.group_read_only(target):
                    raise TasksError("group_archived")
                slot = _slot(actor)
                if slot.version != expected_version:
                    raise TasksError("timer_conflict")
                if not slot.active_entry_id:
                    raise TasksError("timer_conflict")
                row = TimeEntry.objects.filter(pk=slot.active_entry_id).values_list(
                    "task_id", "token").first()
                if row is None:
                    raise TasksError("timer_conflict")
                if row[0] not in tasks:
                    raise _Retry
                if row[1] != from_token:
                    raise TasksError("timer_conflict")
                entry = TimeEntry.objects.select_for_update().get(pk=slot.active_entry_id)
                _close(actor, entry.task, entry, _end_for(entry))
                now = timezone.now()
                new = TimeEntry.objects.create(
                    task=target, user=actor, source=TimeEntry.Source.TIMER,
                    work_date=now.astimezone(MOSCOW).date(), started_at=now,
                    token=__import__("uuid").uuid4())
                slot.refresh_from_db()
                _bump(slot, active_entry=new, last_token=None)
                audit.record("tasks.time_started", actor=actor, object_type="tasks.time_entry", object_id=new.pk,
                             after={"task": target.pk, "source": new.source})
                return new
        except _Retry:
            continue
    raise TasksError("timer_conflict")


def add_manual(actor, task_id, *, work_date, minutes, note=""):
    with transaction.atomic():
        _advisory(True)
        access.lock_groups_read()
        task = _locked_task(task_id)
        if task is None or not access.visible(actor, task):
            raise TasksError("time_task_missing")
        _require_use(actor)
        if task.deleted_at is not None or not task.tracking_enabled:
            raise TasksError("time_tracking_off")
        if access.group_read_only(task):
            raise TasksError("group_archived")
        if not 1 <= int(minutes) <= MANUAL_MAX:
            raise TasksError("time_minutes_range", "minutes")
        day = work_date if isinstance(work_date, date) else date.fromisoformat(str(work_date))
        if day > moscow_today():
            raise TasksError("time_date_future", "work_date")
        entry = TimeEntry.objects.create(task=task, user=actor, source=TimeEntry.Source.MANUAL,
                                         work_date=day, minutes=int(minutes), note=(note or "")[:500],
                                         ended_at=timezone.now())
        audit.record("tasks.time_manual_added", actor=actor, object_type="tasks.time_entry", object_id=entry.pk,
                     after={"task": task.pk, "minutes": entry.minutes, "source": entry.source})
        return entry


def _own_entry(actor, entry_id):
    task_id = TimeEntry.objects.filter(pk=entry_id).values_list("task_id", flat=True).first()
    if task_id is None:
        raise TasksError("time_entry_missing")
    task = _locked_task(task_id)
    entry = TimeEntry.objects.select_for_update().filter(pk=entry_id).select_related("task").first()
    if entry is None or task is None or not access.visible(actor, task):
        raise TasksError("time_entry_missing")
    _require_use(actor)
    if task.tracking_enabled is False:
        raise TasksError("time_entry_missing")
    if entry.user_id != actor.pk:
        raise TasksError("time_entry_forbidden")
    return entry, task


def update_entry(actor, entry_id, *, minutes=None, note=None, token=None):
    with transaction.atomic():
        _advisory(True)
        access.lock_groups_read()
        entry, task = _own_entry(actor, entry_id)
        if access.group_read_only(task):
            raise TasksError("group_archived")
        if token is not None and entry.token != token:
            raise TasksError("timer_conflict")
        if entry.source == TimeEntry.Source.TIMER:
            if token is None:
                raise TasksError("timer_conflict")
            if minutes is not None:
                raise TasksError("time_timer_readonly")
            if note is not None:
                entry.note = note[:500]
                entry.save(update_fields=["note"])
                audit.record("tasks.time_note_changed", actor=actor, object_type="tasks.time_entry",
                             object_id=entry.pk, after={"edited": True})
            return entry
        if moscow_today() - entry.work_date > timedelta(days=WINDOW_DAYS):
            raise TasksError("time_window_closed")
        if minutes is not None:
            value = int(minutes)
            if not 1 <= value <= MANUAL_MAX:
                raise TasksError("time_minutes_range", "minutes")
            before = entry.minutes
            entry.minutes = value
            entry.save(update_fields=["minutes"])
            audit.record("tasks.time_changed", actor=actor, object_type="tasks.time_entry", object_id=entry.pk,
                         before={"minutes": before, "source": entry.source},
                         after={"minutes": value, "source": entry.source})
        if note is not None:
            entry.note = note[:500]
            entry.save(update_fields=["note"])
            audit.record("tasks.time_note_changed", actor=actor, object_type="tasks.time_entry",
                         object_id=entry.pk, after={"edited": True})
        return entry


def delete_entry(actor, entry_id, *, token=None):
    with transaction.atomic():
        _advisory(True)
        access.lock_groups_read()
        entry, task = _own_entry(actor, entry_id)
        if access.group_read_only(task):
            raise TasksError("group_archived")
        if entry.source == TimeEntry.Source.TIMER:
            raise TasksError("time_timer_readonly")
        if moscow_today() - entry.work_date > timedelta(days=WINDOW_DAYS):
            raise TasksError("time_window_closed")
        audit.record("tasks.time_deleted", actor=actor, object_type="tasks.time_entry", object_id=entry.pk,
                     before={"minutes": entry.minutes, "source": entry.source})
        entry.delete()


def set_plan(actor, task, *, minutes):
    with transaction.atomic():
        _advisory(True)
        access.lock_groups_read()
        locked = _locked_task(task.pk)
        if locked is None or not access.can_edit_fields(actor, locked) or "tasks.use" not in _use(actor):
            raise TasksError("edit_forbidden")
        value = None if minutes in (None, "") else int(minutes)
        if value is not None and not 0 <= value <= 60000:
            raise TasksError("time_plan_range", "planned_minutes")
        before = locked.planned_minutes
        locked.planned_minutes = value
        locked.save(update_fields=["planned_minutes"])
        audit.record("tasks.time_plan_changed", actor=actor, object_type="tasks.task", object_id=locked.pk,
                     before={"minutes": before}, after={"minutes": value})
        return locked


def set_tracking(actor, task, *, enabled):
    with transaction.atomic():
        _advisory(False)
        access.lock_groups_read()
        locked = _locked_task(task.pk)
        if locked is None or not access.can_edit_fields(actor, locked) or "tasks.use" not in _use(actor):
            raise TasksError("edit_forbidden")
        before = locked.tracking_enabled
        locked.tracking_enabled = bool(enabled)
        locked.save(update_fields=["tracking_enabled"])
        if not enabled:
            close_task_timers(locked, force=True)
        audit.record("tasks.time_tracking_changed", actor=actor, object_type="tasks.task", object_id=locked.pk,
                     before={"enabled": before}, after={"enabled": bool(enabled)})
        return locked


def visible_entries(actor, task):
    _require_use(actor)
    if (task.deleted_at is not None or not task.tracking_enabled
            or not access.visible(actor, task)):
        return TimeEntry.objects.none()
    return TimeEntry.objects.filter(task=task, ended_at__isnull=False).select_related("user").order_by("work_date", "pk")


def summary(actor, task):
    _require_use(actor)
    if task.deleted_at is not None or not access.visible(actor, task):
        return None
    if not task.tracking_enabled:
        return {"hidden": True, "planned": None, "minutes": 0, "remaining": None,
                "overrun": 0, "entries": TimeEntry.objects.none()}
    total = TimeEntry.objects.filter(task=task, ended_at__isnull=False).aggregate(
        total=Sum("minutes"))["total"] or 0
    planned = task.planned_minutes
    return {"hidden": False, "planned": planned, "minutes": total,
            "remaining": max(0, planned - total) if planned else None,
            "overrun": max(0, total - planned) if planned else 0,
            "entries": visible_entries(actor, task)}


def on_access_changing(sender, **kwargs):
    """Приёмник сигнала ядра: исключительный ключ доступа до строк внешней операции."""
    _advisory(False)


def on_access_revoked(sender, user_ids, at=None, **kwargs):
    """Приёмник сигнала ядра: заявки на закрытие таймеров потерявших доступ."""
    return record_revocation(user_ids, at)


def record_revocation(user_ids, revoked_at=None, *, task_ids=None):
    """Заявки на закрытие потерявшим доступ; в транзакции изменения доступа."""
    from apps.core.models import User

    with transaction.atomic():
        _advisory(False)
        revoked_at = revoked_at or timezone.now()
        targets = sorted({int(pk) for pk in (User.objects.values_list("pk", flat=True)
                                             if user_ids is None else user_ids)})
        if not targets:
            return
        candidate_tasks = set(int(pk) for pk in (task_ids or ()))
        candidate_tasks |= set(Task.objects.filter(
            Q(author_id__in=targets) | Q(assignee_id__in=targets) | Q(members__user_id__in=targets)
        ).values_list("pk", flat=True))
        candidate_tasks |= set(TimeEntry.objects.filter(
            user_id__in=targets, ended_at__isnull=True).values_list("task_id", flat=True))
        holders = set(TimeEntry.objects.filter(
            task_id__in=candidate_tasks, ended_at__isnull=True).values_list("user_id", flat=True)) | set(targets)
        tasks = list(Task.objects.select_for_update().filter(
            pk__in=sorted(candidate_tasks)).order_by("pk"))
        _lock_slots(holders)
        entries = list(TimeEntry.objects.select_for_update(of=("self",)).filter(
            task_id__in=[task.pk for task in tasks], ended_at__isnull=True
        ).order_by("pk").select_related("user", "task"))
        for entry in entries:
            if (not access.visible(entry.user, entry.task)
                    or "tasks.use" not in permissions.permissions_of(entry.user, fresh=True)):
                TimeClosureRequest.objects.get_or_create(
                    timer=entry, token=entry.token,
                    defaults={"user": entry.user, "revoked_at": revoked_at})


def run_closures(now=None):
    now = now or timezone.now()
    created = 0
    for pending in list(TimeClosureRequest.objects.filter(
            revoked_at__lte=now).order_by("revoked_at", "pk")[:50]):
        task_id = (TimeEntry.objects.filter(pk=pending.timer_id).values_list("task_id", flat=True).first()
                   if pending.timer_id else None)
        with transaction.atomic():
            _advisory(False)
            task = _locked_task(task_id) if task_id else None
            if task is None:
                TimeClosureRequest.objects.filter(pk=pending.pk).delete()
                continue
            owner_id = TimeEntry.objects.filter(pk=pending.timer_id).values_list("user_id", flat=True).first()
            if owner_id is not None:
                _lock_slots([owner_id])
            entry = TimeEntry.objects.select_for_update(of=("self",)).select_related("user").filter(
                pk=pending.timer_id).first()
            request = TimeClosureRequest.objects.select_for_update().filter(pk=pending.pk).first()
            if request is None:
                continue
            if entry is None or entry.ended_at is not None or entry.token != request.token:
                request.delete()
                continue
            _close(entry.user, task, entry, request.revoked_at)
            request.delete()
            created += 1
    return created


def close_task_timers(task, *, user_ids=None, force=False, now=None):
    """Закрыть таймеры задачи: все, только перечисленных сотрудников или потерявших доступ."""
    _advisory(True)
    locked = _locked_task(task.pk) or task
    owners = set(TimeEntry.objects.filter(
        task=locked, ended_at__isnull=True).values_list("user_id", flat=True))
    _lock_slots(owners)
    entries = list(TimeEntry.objects.select_for_update(of=("self",)).filter(
        task=locked, ended_at__isnull=True).order_by("pk").select_related("user"))
    wanted = None if user_ids is None else set(user_ids)
    for entry in entries:
        if wanted is not None and entry.user_id not in wanted:
            continue
        _close(entry.user, locked, entry, _end_for(entry))


def close_lost_access(task, user_ids, *, now=None):
    """Закрыть таймеры перечисленных сотрудников, только если доступ уже утрачен."""
    _advisory(True)
    locked = _locked_task(task.pk) or task
    _lock_slots(user_ids)
    entries = list(TimeEntry.objects.select_for_update(of=("self",)).filter(
        task=locked, ended_at__isnull=True, user_id__in=list(user_ids)
    ).order_by("pk").select_related("user"))
    for entry in entries:
        if not access.visible(entry.user, locked) or "tasks.use" not in permissions.permissions_of(
                entry.user, fresh=True):
            _close(entry.user, locked, entry, _end_for(entry))
