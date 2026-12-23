"""Переговорные комнаты: справочник и бронь в событии (PLAN-041, T-41003; FR-1276…1281)."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils import timezone

from apps.core.services import audit, permissions

from ..models import Event, Room
from . import recurrence
from .errors import CalendarError

MOSCOW = ZoneInfo("Europe/Moscow")


def can_manage(actor) -> bool:
    return permissions.has_permission(actor, "rooms.manage")


def active_rooms():
    return Room.objects.filter(archived=False).order_by("name", "pk")


def visible_rooms():
    return Room.objects.all().order_by("archived", "name", "pk")


def _clean(value: str, limit: int, field: str, label: str) -> str:
    text = (value or "").strip()
    if len(text) > limit:
        raise CalendarError("too_long", f"Поле «{label}» длиннее {limit} знаков.", field)
    return text


def validate(*, name: str, capacity, place: str = "", equipment: str = "") -> dict:
    name = _clean(name, 150, "name", "Название")
    if not name:
        raise CalendarError("required", "Заполните название переговорной.", "name")
    try:
        capacity = int(capacity)
    except (TypeError, ValueError):
        raise CalendarError("bad_capacity", "Вместимость — целое число от 1 до 1000.", "capacity") from None
    if not 1 <= capacity <= 1000:
        raise CalendarError("bad_capacity", "Вместимость — целое число от 1 до 1000.", "capacity")
    return {"name": name, "capacity": capacity, "place": _clean(place, 255, "place", "Место"),
            "equipment": _clean(equipment, 1000, "equipment", "Оборудование")}


def _require(actor) -> None:
    if getattr(actor, "state", "") != "active" or not can_manage(actor):
        raise CalendarError("forbidden", "Нет права управлять переговорными.")


@transaction.atomic
def create(actor, *, name, capacity, place="", equipment="") -> Room:
    _require(actor)
    data = validate(name=name, capacity=capacity, place=place, equipment=equipment)
    room = Room.objects.create(**data, created_at=timezone.now(), updated_at=timezone.now())
    audit.record("calendar.room_created", actor=actor, object_type="calendar.room", object_id=room.pk,
                 after={"name": room.name, "capacity": room.capacity})
    return room


@transaction.atomic
def update(actor, room: Room, *, name, capacity, place="", equipment="") -> Room:
    _require(actor)
    room = Room.objects.select_for_update().get(pk=room.pk)
    data = validate(name=name, capacity=capacity, place=place, equipment=equipment)
    for key, value in data.items():
        setattr(room, key, value)
    room.updated_at = timezone.now()
    room.save()
    audit.record("calendar.room_updated", actor=actor, object_type="calendar.room", object_id=room.pk,
                 after={"name": room.name, "capacity": room.capacity})
    return room


@transaction.atomic
def archive(actor, room: Room, archived: bool = True) -> Room:
    _require(actor)
    room = Room.objects.select_for_update().get(pk=room.pk)
    room.archived = bool(archived)
    room.updated_at = timezone.now()
    room.save(update_fields=["archived", "updated_at"])
    audit.record("calendar.room_archived" if room.archived else "calendar.room_unarchived", actor=actor,
                 object_type="calendar.room", object_id=room.pk, after={"archived": room.archived})
    return room


def _new_event(start_at, end_at, recurrence_rule, recurrence_until):
    return Event(start_at=start_at, end_at=end_at, recurrence=recurrence_rule,
                 recurrence_until=recurrence_until)


def _window(start_at, end_at, recurrence_rule, recurrence_until):
    if recurrence_rule == "none" or recurrence_until is None:
        return start_at, max(end_at, start_at + timedelta(days=1))
    until = datetime.combine(recurrence_until + timedelta(days=1), datetime.min.time(), tzinfo=MOSCOW)
    return start_at, until


def assign(room_id, *, start_at, end_at, recurrence_rule="none", recurrence_until=None,
           exclude_event=None) -> Room:
    """Заблокировать комнату и проверить пересечение с активными событиями и повторами."""
    if room_id is None:
        return None
    try:
        room = Room.objects.select_for_update().get(pk=getattr(room_id, "pk", room_id))
    except Room.DoesNotExist:
        raise CalendarError("room_missing", "Переговорная не найдена.", "room") from None
    if room.archived:
        raise CalendarError("room_archived", "Переговорная в архиве.", "room")
    window_start, window_end = _window(start_at, end_at, recurrence_rule, recurrence_until)
    candidate = _new_event(start_at, end_at, recurrence_rule, recurrence_until)
    new_starts = list(recurrence.occurrences(candidate, window_start, window_end))
    length = end_at - start_at
    existing = Event.objects.filter(room=room, state=Event.State.ACTIVE).exclude(
        pk=exclude_event.pk if exclude_event is not None else None)
    for event in existing:
        existing_length = event.end_at - event.start_at
        for start in recurrence.occurrences(event, window_start, window_end):
            end = start + existing_length
            for new_start in new_starts:
                if start < new_start + length and end > new_start:
                    raise CalendarError("room_conflict", "Переговорная занята в это время.", "room")
    return room


def schedule(actor, room: Room, start_at, end_at):
    """Занятость комнаты: интервал, название (если событие видно) или «занято»."""
    from . import access

    rows = []
    for event in Event.objects.filter(room=room, state=Event.State.ACTIVE).prefetch_related("participants"):
        length = event.end_at - event.start_at
        for start in recurrence.occurrences(event, start_at, end_at):
            end = start + length
            if start < end_at and end > start_at:
                title = event.title if access.can_view_event(actor, event) else "Занято"
                rows.append({"start_at": start, "end_at": end, "title": title})
    rows.sort(key=lambda row: (row["start_at"], row["title"]))
    return rows