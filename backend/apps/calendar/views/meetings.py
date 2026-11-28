"""Страница планёрки: состояния, повестка и протокол (PLAN-016, T-16031)."""
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.utils.dateparse import parse_date

from apps.core.models import User
from apps.core.views.common import flash, render_page

from ..models import AgendaItem, Event, Meeting, ProtocolItem
from ..services import access, meeting_tasks, meetings
from ..services.errors import CalendarError


def _meeting(actor, pk, *, edit=False):
    meeting = get_object_or_404(Meeting.objects.select_related("event", "event__calendar", "event__organizer"), pk=pk)
    if not access.can_view_event(actor, meeting.event):
        raise PermissionDenied
    if edit and (meeting.event.state != "active" or not access.can_edit_event(actor, meeting.event)):
        if meeting.event.state != "active":
            raise CalendarError("cancelled", "Встреча отменена: планёрка только для чтения.")
        raise PermissionDenied
    return meeting


def _responsible(raw):
    if not raw:
        return None
    return User.objects.filter(pk=raw, state__in=("active", "blocked")).first()


@login_required
def page(request, pk):
    meeting = _meeting(request.user, pk)
    editable = meeting.event.state == "active" and access.can_edit_event(request.user, meeting.event)
    return render_page(request, "calendar/meetings/page.html", {
        "meeting": meeting, "event": meeting.event,
        "agenda": meeting.agenda.order_by("position", "pk"),
        "protocol": meeting.protocol.order_by("position", "pk"),
        "editable": editable and meeting.state != Meeting.State.FINISHED,
        "can_start": editable and meeting.state == Meeting.State.PREPARATION,
        "can_finish": editable and meeting.state == Meeting.State.ONGOING,
        "can_resume": editable and meeting.state == Meeting.State.FINISHED,
        "nav_active": "calendar"})


@login_required
def enable(request, event_pk):
    if request.method != "POST":
        raise Http404
    event = get_object_or_404(Event.objects.select_related("calendar"), pk=event_pk)
    try:
        meeting = meetings.ensure(request.user, event)
    except CalendarError as error:
        flash(request, error.message, error=True)
        return redirect("calendar:event", pk=event.pk)
    flash(request, "Планёрка включена.")
    return redirect("calendar:meeting", pk=meeting.pk)


@login_required
def state(request, pk):
    if request.method != "POST":
        raise Http404
    try:
        meetings.set_state(request.user, pk, request.POST.get("state", ""))
    except CalendarError as error:
        flash(request, error.message, error=True)
    return redirect("calendar:meeting", pk=pk)


@login_required
def agenda_save(request, pk):
    if request.method != "POST":
        raise Http404
    try:
        meetings.save_agenda_item(
            request.user, pk,
            item_id=request.POST.get("item") or None,
            title=request.POST.get("title", ""),
            description=request.POST.get("description", ""),
            responsible=_responsible(request.POST.get("responsible")),
            due_date=parse_date(request.POST.get("due_date", "") or ""))
    except CalendarError as error:
        flash(request, error.message, error=True)
    return redirect("calendar:meeting", pk=pk)


@login_required
def agenda_delete(request, pk, item):
    if request.method != "POST":
        raise Http404
    try:
        meetings.delete_agenda_item(request.user, pk, item)
    except CalendarError as error:
        flash(request, error.message, error=True)
    return redirect("calendar:meeting", pk=pk)


@login_required
def agenda_move(request, pk, item):
    if request.method != "POST":
        raise Http404
    try:
        meetings.move_agenda_item(request.user, pk, item, int(request.POST.get("direction", "1")))
    except CalendarError as error:
        flash(request, error.message, error=True)
    return redirect("calendar:meeting", pk=pk)


@login_required
def agenda_task(request, pk, item):
    if request.method != "POST":
        raise Http404
    try:
        agenda_item = get_object_or_404(AgendaItem, pk=item, meeting_id=pk)
        number = meeting_tasks.create_from_item(request.user, agenda_item)
        flash(request, f"Задача №{number} создана.")
    except CalendarError as error:
        flash(request, error.message, error=True)
    return redirect("calendar:meeting", pk=pk)


@login_required
def protocol_save(request, pk):
    if request.method != "POST":
        raise Http404
    try:
        meetings.save_protocol_item(request.user, pk, item_id=request.POST.get("item") or None,
                                    text=request.POST.get("text", ""),
                                    outside=bool(request.POST.get("outside")))
    except CalendarError as error:
        flash(request, error.message, error=True)
    return redirect("calendar:meeting", pk=pk)


@login_required
def protocol_delete(request, pk, item):
    if request.method != "POST":
        raise Http404
    try:
        meetings.delete_protocol_item(request.user, pk, item)
    except CalendarError as error:
        flash(request, error.message, error=True)
    return redirect("calendar:meeting", pk=pk)
