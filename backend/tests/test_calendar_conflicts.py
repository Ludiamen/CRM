"""FR-906: контрактные тесты среза 016 (этап 2).

До реализации этапа помечены `xfail`: тест падает по причине отсутствия службы, а не синтаксиса.
После задачи этапа маркер снимается вместе с реализацией.
"""
import pytest
from django.utils import timezone

pytestmark = [pytest.mark.django_db, pytest.mark.xfail(reason="этап 2: реализация ещё не начата", strict=True)]


def test_conflict_is_warning_not_error():
    from apps.calendar.services import availability
    from tests import support

    actor = support.make_employee()
    guest = support.make_employee()
    now = timezone.now()
    Calendar, Event, Participant = (support.model("calendar.Calendar"), support.model("calendar.Event"),
                                     support.model("calendar.EventParticipant"))
    for owner, title in ((actor, "Организатор"), (guest, "Другая встреча")):
        calendar = Calendar.objects.create(kind="user", owner_user=owner)
        event = Event.objects.create(calendar=calendar, title=title, start_at=now,
                                     end_at=now + timezone.timedelta(hours=1), organizer=owner)
        Participant.objects.create(event=event, user=guest, status="accepted")
    assert availability.conflicts(actor, [guest.pk], now, now + timezone.timedelta(hours=2))
