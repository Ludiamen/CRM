"""Страницы события: создание, карточка, правка и отмена (PLAN-016, T-16013)."""
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect

from apps.core.views.common import flash, render_page

from ..forms import EventForm
from ..models import Event
from ..services import access, availability, events, participants
from ..services.errors import CalendarError


class EditConflict(Exception):
    """Событие отменено или ревизия устарела: ответ 409 без потери введённого."""


def _event(actor, pk, *, edit=False):
    event = get_object_or_404(Event.objects.select_related("calendar", "organizer"), pk=pk)
    if not access.can_view_event(actor, event):
        raise PermissionDenied
    if edit and not access.can_edit_event(actor, event):
        if event.state != "active":
            raise EditConflict
        raise PermissionDenied
    return event


FIELD_MAP = {"start_at": "start_time", "end_at": "end_time", "recurrence": "recurrence",
             "recurrence_until": "recurrence_until", "title": "title", "description": "description",
             "place": "place", "expected_revision": "expected_revision"}


def _save(form, actor, *, event=None, request=None):
    data = form.cleaned_data
    common = dict(
        title=data["title"], description=data["description"], place=data["place"],
        start_at=data["start_at"], end_at=data["end_at"], all_day=data["all_day"],
        room=data.get("room"))
    if event is None:
        event = events.create_event(actor, kind=data["kind"], unit=data.get("unit"),
                                    recurrence_rule=data["recurrence_rule"],
                                    recurrence_until=data["recurrence_until"] or None, **common)
    else:
        event = events.update_event(actor, event, expected_revision=data.get("expected_revision"),
                                    recurrence=data["recurrence_rule"] or "none",
                                    recurrence_until=data["recurrence_until"] or None, **common)
    wanted = [user.pk for user in data.get("participants") or ()]
    if wanted:
        participants.invite(actor, event, user_ids=wanted)
    if data.get("units"):
        participants.invite(actor, event, unit_ids=[unit.pk for unit in data["units"]])
    people = list(event.participants.exclude(user_id=actor.pk).values_list("user_id", flat=True))
    from datetime import datetime, time, timedelta
    from zoneinfo import ZoneInfo

    warning_end = event.end_at
    if event.recurrence != "none" and event.recurrence_until:
        until = event.recurrence_until + timedelta(days=1)
        warning_end = datetime.combine(until, time(0, 0), tzinfo=ZoneInfo("Europe/Moscow"))
        warning_end = min(warning_end, event.start_at + timedelta(days=367))
    busy = availability.busy(actor, people, event.start_at, warning_end, exclude_event=event,
                             max_window_days=367)
    if any(busy.values()):
        flash(request, "Не все приглашённые участники доступны в указанный период.", info=True)
    if event.room_id:
        count = 1 + len(people)
        if count > event.room.capacity:
            flash(request, "Число участников больше вместимости переговорной.", info=True)
    return event


@login_required
def event_new(request):
    form = EventForm(request.POST or None, actor=request.user)
    if request.method == "POST" and form.is_valid():
        try:
            event = _save(form, request.user, request=request)
        except CalendarError as error:
            if error.code == "stale":
                return HttpResponse("Событие изменено, обновите страницу.", status=409)
            form.add_error(FIELD_MAP.get(error.field), error.message)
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
        "my_participation": event.participants.filter(user=request.user).first(),
        "meeting": getattr(event, "meeting", None),
        "can_edit": access.can_edit_event(request.user, event),
        "can_answer": access.can_answer(request.user, event),
        "nav_active": "calendar"})


@login_required
def event_edit(request, pk):
    try:
        event = _event(request.user, pk, edit=True)
    except EditConflict:
        return HttpResponse("Событие отменено или изменено, обновите страницу.", status=409)
    form = EventForm(request.POST or None, actor=request.user, event=event)
    if request.method == "POST" and form.is_valid():
        try:
            event = _save(form, request.user, event=event, request=request)
        except CalendarError as error:
            if error.code == "stale":
                event.refresh_from_db()
                data = request.POST.copy()
                data["expected_revision"] = str(event.revision)
                form = EventForm(data, actor=request.user, event=event)
                form.add_error(None, "Событие изменили, пока вы его правили. Проверьте данные и сохраните снова.")
                return render_page(request, "calendar/events/form.html", {
                    "form": form, "title": "Изменить встречу", "event": event,
                    "revision_conflict": True, "nav_active": "calendar"}, status=409)
            form.add_error(FIELD_MAP.get(error.field), error.message)
        else:
            flash(request, "Встреча изменена.")
            return redirect("calendar:event", pk=event.pk)
    return render_page(request, "calendar/events/form.html", {
        "form": form, "title": "Изменить встречу", "event": event, "nav_active": "calendar"})


@login_required
def event_cancel(request, pk):
    if request.method != "POST":
        raise Http404
    try:
        event = _event(request.user, pk, edit=True)
    except EditConflict:
        return HttpResponse("Событие уже отменено или изменено.", status=409)
    try:
        events.cancel_event(request.user, event, reason=request.POST.get("reason", ""))
    except CalendarError as error:
        if error.code == "stale":
            return HttpResponse("Событие уже отменено или изменено.", status=409)
        flash(request, error.message, error=True)
    else:
        flash(request, "Встреча отменена.")
    return redirect("calendar:event", pk=event.pk)
