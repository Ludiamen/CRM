"""Страница планёрки: состояния, повестка и протокол (PLAN-016, T-16031, T-16032)."""
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.utils.dateparse import parse_date

from apps.core.models import User
from apps.core.views.common import flash, render_page

from ..models import AgendaItem, Event, Meeting, ProtocolItem
from apps.tasks.services.errors import TasksError

from ..services import access, meeting_tasks, meetings
from ..services.errors import CalendarError


def _load(actor, pk) -> Meeting:
    meeting = get_object_or_404(
        Meeting.objects.select_related("event", "event__calendar", "event__organizer"), pk=pk)
    if not access.can_view_event(actor, meeting.event):
        raise PermissionDenied
    return meeting


def _assignable(actor):
    from apps.core.services import permissions
    from apps.org.services import structure

    ids = {actor.pk}
    if permissions.has_permission(actor, "tasks.assign"):
        ids.update(structure.subtree_member_ids(structure.managed_units(actor)))
    return User.objects.filter(pk__in=ids, state__in=("active", "blocked")).order_by("full_name", "pk")


def _context(request, meeting, error=""):
    editable = (meeting.event.state == "active" and access.can_edit_event(request.user, meeting.event))
    from apps.core.widgets import PortalDateInput

    return {
        "meeting": meeting, "event": meeting.event,
        "due_field": PortalDateInput().render("due_date", "", attrs={"id": "id_due_date"}),
        "agenda": meeting.agenda.select_related("responsible").order_by("position", "pk"),
        "protocol": meeting.protocol.order_by("position", "pk"),
        "people": _assignable(request.user),
        "editable": editable and meeting.state != Meeting.State.FINISHED,
        "can_edit_event": editable,
        "can_start": editable and meeting.state == Meeting.State.PREPARATION,
        "can_finish": editable and meeting.state == Meeting.State.ONGOING,
        "can_resume": editable and meeting.state == Meeting.State.FINISHED,
        "error": error, "nav_active": "calendar"}


def _failure(request, meeting, error: CalendarError):
    if error.code == "forbidden":
        status = 403
    elif error.code in ("cancelled", "finished", "transition", "stale"):
        status = 409
    else:
        status = 422
    return render_page(request, "calendar/meetings/page.html",
                       _context(request, meeting, error.message), status=status)


def _item_id(raw):
    if not raw:
        return None
    if not str(raw).isdigit():
        raise CalendarError("item_invalid", "Пункт не найден.")
    return int(raw)


def _responsible(actor, raw):
    if not raw:
        return None
    if not str(raw).isdigit():
        raise CalendarError("responsible_invalid", "Сотрудник не найден.")
    return _assignable(actor).filter(pk=int(raw)).first()


@login_required
def page(request, pk):
    return render_page(request, "calendar/meetings/page.html", _context(request, _load(request.user, pk)))


@login_required
def enable(request, event_pk):
    if request.method != "POST":
        raise Http404
    event = get_object_or_404(Event.objects.select_related("calendar"), pk=event_pk)
    try:
        meeting = meetings.ensure(request.user, event)
    except CalendarError as error:
        status = 403 if error.code == "forbidden" else 409
        return HttpResponse(error.message, status=status)
    flash(request, "Планёрка включена.")
    return redirect("calendar:meeting", pk=meeting.pk)


@login_required
def state(request, pk):
    if request.method != "POST":
        raise Http404
    meeting = _load(request.user, pk)
    if meeting.event.state != "active":
        return _failure(request, meeting, CalendarError("cancelled", "Встреча отменена: планёрка только для чтения."))
    if not access.can_edit_event(request.user, meeting.event):
        return _failure(request, meeting, CalendarError("forbidden", "Нет права менять планёрку."))
    try:
        meetings.set_state(request.user, pk, request.POST.get("state", ""))
    except CalendarError as error:
        return _failure(request, meeting, error)
    return redirect("calendar:meeting", pk=pk)


