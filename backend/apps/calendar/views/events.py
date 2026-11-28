"""Страницы события: создание, карточка, правка и отмена (PLAN-016, T-16013)."""
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect

from apps.core.views.common import flash, render_page

from ..forms import EventForm
from ..models import Event
from ..services import access, events, participants
from ..services.errors import CalendarError


def _event(actor, pk, *, edit=False):
    event = get_object_or_404(Event.objects.select_related("calendar", "organizer"), pk=pk)
    allowed = access.can_edit_event(actor, event) if edit else access.can_view_event(actor, event)
    if not allowed:
        raise PermissionDenied
    return event


def _save(form, actor, *, event=None):
    data = form.cleaned_data
    common = dict(
        title=data["title"], description=data["description"], place=data["place"],
        start_at=data["start_at"], end_at=data["end_at"], all_day=data["all_day"],
        recurrence_rule=data["recurrence_rule"], recurrence_until=data["recurrence_until"] or None)
    if event is None:
        event = events.create_event(actor, kind=data["kind"], unit=data.get("unit"), **common)
    else:
        event = events.update_event(actor, event, expected_revision=event.revision, **common)
    wanted = [user.pk for user in data.get("participants") or ()]
    if wanted:
        participants.invite(actor, event, user_ids=wanted)
    if data.get("units"):
        participants.invite(actor, event, unit_ids=[unit.pk for unit in data["units"]])
    return event


@login_required
def event_new(request):
    form = EventForm(request.POST or None, actor=request.user)
    if request.method == "POST" and form.is_valid():
        try:
            event = _save(form, request.user)
        except CalendarError as error:
            form.add_error(error.field or None, error.message)
        else:
            flash(request, "Встреча создана.")
            return redirect("calendar:event", pk=event.pk)
    return render_page(request, "calendar/events/form.html", {
        "form": form, "title": "Новая встреча", "nav_active": "calendar"})


@login_required
def event_card(request, pk):
    event = _event(request.user, pk)
    return render_page(request, "calendar/events/page.html", {
        "event": event, "participants": event.participants.select_related("user").order_by("invited_at", "pk"),
        "can_edit": access.can_edit_event(request.user, event),
        "can_answer": access.can_answer(request.user, event),
        "nav_active": "calendar"})


@login_required
def event_edit(request, pk):
    event = _event(request.user, pk, edit=True)
    form = EventForm(request.POST or None, actor=request.user, event=event)
    if request.method == "POST" and form.is_valid():
        try:
            event = _save(form, request.user, event=event)
        except CalendarError as error:
            form.add_error(error.field or None, error.message)
        else:
            flash(request, "Встреча изменена.")
            return redirect("calendar:event", pk=event.pk)
    return render_page(request, "calendar/events/form.html", {
        "form": form, "title": "Изменить встречу", "event": event, "nav_active": "calendar"})


@login_required
def event_cancel(request, pk):
    if request.method != "POST":
        raise Http404
    event = _event(request.user, pk, edit=True)
    try:
        events.cancel_event(request.user, event, reason=request.POST.get("reason", ""))
    except CalendarError as error:
        flash(request, error.message, error=True)
    else:
        flash(request, "Встреча отменена.")
    return redirect("calendar:event", pk=event.pk)
