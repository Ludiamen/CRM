"""FR-907…909: вхождения серии в окне (этап 4, расчёт подготовлен на этапе 2)."""
import pytest

from tests import support

pytestmark = pytest.mark.django_db


def test_monthly_skips_missing_day():
    from datetime import date, datetime, time

    from django.utils import timezone

    from apps.calendar.services import recurrence
    from tests import support

    actor = support.make_employee()
    start = timezone.make_aware(datetime.combine(date(2026, 1, 31), time(10, 0)))
    event = support.model("calendar.Event").objects.create(
        calendar=support.model("calendar.Calendar").objects.create(kind="user", owner_user=actor),
        title="Серия", start_at=start, end_at=start + timezone.timedelta(hours=1), organizer=actor,
        recurrence="monthly", recurrence_until=date(2026, 3, 31))
    days = [item.date() for item in recurrence.occurrences(event, start, timezone.make_aware(
        datetime.combine(date(2026, 4, 1), time(0, 0))))]
    assert days == [date(2026, 1, 31), date(2026, 3, 31)]


def _series(actor, **over):
    from datetime import datetime, time
    from zoneinfo import ZoneInfo

    from tests import support

    start = datetime.combine(__import__("datetime").date(2026, 1, 1), time(10, 0),
                             tzinfo=ZoneInfo("Europe/Moscow"))
    values = dict(calendar=support.model("calendar.Calendar").objects.get_or_create(
        kind="user", owner_user=actor)[0], title="Серия", start_at=start,
        end_at=start.replace(hour=11), organizer=actor)
    values.update(over)
    return support.model("calendar.Event").objects.create(**values)


def test_daily_limit_is_366_occurrences():
    from datetime import date, timedelta

    from apps.calendar.services import recurrence
    from apps.calendar.services.errors import CalendarError

    actor = support.make_employee()
    base = __import__("datetime").date(2026, 1, 1)
    recurrence.validate("daily", _series(actor).start_at, base + timedelta(days=365))
    with __import__("pytest").raises(CalendarError):
        recurrence.validate("daily", _series(actor).start_at, base + timedelta(days=366))


def test_weekly_and_all_day_series_occurrences():
    from datetime import timedelta

    from apps.calendar.services import recurrence

    actor = support.make_employee()
    start = _series(actor, recurrence="weekly", recurrence_until=__import__("datetime").date(2026, 2, 1)).start_at
    days = list(recurrence.occurrences(_series(actor, recurrence="weekly",
                                               recurrence_until=__import__("datetime").date(2026, 2, 1)),
                                       start, start + timedelta(days=35)))
    assert len(days) == 5
    from datetime import datetime, time
    from zoneinfo import ZoneInfo

    day = datetime(2026, 1, 1, 0, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    series = _series(actor, all_day=True, start_at=day, end_at=day + timedelta(days=1),
                     recurrence="daily", recurrence_until=__import__("datetime").date(2026, 1, 5))
    assert len(list(recurrence.occurrences(series, day, day + timedelta(days=6)))) == 5


def test_weekly_and_monthly_limits():
    from datetime import date, timedelta

    from apps.calendar.services import recurrence
    from apps.calendar.services.errors import CalendarError

    actor = support.make_employee()
    start = _series(actor).start_at
    recurrence.validate("weekly", start, date(2026, 12, 31))
    recurrence.validate("monthly", start, date(2026, 12, 31))
    with __import__("pytest").raises(CalendarError):
        recurrence.validate("weekly", start, date(2028, 1, 2))


def test_series_update_moves_all_occurrences():
    from datetime import date, timedelta

    from apps.calendar.services import events, recurrence

    actor = support.make_employee()
    series = _series(actor, recurrence="weekly", recurrence_until=date(2026, 2, 1))
    series = events.update_event(actor, series, expected_revision=series.revision,
                                 start_at=series.start_at + timedelta(hours=2),
                                 end_at=series.end_at + timedelta(hours=2))
    days = list(recurrence.occurrences(series, series.start_at, series.start_at + timedelta(days=35)))
    assert days and all(moment.hour == 12 for moment in days)
