"""Календарная арифметика повторов без перебора пропущенных дат."""
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from math import gcd
from zoneinfo import ZoneInfo

from .errors import TasksError

MOSCOW = ZoneInfo("Europe/Moscow")
LAST_ORDINAL = date.max.toordinal()
MONTH_CYCLE = 4800


def _in_range(value, low, high):
    return type(value) is int and low <= value <= high


@dataclass(frozen=True)
class Rule:
    start_date: date
    at: time
    frequency: str
    interval: int = 1
    weekdays: tuple[int, ...] = ()
    month_day: int | None = None
    end_date: date | None = None
    max_runs: int | None = None
    deadline_days: int | None = None

    def __post_init__(self):
        checks = {
            "start_date": type(self.start_date) is date,
            "at": isinstance(self.at, time) and self.at.tzinfo is None,
            "frequency": self.frequency in ("daily", "weekly", "monthly"),
            "interval": _in_range(self.interval, 1, 365),
            "weekdays": (
                isinstance(self.weekdays, (list, tuple))
                and (bool(self.weekdays) if self.frequency == "weekly" else not self.weekdays)
                and all(_in_range(day, 1, 7) for day in self.weekdays)
            ),
            "month_day": _in_range(self.month_day, 1, 31) if self.frequency == "monthly" else self.month_day is None,
            "end_date": self.end_date is None or (
                type(self.end_date) is date and type(self.start_date) is date and self.end_date >= self.start_date
                and self.max_runs is None
            ),
            "max_runs": self.max_runs is None or _in_range(self.max_runs, 1, 10_000),
            "deadline_days": self.deadline_days is None or _in_range(self.deadline_days, 0, 3650),
        }
        for field, valid in checks.items():
            if not valid:
                raise TasksError("template_rule_invalid", field)
        if (self.end_date or self.start_date).toordinal() + (self.deadline_days or 0) > LAST_ORDINAL:
            raise TasksError("template_rule_invalid", "deadline_days")
        object.__setattr__(self, "weekdays", tuple(sorted(set(self.weekdays))))

    @property
    def last_ordinal(self):
        return self.end_date.toordinal() if self.end_date else LAST_ORDINAL - (self.deadline_days or 0)


def _moment(rule, day):
    return datetime.combine(date.fromordinal(day), rule.at, MOSCOW)


def _bound(rule, instant, *, direction):
    """Первый/последний допустимый календарный день относительно момента."""
    if instant.utcoffset() is None:
        raise ValueError("Плановый момент должен содержать часовой пояс")
    day = instant.astimezone(MOSCOW).date().toordinal()
    scheduled = _moment(rule, day).astimezone(timezone.utc)
    if direction == 1:
        return day + (scheduled <= instant)
    return day - (scheduled > instant)


def _daily(rule, edge, direction):
    start = rule.start_date.toordinal()
    elapsed = edge - start
    cycles = (elapsed + rule.interval - 1) // rule.interval if direction == 1 else elapsed // rule.interval
    return start + cycles * rule.interval


def _weekly(rule, edge, direction):
    monday = rule.start_date.toordinal() - (rule.start_date.isoweekday() - 1)
    period = 7 * rule.interval
    anchor = monday + ((edge - monday) // period) * period
    days = rule.weekdays if direction == 1 else reversed(rule.weekdays)
    for day in days:
        candidate = anchor + day - 1
        if (candidate - edge) * direction >= 0:
            return candidate
    other = rule.weekdays[0] if direction == 1 else rule.weekdays[-1]
    return anchor + direction * period + other - 1


def _month_index(day):
    return (day.year - 1) * 12 + day.month - 1


def _monthly(rule, edge, direction):
    start = _month_index(rule.start_date)
    elapsed = _month_index(date.fromordinal(edge)) - start
    month = start + (elapsed // rule.interval) * rule.interval
    # Плюс один: первая подходящая дата текущего месяца может быть за
    # границей дня, но та же позиция следующего цикла — допустима.
    for _ in range(MONTH_CYCLE // gcd(MONTH_CYCLE, rule.interval) + 1):
        if not start <= month < 9999 * 12:
            return None
        year, zero_month = divmod(month, 12)
        year, number = year + 1, zero_month + 1
        if rule.month_day <= monthrange(year, number)[1]:
            candidate = date(year, number, rule.month_day).toordinal()
            if (candidate - edge) * direction >= 0:
                return candidate
        month += direction * rule.interval
    return None


def _candidate(rule, edge, direction):
    start, end = rule.start_date.toordinal(), rule.last_ordinal
    if not start <= edge <= end:
        return None
    calc = {"daily": _daily, "weekly": _weekly, "monthly": _monthly}[rule.frequency]
    day = calc(rule, edge, direction)
    return _moment(rule, day) if day is not None and start <= day <= end else None


def next_due(rule, *, after):
    """Первый плановый момент строго после `after`."""
    edge = max(rule.start_date.toordinal(), _bound(rule, after, direction=1))
    return _candidate(rule, edge, 1)


def latest_due(rule, *, after, now):
    """Последний плановый момент в интервале `(after, now]`."""
    if after.utcoffset() is None:
        raise ValueError("Плановый момент должен содержать часовой пояс")
    edge = min(rule.last_ordinal, _bound(rule, now, direction=-1))
    result = _candidate(rule, edge, -1)
    if result is not None and result.astimezone(timezone.utc) > after.astimezone(timezone.utc):
        return result
    return None
