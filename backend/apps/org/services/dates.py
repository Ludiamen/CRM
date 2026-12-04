"""Календарные помощники `org` (SPEC-026, FR-1070): месяцы и московская дата."""
from datetime import date

from django.utils import timezone


def add_months(day: date, months: int) -> date:
    """Дата через `months` календарных месяцев; день прижимается к концу месяца."""
    month = day.month - 1 + months
    year = day.year + month // 12
    month = month % 12 + 1
    import calendar as _calendar

    return day.replace(year=year, month=month, day=min(day.day, _calendar.monthrange(year, month)[1]))


def moscow_today() -> date:
    """Сегодняшняя дата по Москве (TIME_ZONE проекта)."""
    return timezone.localdate()