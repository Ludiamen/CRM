"""Занятость для планировщика (PLAN-016, T-16023, T-16024; SPEC-016, FR-919…922).

Возвращает только интервалы `[начало, конец)`, без названий, мест и состава чужих событий.
"""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.db.models import Q

from apps.core.models import User

from ..models import EventParticipant
from . import recurrence
from .errors import CalendarError

MOSCOW = ZoneInfo("Europe/Moscow")
BUSY = (EventParticipant.Status.PENDING, EventParticipant.Status.ACCEPTED, EventParticipant.Status.MAYBE,
        EventParticipant.Status.ORGANIZER)


def _merge(intervals):
    ordered = sorted(intervals)
    merged = []
    for start, end in ordered:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def busy(actor, user_ids, start_at, end_at, *, exclude_event=None, max_window_days=31) -> dict:
    """Интервалы занятости по сотрудникам; недоступность считается занятостью на весь день."""
    requested = sorted({int(pk) for pk in user_ids or ()})
    if start_at is None or end_at is None or end_at <= start_at:
        raise CalendarError("window_invalid", "Укажите период планировщика.")
    if end_at - start_at > timedelta(days=max_window_days):
        raise CalendarError("window_too_long", f"Период планировщика — не больше {max_window_days} дней.")
    if not requested:
        return {}
    valid = set(User.objects.filter(pk__in=requested, state__in=("active", "blocked"))
                .values_list("pk", flat=True))
    wanted = [pk for pk in requested if pk in valid]
    result = {pk: [] for pk in wanted}
    if not wanted:
        return result
    window_start_date = start_at.astimezone(MOSCOW).date()
    relevant = (Q(event__recurrence="none", event__start_at__lt=end_at, event__end_at__gt=start_at)
                | (~Q(event__recurrence="none") & Q(event__start_at__lt=end_at)
                   & (Q(event__recurrence_until__isnull=True)
                      | Q(event__recurrence_until__gte=window_start_date))))
    rows = (EventParticipant.objects.filter(user_id__in=wanted, status__in=BUSY, event__state="active")
            .filter(relevant).select_related("event"))
    if exclude_event is not None:
        rows = rows.exclude(event_id=exclude_event.pk)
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
    from apps.org.services import availability as absence_availability

    for user_id, ranges in absence_availability.busy_ranges(wanted, start_at, end_at).items():
        for begin, finish_date in ranges:
            from_at = datetime.combine(begin, time(0, 0), tzinfo=MOSCOW)
            to_at = datetime.combine(finish_date + timedelta(days=1), time(0, 0), tzinfo=MOSCOW)
            from_at, to_at = max(from_at, start_at), min(to_at, end_at)
            if from_at < to_at:
                result[user_id].append((from_at, to_at))
    from ..models import ExternalBusy

    rows = (ExternalBusy.objects
            .filter(calendar__owner_id__in=wanted, calendar__enabled=True,
                    start_at__lt=end_at, end_at__gt=start_at)
            .values_list("calendar__owner_id", "start_at", "end_at"))
    for owner_id, begin, finish in rows:
        result[owner_id].append((max(begin, start_at), min(finish, end_at)))
    return {pk: _merge(intervals) for pk, intervals in result.items()}

# Недоступность сотрудника теперь приходит из `org.services.availability.busy_ranges`;
# прежнее чтение `User.unavailable_until` удалено вместе с полями (срез 025, cutover).