@login_required
def agenda_save(request, pk):
    if request.method != "POST":
        raise Http404
    meeting = _load(request.user, pk)
    try:
        item_id = _item_id(request.POST.get("item"))
    except CalendarError as error:
        return _failure(request, meeting, error)
    if item_id:
        get_object_or_404(AgendaItem, pk=item_id, meeting=meeting)
    raw_responsible = request.POST.get("responsible")
    try:
        responsible = _responsible(request.user, raw_responsible)
    except CalendarError as error:
        return _failure(request, meeting, error)
    if raw_responsible and responsible is None:
        return _failure(request, meeting, CalendarError("responsible_forbidden",
                                                        "Этому сотруднику задачу не поставить."))
    raw_due = request.POST.get("due_date", "") or ""
    due = parse_date(raw_due)
    if raw_due and due is None:
        return _failure(request, meeting, CalendarError("due_invalid", "Дата срока неверна."))
    from django.utils import timezone

    if due is not None and due < timezone.localdate():
        return _failure(request, meeting, CalendarError("deadline_past", "Срок не может быть в прошлом."))
    try:
        meetings.save_agenda_item(request.user, pk, item_id=item_id,
                                  title=request.POST.get("title", ""),
                                  description=request.POST.get("description", ""),
                                  responsible=responsible,
                                  due_date=due)
    except CalendarError as error:
        return _failure(request, meeting, error)
    return redirect("calendar:meeting", pk=pk)


@login_required
def agenda_delete(request, pk, item):
    if request.method != "POST":
        raise Http404
    meeting = _load(request.user, pk)
    get_object_or_404(AgendaItem, pk=item, meeting=meeting)
    try:
        meetings.delete_agenda_item(request.user, pk, item)
    except CalendarError as error:
        return _failure(request, meeting, error)
    return redirect("calendar:meeting", pk=pk)


@login_required
def agenda_move(request, pk, item):
    if request.method != "POST":
        raise Http404
    meeting = _load(request.user, pk)
    get_object_or_404(AgendaItem, pk=item, meeting=meeting)
    try:
        meetings.move_agenda_item(request.user, pk, item, int(request.POST.get("direction", "1")))
    except CalendarError as error:
        return _failure(request, meeting, error)
    return redirect("calendar:meeting", pk=pk)


@login_required
def agenda_done(request, pk, item):
    if request.method != "POST":
        raise Http404
    meeting = _load(request.user, pk)
    get_object_or_404(AgendaItem, pk=item, meeting=meeting)
    try:
        meetings.set_agenda_done(request.user, pk, item, request.POST.get("done") == "1")
    except CalendarError as error:
        return _failure(request, meeting, error)
    return redirect("calendar:meeting", pk=pk)


@login_required
def agenda_task(request, pk, item):
    if request.method != "POST":
        raise Http404
    meeting = _load(request.user, pk)
    item_row = get_object_or_404(AgendaItem, pk=item, meeting=meeting)
    try:
        number = meeting_tasks.create_from_item(request.user, item_row)
    except CalendarError as error:
        return _failure(request, meeting, error)
    except TasksError as error:
        return _failure(request, meeting, CalendarError("task_refused", error.message or str(error)))
    flash(request, f"Задача №{number} создана.")
    return redirect("calendar:meeting", pk=pk)


@login_required
def protocol_save(request, pk):
    if request.method != "POST":
        raise Http404
    meeting = _load(request.user, pk)
    try:
        item_id = _item_id(request.POST.get("item"))
    except CalendarError as error:
        return _failure(request, meeting, error)
    if item_id:
        get_object_or_404(ProtocolItem, pk=item_id, meeting=meeting)
    try:
        meetings.save_protocol_item(request.user, pk, item_id=item_id,
                                    text=request.POST.get("text", ""),
                                    outside=bool(request.POST.get("outside")))
    except CalendarError as error:
        return _failure(request, meeting, error)
    return redirect("calendar:meeting", pk=pk)


@login_required
def protocol_delete(request, pk, item):
    if request.method != "POST":
        raise Http404
    meeting = _load(request.user, pk)
    get_object_or_404(ProtocolItem, pk=item, meeting=meeting)
    try:
        meetings.delete_protocol_item(request.user, pk, item)
    except CalendarError as error:
        return _failure(request, meeting, error)
    return redirect("calendar:meeting", pk=pk)
