"""FR-902: московское время и хранение UTC (этап 2)."""
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from tests import support

pytestmark = pytest.mark.django_db


def test_moscow_time_is_stored_in_utc():
    from apps.calendar.services import events

    actor = support.make_employee()
    start = datetime(2026, 12, 1, 10, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    event = events.create_event(actor, kind="user", title="Встреча", start_at=start,
                                end_at=start.replace(hour=11))
    event.refresh_from_db()
    assert event.start_at.utcoffset().total_seconds() == 0
    assert event.start_at.astimezone(ZoneInfo("Europe/Moscow")).hour == 10


def test_naive_time_is_rejected():
    from apps.calendar.services.errors import CalendarError
    from apps.calendar.services import events

    actor = support.make_employee()
    with pytest.raises(CalendarError):
        events.create_event(actor, kind="user", title="Встреча", start_at=datetime(2026, 12, 1, 10),
                            end_at=datetime(2026, 12, 1, 11))
