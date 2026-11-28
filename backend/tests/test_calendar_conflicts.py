"""FR-906: пересечения — предупреждение, не запрет (этап 2, через занятость этапа 4)."""
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from tests import support

pytestmark = pytest.mark.django_db


def test_conflict_is_warning_not_error():
    from apps.calendar.services import availability, events

    actor = support.make_employee()
    guest = support.make_employee()
    start = datetime(2026, 12, 1, 10, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    events.create_event(guest, kind="user", title="Своя", start_at=start,
                        end_at=start.replace(hour=11))
    busy = availability.busy(actor, [guest.pk], start, start.replace(hour=12))
    assert busy[guest.pk]


def test_declined_meeting_does_not_conflict():
    from apps.calendar.models import EventParticipant
    from apps.calendar.services import availability, events

    actor = support.make_employee()
    guest = support.make_employee()
    start = datetime(2026, 12, 1, 10, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    event = events.create_event(guest, kind="user", title="Своя", start_at=start,
                                end_at=start.replace(hour=11))
    EventParticipant.objects.filter(event=event, user=guest).update(status="declined")
    assert availability.busy(actor, [guest.pk], start, start.replace(hour=12))[guest.pk] == []
