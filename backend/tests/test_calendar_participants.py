"""FR-912, FR-913, FR-915: контрактные тесты среза 016 (этап 3).

До реализации этапа помечены `xfail`: тест падает по причине отсутствия службы, а не синтаксиса.
После задачи этапа маркер снимается вместе с реализацией.
"""
import pytest

pytestmark = [pytest.mark.django_db, pytest.mark.xfail(reason="этап 3: реализация ещё не начата", strict=True)]


def test_invite_adds_participants():
    from django.utils import timezone

    from apps.calendar.services import participants
    from tests import support

    actor = support.make_employee()
    guest = support.make_employee()
    now = timezone.now()
    event = support.model("calendar.Event").objects.create(
        calendar=support.model("calendar.Calendar").objects.create(kind="user", owner_user=actor),
        title="Встреча", start_at=now, end_at=now + timezone.timedelta(hours=1), organizer=actor)
    participants.invite(actor, event, user_ids=[guest.pk])
    assert event.participants.filter(user=guest, status="pending").exists()
