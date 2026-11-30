"""Учёт времени в карточке задачи (срез 019, T-19013; FR-960…FR-968).

Все мутации — POST с CSRF. Отказ службы без изменений: скрытая запись и задача — 404,
конфликт токена/версии — 409, остальные — 200 с `[data-error]` во фрагменте.
"""
import datetime
import uuid

from django.http import Http404
from django.shortcuts import redirect
from django.views.decorators.http import require_POST

from apps.core.services import permissions
from apps.core.views.common import is_fragment, render_page
from apps.core.widgets import moscow_today
from apps.tasks.models import Task, TimeEntry, TimerSlot
from apps.tasks.services import access, time_entries
from apps.tasks.services.errors import TasksError

NOT_FOUND = {"time_entry_missing", "time_task_missing", "time_tracking_off"}


def _task_or_404(viewer, task_id) -> Task:
    task = Task.objects.filter(pk=task_id).first()
    if task is None or not access.visible(viewer, task):
        raise Http404
    return task


def context(request, task, error=None) -> dict:
    """Данные блока учёта времени для карточки и фрагмента."""
    viewer = request.user
    try:
        summary = time_entries.summary(viewer, task)
    except TasksError:
        summary = None
    slot = TimerSlot.objects.filter(user=viewer).first()
    active = None
    if slot is not None and slot.active_entry_id:
        active = TimeEntry.objects.filter(pk=slot.active_entry_id).select_related("task").first()
    entries = list(summary["entries"]) if summary and not summary["hidden"] else []
    return {
        "time": summary,
        "time_entries": entries,
        "time_slot": slot,
        "time_active": active,
        "time_active_here": active if active is not None and active.task_id == task.pk else None,
        "time_elsewhere": active if active is not None and active.task_id != task.pk else None,
        "time_can_edit": access.can_edit_fields(viewer, task),
        "time_can_track": "tasks.use" in permissions.permissions_of(viewer),
        "time_viewer_id": viewer.pk,
        "time_error": error,
        "time_today": moscow_today().isoformat(),
    }


def _fragment(request, task, error=None, status=200):
    return render_page(request, "tasks/_time.html", {"task": task, **context(request, task, error)},
                       status=status)


def _respond(request, task, error=None):
    if error is not None and error["code"] in NOT_FOUND:
        raise Http404
    if error is not None:
        status = 409 if error["code"] == "timer_conflict" else 200
        return _fragment(request, task, error, status=status)
    if is_fragment(request):
        return _fragment(request, task)
    return redirect(f"/tasks/{task.pk}/")


def _error(exc: TasksError) -> dict:
    return {"field": exc.field, "code": exc.code, "message": exc.message}


def _token(value, *, required=False):
    """Токен слота из формы — UUID; отсутствие допустимо только там, где сервис это разрешает."""
    if value in (None, ""):
        if required:
            raise TasksError("timer_conflict", "token")
        return None
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        raise TasksError("timer_conflict", "token") from None


def _version(value):
    """Версия слота обязательна: отсутствие и мусор — конфликт, а не нулевая версия."""
    if value in (None, ""):
        raise TasksError("timer_conflict", "expected_version")
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise TasksError("timer_conflict", "expected_version") from None
    if number < 0:
        raise TasksError("timer_conflict", "expected_version")
    return number


def _number(value, field, code):
    try:
        return int(value)
    except (TypeError, ValueError):
        raise TasksError(code, field) from None


def _date(value):
    """Дата портального виджета: ISO или ДД.ММ.ГГГГ; пусто — сегодня по Москве."""
    if value in (None, ""):
        return moscow_today()
    for fmt in ("%Y-%m-%d", "%d.%m.%Y"):
        try:
            return datetime.datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    raise TasksError("time_date_invalid", "work_date")


def _entry_task(viewer, entry_id):
    entry = TimeEntry.objects.filter(pk=entry_id).select_related("task").first()
    if entry is None or not access.visible(viewer, entry.task):
        raise Http404
    return entry, entry.task


@require_POST
@permissions.require_permission("tasks.use")
def start(request, task_id):
    task = _task_or_404(request.user, task_id)
    try:
        time_entries.start_timer(request.user, task.pk,
                                 expected_version=_version(request.POST.get("expected_version")),
                                 expected_token=_token(request.POST.get("expected_token")))
    except TasksError as exc:
        return _respond(request, task, _error(exc))
    return _respond(request, task)


@require_POST
@permissions.require_permission("tasks.use")
def stop(request, task_id):
    task = _task_or_404(request.user, task_id)
    try:
        time_entries.stop_timer(request.user, token=_token(request.POST.get("token"), required=True),
                                version=_version(request.POST.get("version")))
    except TasksError as exc:
        return _respond(request, task, _error(exc))
    return _respond(request, task)


@require_POST
@permissions.require_permission("tasks.use")
def switch(request, task_id):
    task = _task_or_404(request.user, task_id)
    try:
        time_entries.switch_timer(request.user,
                                  from_token=_token(request.POST.get("from_token"), required=True),
                                  expected_version=_version(request.POST.get("expected_version")),
                                  task_id=task.pk)
    except TasksError as exc:
        return _respond(request, task, _error(exc))
    return _respond(request, task)


@require_POST
@permissions.require_permission("tasks.use")
def manual(request, task_id):
    task = _task_or_404(request.user, task_id)
    try:
        time_entries.add_manual(request.user, task.pk,
                                work_date=_date(request.POST.get("work_date")),
                                minutes=_number(request.POST.get("minutes"), "minutes", "time_minutes_range"),
                                note=request.POST.get("note", ""))
    except TasksError as exc:
        return _respond(request, task, _error(exc))
    return _respond(request, task)


@require_POST
@permissions.require_permission("tasks.use")
def entry_update(request, entry_id):
    entry, task = _entry_task(request.user, entry_id)
    if entry.user_id != request.user.pk:
        raise Http404
    minutes = request.POST.get("minutes")
    note = request.POST.get("note")
    try:
        time_entries.update_entry(request.user, entry.pk,
                                  minutes=None if minutes in (None, "") else _number(
                                      minutes, "minutes", "time_minutes_range"),
                                  note=note, token=_token(request.POST.get("token")))
    except TasksError as exc:
        return _respond(request, task, _error(exc))
    return _respond(request, task)


@require_POST
@permissions.require_permission("tasks.use")
def entry_delete(request, entry_id):
    entry, task = _entry_task(request.user, entry_id)
    if entry.user_id != request.user.pk:
        raise Http404
    try:
        time_entries.delete_entry(request.user, entry.pk, token=_token(request.POST.get("token")))
    except TasksError as exc:
        return _respond(request, task, _error(exc))
    return _respond(request, task)


@require_POST
@permissions.require_permission("tasks.use")
def plan(request, task_id):
    task = _task_or_404(request.user, task_id)
    try:
        value = request.POST.get("minutes")
        task = time_entries.set_plan(
            request.user, task, minutes=None if value in (None, "") else _number(
                value, "minutes", "time_plan_range"))
    except TasksError as exc:
        return _respond(request, task, _error(exc))
    return _respond(request, task)


@require_POST
@permissions.require_permission("tasks.use")
def tracking(request, task_id):
    task = _task_or_404(request.user, task_id)
    try:
        task = time_entries.set_tracking(request.user, task, enabled=request.POST.get("enabled") == "1")
    except TasksError as exc:
        return _respond(request, task, _error(exc))
    return _respond(request, task)
