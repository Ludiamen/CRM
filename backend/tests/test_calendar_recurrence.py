"""FR-907…909: контрактные тесты среза 016 (этап 4).

До реализации этапа помечены `xfail`: тест падает по причине отсутствия службы, а не синтаксиса.
После задачи этапа маркер снимается вместе с реализацией.
"""
import pytest

pytestmark = [pytest.mark.django_db, pytest.mark.xfail(reason="этап 4: реализация ещё не начата", strict=True)]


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
