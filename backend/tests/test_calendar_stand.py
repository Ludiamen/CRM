"""T-16004/T-16005: сброс данных встреч на стенде (FR-946)."""
from unittest import mock

import pytest
from django.utils import timezone

from tests import factories

pytestmark = pytest.mark.django_db


def test_stand_reset_clears_calendar_data():
    from apps.calendar import stand
    from apps.calendar.models import (
        AgendaItem, Calendar, Event, EventParticipant, Meeting, ProtocolItem)

    user = factories.make_user()
    calendar = Calendar.objects.create(kind="user", owner_user=user)
    now = timezone.now()
    event = Event.objects.create(calendar=calendar, title="Событие", start_at=now,
                                 end_at=now + timezone.timedelta(hours=1), organizer=user)
    EventParticipant.objects.create(event=event, user=user, status="organizer")
    meeting = Meeting.objects.create(event=event)
    AgendaItem.objects.create(meeting=meeting, position=1, title="Вопрос")
    ProtocolItem.objects.create(meeting=meeting, position=1, text="Решение")

    # В тесте обе схемы — одна база, а строки ещё не зафиксированы: сброс идёт соединением `default`.
    with mock.patch.object(stand, "connections", mock.Mock(databases={"default": None})):
        stand.stand_reset()

    for model in (ProtocolItem, AgendaItem, Meeting, EventParticipant, Event, Calendar):
        assert model.objects.count() == 0
