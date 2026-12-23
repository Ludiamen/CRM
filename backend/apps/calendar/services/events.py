"""Создание, правка и отмена событий (PLAN-016, T-16007, T-16008).

Проверки полей и времени, ревизия для защиты от гонки, мягкая отмена, журнал и шина. Уведомления
создаются службой уведомлений отдельно — шина не несёт состав участников.
"""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils import timezone

from apps.core.services import audit
from apps.org.models import Unit
from apps.org.services import structure

from ..models import Calendar, Event, EventParticipant
from . import calendars, events_bus, recurrence
from .errors import CalendarError

MOSCOW = ZoneInfo("Europe/Moscow")
MIN_DURATION = timedelta(minutes=5)
MAX_DURATION = timedelta(hours=24)


def _clean_text(value: str, limit: int, field: str, label: str, *, required=False) -> str:
    text = (value or "").strip()
    if required and not text:
        raise CalendarError("required", f"Заполните поле «{label}».", field)
    if len(text) > limit:
        raise CalendarError("too_long", f"Поле «{label}» длиннее {limit} знаков.", field)
    return text


def _calendar(actor, kind: str, unit) -> Calendar:
    if getattr(actor, "state", None) != "active":
        raise CalendarError("forbidden", "Создавать встречи может только активный сотрудник.")
    if kind == Calendar.Kind.USER:
        return calendars.for_user(actor)
    if kind == Calendar.Kind.UNIT:
        if unit is None or unit.pk not in structure.managed_units(actor):
            raise CalendarError("forbidden", "Нет права создавать события этого подразделения.")
        return calendars.for_unit(unit)
    if kind == Calendar.Kind.COMPANY:
        from . import access

        if not access.can_edit_calendar(actor, Calendar(kind=Calendar.Kind.COMPANY)):
            raise CalendarError("forbidden", "Нет права создавать события компании.")
        return calendars.for_company()
    raise CalendarError("kind_unknown", "Неизвестный вид календаря.")


def _check_time(start_at: datetime, end_at: datetime, all_day: bool) -> None:
    if start_at.tzinfo is None or end_at.tzinfo is None:
        raise CalendarError("time_naive", "Время должно быть с часовым поясом.", "start_at")
    if all_day:
        local_start = start_at.astimezone(MOSCOW)
        local_end = end_at.astimezone(MOSCOW)
        if (local_start.hour, local_start.minute, local_start.second) != (0, 0, 0) or \
                (local_end.hour, local_end.minute, local_end.second) != (0, 0, 0) or \
                local_end.date() - local_start.date() != timedelta(days=1):
            raise CalendarError("all_day_bounds", "Событие «весь день» занимает ровно один день.", "end_at")
        return
    if end_at <= start_at:
        raise CalendarError("end_before_start", "Конец должен быть позже начала.", "end_at")
    if start_at.astimezone(MOSCOW).date() != end_at.astimezone(MOSCOW).date():
        raise CalendarError("cross_midnight", "Событие не может переходить на следующий день.", "end_at")
    duration = end_at - start_at
    if duration < MIN_DURATION:
        raise CalendarError("too_short", "Событие должно длиться не меньше 5 минут.", "end_at")
    if duration > MAX_DURATION:
        raise CalendarError("too_long_event", "Событие не может длиться больше 24 часов.", "end_at")


def _check_recurrence(rule: str, start_at: datetime, until) -> None:
    recurrence.validate(rule, start_at, until)


def _record_created(event: Event, actor) -> None:
    audit.record("calendar.event_created", actor=actor, object_type="calendar.event", object_id=event.pk,
                 after={"calendar_kind": event.calendar.kind, "start_at": event.start_at.isoformat(),
                        "recurrence": event.recurrence, "revision": event.revision})
    events_bus.created(event, actor=actor)


