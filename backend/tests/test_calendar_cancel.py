"""FR-905, FR-933: мягкая отмена события (этап 2)."""
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from tests import support

pytestmark = pytest.mark.django_db


def _event(actor):
    from apps.calendar.services import events

    start = datetime(2026, 12, 1, 10, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    return events.create_event(actor, kind="user", title="Встреча", start_at=start,
                               end_at=start.replace(hour=11))


def test_cancel_keeps_event_and_forbids_edit():
    from apps.calendar.services import events
    from apps.calendar.services.errors import CalendarError

    actor = support.make_employee()
    event = _event(actor)
    events.cancel_event(actor, event, reason="Не нужно")
    event.refresh_from_db()
    assert event.state == "cancelled" and event.cancel_reason == "Не нужно"
    with pytest.raises(CalendarError):
        events.update_event(actor, event, expected_revision=event.revision, title="Другое")
    with pytest.raises(CalendarError):
        events.cancel_event(actor, event)


def test_stranger_cannot_cancel():
    from apps.calendar.services import events
    from apps.calendar.services.errors import CalendarError

    owner = support.make_employee()
    stranger = support.make_employee()
    event = _event(owner)
    with pytest.raises(CalendarError):
        events.cancel_event(stranger, event)
