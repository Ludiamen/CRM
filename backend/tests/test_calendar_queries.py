"""NFR-755: SQL-бюджет планировщика (этап 4)."""
from datetime import timedelta

import pytest

from tests import support

pytestmark = pytest.mark.django_db


def test_planner_query_budget():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    from apps.calendar.services import availability, events

    mos = ZoneInfo("Europe/Moscow")
    now = datetime(2026, 12, 1, 10, 0, tzinfo=mos)
    people = [support.make_employee() for _ in range(20)]
    for person in people:
        events.create_event(person, kind="user", title="Занято", start_at=now, end_at=now + timedelta(hours=1))
    with CaptureQueriesContext(connection) as queries:
        availability.busy(people[0], [person.pk for person in people], now, now + timedelta(days=1))
    assert len(queries) <= 8
