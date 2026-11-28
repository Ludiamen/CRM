"""FR-914…918: контрактные тесты среза 016 (этап 3).

До реализации этапа помечены `xfail`: тест падает по причине отсутствия службы, а не синтаксиса.
После задачи этапа маркер снимается вместе с реализацией.
"""
import pytest

pytestmark = [pytest.mark.django_db, pytest.mark.xfail(reason="этап 3: реализация ещё не начата", strict=True)]


def test_answer_maybe_with_comment():
    from django.utils import timezone

    from apps.calendar.services import participants
    from tests import support

    actor = support.make_employee()
    guest = support.make_employee()
    now = timezone.now()
    event = support.model("calendar.Event").objects.create(
        calendar=support.model("calendar.Calendar").objects.create(kind="user", owner_user=actor),
        title="Встреча", start_at=now, end_at=now + timezone.timedelta(hours=1), organizer=actor)
    support.model("calendar.EventParticipant").objects.create(event=event, user=guest, status="pending")
    participants.answer(guest, event, "maybe", comment="Уточню")
    row = event.participants.get(user=guest)
    assert (row.status, row.comment, row.answer_count) == ("maybe", "Уточню", 1)
