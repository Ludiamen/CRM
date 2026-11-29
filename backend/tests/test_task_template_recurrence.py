from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

import pytest

MOSCOW = ZoneInfo("Europe/Moscow")


def moment(year, month, day, hour=9, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=MOSCOW)


def rule(**overrides):
    from apps.tasks.services.template_recurrence import Rule

    return Rule(**({"start_date": date(2027, 1, 6), "at": time(9), "frequency": "daily"} | overrides))


def test_first_day_and_monday_anchor():
    from apps.tasks.services.template_recurrence import latest_due, next_due

    daily = rule(interval=2)
    assert next_due(daily, after=moment(2027, 1, 5)) == moment(2027, 1, 6)
    assert next_due(daily, after=moment(2027, 1, 6)) == moment(2027, 1, 8)
    weekly = rule(frequency="weekly", interval=2, weekdays=(1, 5))
    assert next_due(weekly, after=moment(2027, 1, 1)) == moment(2027, 1, 8)
    assert next_due(weekly, after=moment(2027, 1, 8)) == moment(2027, 1, 18)
    assert latest_due(weekly, after=moment(2027, 1, 8), now=moment(2027, 1, 20)) == moment(2027, 1, 18)


def test_month_missing_day_and_leap_year():
    from apps.tasks.services.template_recurrence import latest_due, next_due

    monthly = rule(frequency="monthly", month_day=31)
    assert next_due(monthly, after=moment(2027, 1, 31)) == moment(2027, 3, 31)
    assert latest_due(monthly, after=moment(2027, 1, 1), now=moment(2027, 3, 2)) == moment(2027, 1, 31)
    leap = rule(start_date=date(2027, 2, 1), frequency="monthly", interval=12, month_day=29)
    assert next_due(leap, after=moment(2027, 2, 1)) == moment(2028, 2, 29)


def test_inclusive_end_and_exclusive_cursor():
    from apps.tasks.services.template_recurrence import latest_due, next_due

    ended = rule(end_date=date(2027, 1, 7))
    assert latest_due(ended, after=moment(2027, 1, 6), now=moment(2027, 2, 1)) == moment(2027, 1, 7)
    assert latest_due(ended, after=moment(2027, 1, 7), now=moment(2027, 2, 1)) is None
    assert next_due(ended, after=moment(2027, 1, 7)) is None
    assert next_due(ended, after=moment(2027, 1, 7, 8, 59)) == moment(2027, 1, 7)


def test_moscow_date_roundtrip():
    from apps.tasks.services.template_recurrence import latest_due

    midnight = rule(at=time(0, 10))
    now = datetime(2027, 1, 5, 21, 10, tzinfo=timezone.utc)
    assert latest_due(midnight, after=now.replace(minute=9), now=now) == moment(2027, 1, 6, 0, 10)


def test_long_gap_returns_only_latest():
    from apps.tasks.services.template_recurrence import latest_due

    start = moment(2027, 1, 6)
    assert latest_due(rule(), after=start, now=moment(9621, 12, 30)) == moment(9621, 12, 30)


def test_impossible_monthly_rule_is_bounded():
    from apps.tasks.services.template_recurrence import next_due

    february = rule(start_date=date(2027, 2, 1), frequency="monthly", interval=12, month_day=30)
    assert next_due(february, after=moment(2027, 2, 1)) is None


@pytest.mark.parametrize("changes", [
    {"interval": 0}, {"frequency": "yearly"}, {"frequency": "weekly"},
    {"frequency": "monthly", "month_day": 32}, {"end_date": date(2027, 1, 5)},
    {"end_date": date(2027, 1, 7), "max_runs": 2}, {"deadline_days": 3651},
])
def test_rule_rejects_invalid_values(changes):
    from apps.tasks.services.errors import TasksError

    with pytest.raises(TasksError):
        rule(**changes)
