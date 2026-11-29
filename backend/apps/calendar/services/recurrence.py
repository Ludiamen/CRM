"""Повторы событий: проверка правила и вычисление вхождений в окне (PLAN-016, T-16021).

Серия — одна строка `Event`; вхождения не материализуются. Расчёт идёт по московскому календарю,
дата «до» включается в серию, пределы — 366 дней и 366 вхождений.
"""
import calendar as stdlib_calendar
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .errors import CalendarError

MOSCOW = ZoneInfo("Europe/Moscow")
MAX_DAYS = 366
MAX_OCCURRENCES = 366


def local_date(moment: datetime) -> date:
    return moment.astimezone(MOSCOW).date()


def validate(rule: str, start_at: datetime, until: date | None) -> None:
    if rule == "none":
        if until is not None:
            raise CalendarError("recurrence_until_unexpected", "У события без повтора не бывает даты «до».",
                                "recurrence_until")
        return
    if rule not in ("daily", "weekly", "monthly"):
        raise CalendarError("recurrence_unknown", "Неизвестное правило повтора.", "recurrence")
    first = local_date(start_at)
    if until is None:
        raise CalendarError("recurrence_until_required", "Укажите дату, до которой повторять событие.",
                            "recurrence_until")
    if until < first:
        raise CalendarError("recurrence_until_past", "Дата «до» не может быть раньше первого вхождения.",
                            "recurrence_until")
    if (until - first).days > MAX_DAYS:
        raise CalendarError("recurrence_too_long", "Серия не может длиться дольше 366 дней.", "recurrence_until")
    if count_in_range(first, until, rule) > MAX_OCCURRENCES:
        raise CalendarError("recurrence_too_many", "В серии не может быть больше 366 вхождений.",
                            "recurrence_until")


def _month_day(first: date, year: int, month: int):
    day = first.day
    if day > stdlib_calendar.monthrange(year, month)[1]:
        return None
    return date(year, month, day)


def count_in_range(first: date, until: date, rule: str) -> int:
    if rule == "daily":
        return (until - first).days + 1
    if rule == "weekly":
        return (until - first).days // 7 + 1
    total = 0
    year, month = first.year, first.month
    while (year, month) <= (until.year, until.month):
        moment = _month_day(first, year, month)
        if moment is not None and first <= moment <= until:
            total += 1
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return total


def occurrences(event, window_start: datetime, window_end: datetime):
    """Вхождения события в окне `[window_start, window_end)`; без перебора каждого дня."""
    start_local = event.start_at.astimezone(MOSCOW)
    first = start_local.date()
    if event.recurrence == "none":
        if event.start_at < window_end and event.end_at > window_start:
            yield event.start_at
        return
    until = event.recurrence_until
    length = event.end_at - event.start_at
    day = first
    produced = 0
    while day <= until and produced < MAX_OCCURRENCES:
        moment = datetime.combine(day, start_local.time(), tzinfo=MOSCOW)
        if moment < window_end and moment + length > window_start:
            yield moment
        produced += 1
        if event.recurrence == "daily":
            day += timedelta(days=1)
        elif event.recurrence == "weekly":
            day += timedelta(days=7)
        else:
            year, month = day.year, day.month + 1
            if month == 13:
                year, month = year + 1, 1
            candidate = _month_day(first, year, month)
            if candidate is None:
                # Месяца без нужного числа нет: идём к следующему, не сдвигая день серии.
                month += 1
                if month == 13:
                    year, month = year + 1, 1
                candidate = _month_day(first, year, month)
            if candidate is None:
                break
            day = candidate
    return