@transaction.atomic
def create_event(actor, *, kind: str, unit: Unit | None = None, title: str, description: str = "",
                 place: str = "", start_at: datetime, end_at: datetime, all_day: bool = False,
                 recurrence_rule: str = "none", recurrence_until=None, room=None) -> Event:
    calendar = _calendar(actor, kind, unit)
    now = timezone.now()
    event = Event(
        calendar=calendar, organizer=actor,
        title=_clean_text(title, 300, "title", "Название", required=True),
        description=_clean_text(description, 10_000, "description", "Описание"),
        place=_clean_text(place, 255, "place", "Место"),
        start_at=start_at, end_at=end_at, all_day=all_day,
        recurrence=recurrence_rule, recurrence_until=recurrence_until,
        state=Event.State.ACTIVE, revision=1, created_at=now, updated_at=now)
    _check_time(start_at, end_at, all_day)
    _check_recurrence(recurrence_rule, start_at, recurrence_until)
    if room is not None:
        from . import rooms

        event.room = rooms.assign(room, start_at=start_at, end_at=end_at,
                                  recurrence_rule=recurrence_rule, recurrence_until=recurrence_until)
    event.save()
    EventParticipant.objects.create(event=event, user=actor, status=EventParticipant.Status.ORGANIZER)
    _record_created(event, actor)
    return event


CHANGEABLE = ("title", "description", "place", "start_at", "end_at", "all_day", "recurrence",
              "recurrence_until", "room")
TIME_FIELDS = {"start_at", "end_at", "place", "recurrence", "recurrence_until"}


@transaction.atomic
def update_event(actor, event: Event, *, expected_revision: int, **fields) -> Event:
    from . import access

    event = Event.objects.select_for_update().select_related("calendar").get(pk=event.pk)
    if event.state != "active":
        raise CalendarError("stale", "Событие отменено, обновите страницу.", "")
    if not access.can_edit_event(actor, event):
        raise CalendarError("forbidden", "Нет права менять это событие.")
    if expected_revision is None or int(expected_revision) != event.revision:
        raise CalendarError("stale", "Событие изменено, обновите страницу.", "expected_revision")
    before = {}
    for name in CHANGEABLE:
        if name not in fields:
            continue
        value = fields[name]
        if name == "room":
            if (value.pk if value is not None else None) != event.room_id:
                before["room"] = event.room
                event.room = value
            continue
        if name == "title":
            value = _clean_text(value, 300, "title", "Название", required=True)
        elif name == "description":
            value = _clean_text(value, 10_000, "description", "Описание")
        elif name == "place":
            value = _clean_text(value, 255, "place", "Место")
        if getattr(event, name) != value:
            before[name] = getattr(event, name)
            setattr(event, name, value)
    if not before:
        return event
    _check_time(event.start_at, event.end_at, event.all_day)
    _check_recurrence(event.recurrence, event.start_at, event.recurrence_until)
    if {"room", "start_at", "end_at", "recurrence", "recurrence_until"}.intersection(before):
        from . import rooms

        rooms.assign(event.room_id, start_at=event.start_at, end_at=event.end_at,
                     recurrence_rule=event.recurrence, recurrence_until=event.recurrence_until,
                     exclude_event=event)
    changed = sorted(before)
    if TIME_FIELDS.intersection(changed):
        EventParticipant.objects.filter(event=event, status=EventParticipant.Status.ACCEPTED).update(
            status=EventParticipant.Status.PENDING, answered_at=None)
        EventParticipant.objects.filter(event=event, status=EventParticipant.Status.MAYBE).update(
            status=EventParticipant.Status.PENDING, answered_at=None)
    event.revision += 1
    event.updated_at = timezone.now()
    event.save()
    audit.record("calendar.event_changed", actor=actor, object_type="calendar.event", object_id=event.pk,
                 before={"changed": changed}, after={"revision": event.revision, "changed": changed})
    events_bus.changed(event, actor=actor, changed=changed)
    from . import notify

    notify.after(event, notify.changed, actor=actor, changed_fields=changed)
    return event


@transaction.atomic
def cancel_event(actor, event: Event, *, reason: str = "") -> Event:
    from . import access

    event = Event.objects.select_for_update().select_related("calendar").get(pk=event.pk)
    if event.state != "active":
        raise CalendarError("stale", "Событие уже отменено.", "")
    if not access.can_edit_event(actor, event):
        raise CalendarError("forbidden", "Нет права отменить это событие.")
    reason = _clean_text(reason or "", 300, "cancel_reason", "Причина отмены")
    event.state = Event.State.CANCELLED
    event.cancel_reason = reason
    event.revision += 1
    event.updated_at = timezone.now()
    event.save()
    audit.record("calendar.event_cancelled", actor=actor, object_type="calendar.event", object_id=event.pk,
                 after={"revision": event.revision, "reason": bool(reason)})
    events_bus.cancelled(event, actor=actor)
    from . import notify

    notify.after(event, notify.cancelled, actor=actor)
    return event
