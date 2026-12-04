"""Занятость и отсутствия сотрудников (SPEC-025, FR-1048; SPEC-012, FR-765).

Согласованные отсутствия — источник недоступности для автораспределения заявок
и планировщика встреч. Предварительные копии старой отметки не участвуют.
"""
import datetime
from zoneinfo import ZoneInfo

from django.db.models import Q

from apps.core.models import User
from apps.core.widgets import moscow_today
from apps.org.models import Absence


def _canonical():
    return Q(legacy_stage__isnull=True) | Q(legacy_stage=Absence.LegacyStage.FINAL)


def _covered(day):
    return Absence.objects.filter(state=Absence.State.APPROVED, start_date__lte=day, end_date__gte=day).filter(
        _canonical())


def is_unavailable(user: User, on_date: datetime.date | None = None) -> bool:
    """Недоступен ли `user` на дату (по умолчанию сегодня по Москве); дата включительно."""
    return _covered(on_date or moscow_today()).filter(user_id=user.pk).exists()


def unavailable_ids(ids, on_date: datetime.date | None = None) -> set[int]:
    """Номера недоступных сотрудников из `ids` на дату; один запрос."""
    wanted = list(ids)
    if not wanted:
        return set()
    return set(_covered(on_date or moscow_today()).filter(user_id__in=wanted)
               .values_list("user_id", flat=True).distinct())


def busy_ranges(user_ids, start, end) -> dict[int, list[tuple[datetime.date, datetime.date]]]:
    """Периоды отсутствия, пересекающие окно; даты включительные, окно обрезается."""
    wanted = sorted({int(pk) for pk in user_ids or ()})
    if not wanted or start is None or end is None or end <= start:
        return {}
    moscow = ZoneInfo("Europe/Moscow")
    if hasattr(start, "astimezone"):
        first = start.astimezone(moscow).date()
    else:
        first = start
    if hasattr(end, "astimezone"):
        local_end = end.astimezone(moscow)
        last = local_end.date()
        if local_end.time() == datetime.time(0, 0):
            last -= datetime.timedelta(days=1)
    else:
        last = end
    rows = (Absence.objects.filter(user_id__in=wanted, state=Absence.State.APPROVED,
                                   start_date__lte=last, end_date__gte=first)
            .filter(_canonical()).values_list("user_id", "start_date", "end_date"))
    result: dict[int, list] = {pk: [] for pk in wanted}
    for user_id, start_date, end_date in rows:
        result[user_id].append((max(start_date, first), min(end_date, last)))
    for user_id, ranges in result.items():
        ranges.sort()
        merged = []
        for begin, finish in ranges:
            if merged and begin <= merged[-1][1] + datetime.timedelta(days=1):
                merged[-1] = (merged[-1][0], max(merged[-1][1], finish))
            else:
                merged.append((begin, finish))
        result[user_id] = merged
    return result

