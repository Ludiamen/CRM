"""Занятость для планировщика (PLAN-016, T-16023, T-16024; SPEC-016, FR-919…922).

Возвращает только интервалы `[начало, конец)`, без названий, мест и состава чужих событий.
"""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from apps.core.models import User

from ..models import EventParticipant
from . import recurrence
from .errors import CalendarError

MOSCOW = ZoneInfo("Europe/Moscow")
BUSY = (EventParticipant.Status.PENDING, EventParticipant.Status.ACCEPTED, EventParticipant.Status.MAYBE,
        EventParticipant.Status.ORGANIZER)
MAX_WINDOW = timedelta(days=31)


def _merge(intervals):
    ordered = sorted(intervals)
    merged = []
    for start, end in ordered:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def conflicts(actor, user_ids, start_at, end_at, *, exclude_event=None) -> list[int]:
    """Кого из сотрудников занимает встреча в интервале `[start_at, end_at)`; без названий."""
    wanted = [int(pk) for pk in user_ids or ()]
    if not wanted or start_at is None or end_at is None or end_at <= start_at:
        return []
    query = (EventParticipant.objects.filter(user_id__in=wanted, status__in=BUSY,
                                           event__state="active", event__end_at__gt=start_at,
                                           event__start_at__lt=end_at))
    if exclude_event is not None:
        query = query.exclude(event_id=exclude_event.pk)
    return sorted(set(query.values_list("user_id", flat=True)))


def busy(actor, user_ids, start_at, end_at) -> dict:
    """Интервалы занятости по сотрудникам; недоступность считается занятостью на весь день."""
    wanted = sorted({int(pk) for pk in user_ids or ()})
    if start_at is None or end_at is None or end_at <= start_at:
        raise CalendarError("window_invalid", "Укажите период планировщика.")
    if end_at - start_at > MAX_WINDOW:
        raise CalendarError("window_too_long", "Период планировщика — не больше 31 дня.")
    result = {pk: [] for pk in wanted}
    if not wanted:
        return result
    rows = (EventParticipant.objects.filter(user_id__in=wanted, status__in=BUSY, event__state="active")
            .select_related("event"))
    for row in rows:
        event = row.event
        if event.recurrence == "none":
            if event.start_at < end_at and event.end_at > start_at:
                result[row.user_id].append((max(event.start_at, start_at), min(event.end_at, end_at)))
            continue
        if event.start_at >= end_at or (event.recurrence_until and
                                        event.recurrence_until < start_at.astimezone(MOSCOW).date()):
            continue
        for moment in recurrence.occurrences(event, start_at, end_at):
            length = event.end_at - event.start_at
            result[row.user_id].append((max(moment, start_at), min(moment + length, end_at)))
    today = start_at.astimezone(MOSCOW).date()
    horizon = end_at.astimezone(MOSCOW).date()
    unavailable = User.objects.filter(pk__in=wanted, unavailable_until__gte=today,
                                      unavailable_until__lte=horizon + timedelta(days=1))
    for user in unavailable:
        if user.unavailable_until is None:
            continue
        day = today
        while day <= min(user.unavailable_until, horizon):
            local = datetime.combine(day, time(0, 0), tzinfo=MOSCOW)
            result[user.pk].append((max(local, start_at), min(local + timedelta(days=1), end_at)))
            day += timedelta(days=1)
    return {pk: _merge(intervals) for pk, intervals in result.items()}
