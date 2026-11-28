"""FR-919…923: контрактные тесты среза 016 (этап 4).

До реализации этапа помечены `xfail`: тест падает по причине отсутствия службы, а не синтаксиса.
После задачи этапа маркер снимается вместе с реализацией.
"""
import pytest

pytestmark = [pytest.mark.django_db, pytest.mark.xfail(reason="этап 4: реализация ещё не начата", strict=True)]


def test_busy_intervals_are_half_open():
    from django.utils import timezone

    from apps.calendar.services import availability
    from tests import support

    actor = support.make_employee()
    start = timezone.now().replace(hour=9, minute=0, second=0, microsecond=0)
    event = support.model("calendar.Event").objects.create(
        calendar=support.model("calendar.Calendar").objects.create(kind="user", owner_user=actor),
        title="Встреча", start_at=start + timezone.timedelta(hours=2),
        end_at=start + timezone.timedelta(hours=3), organizer=actor)
    support.model("calendar.EventParticipant").objects.create(event=event, user=actor, status="accepted")
    result = availability.busy(actor, [actor.pk], start, start + timezone.timedelta(days=1))
    intervals = result[actor.pk]
    assert any(from_at <= start + timezone.timedelta(hours=2) and to_at >= start + timezone.timedelta(hours=3)
               for from_at, to_at in intervals)
    later = start + timezone.timedelta(hours=3, minutes=15)
    assert not any(from_at <= later < to_at for from_at, to_at in intervals)
