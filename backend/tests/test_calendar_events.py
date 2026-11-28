"""FR-901…904, FR-941: поля события, границы времени и повтора (этап 2)."""
from datetime import datetime, time
from zoneinfo import ZoneInfo

import pytest

from tests import support

pytestmark = pytest.mark.django_db
MOSCOW = ZoneInfo("Europe/Moscow")


def _moment(day: int, hour: int, minute: int = 0):
    return datetime(2026, 12, day, hour, minute, tzinfo=MOSCOW)


def _create(actor, **over):
    from apps.calendar.services import events

    values = {"kind": "user", "title": "Встреча", "start_at": _moment(1, 10),
              "end_at": _moment(1, 11), "description": "", "place": ""}
    values.update(over)
    return events.create_event(actor, **values)


def test_event_is_created_with_organizer():
    from apps.calendar.models import EventParticipant

    actor = support.make_employee()
    event = _create(actor)
    assert event.state == "active" and event.revision == 1
    assert EventParticipant.objects.get(event=event, user=actor).status == "organizer"


def test_event_rejects_cross_midnight_and_short_and_long():
    from apps.calendar.services.errors import CalendarError

    actor = support.make_employee()
    with pytest.raises(CalendarError):
        _create(actor, start_at=_moment(1, 23, 30), end_at=_moment(2, 0, 30))
    with pytest.raises(CalendarError):
        _create(actor, start_at=_moment(1, 10), end_at=_moment(1, 10, 4))
    with pytest.raises(CalendarError):
        _create(actor, start_at=_moment(1, 10), end_at=_moment(2, 10))


def test_five_minute_boundary_is_allowed():
    actor = support.make_employee()
    event = _create(actor, start_at=_moment(1, 10), end_at=_moment(1, 10, 5))
    assert event.end_at - event.start_at == __import__("datetime").timedelta(minutes=5)


def test_all_day_event_is_exactly_one_day():
    from datetime import timedelta

    from apps.calendar.services.errors import CalendarError

    actor = support.make_employee()
    event = _create(actor, all_day=True, start_at=_moment(1, 0), end_at=_moment(2, 0))
    assert event.all_day and event.end_at - event.start_at == timedelta(days=1)
    with pytest.raises(CalendarError):
        _create(actor, all_day=True, start_at=_moment(1, 0), end_at=_moment(3, 0))


def test_recurrence_requires_until_and_limits():
    from datetime import date, timedelta

    from apps.calendar.services.errors import CalendarError

    actor = support.make_employee()
    with pytest.raises(CalendarError):
        _create(actor, recurrence_rule="daily")
    with pytest.raises(CalendarError):
        _create(actor, recurrence_rule="daily", recurrence_until=date(2026, 11, 30))
    with pytest.raises(CalendarError):
        _create(actor, recurrence_rule="daily", recurrence_until=date(2028, 1, 1))
    series = _create(actor, recurrence_rule="daily", recurrence_until=date(2027, 1, 1))
    assert series.recurrence == "daily"
    assert (series.recurrence_until - series.start_at.astimezone(MOSCOW).date()) <= timedelta(days=366)


def test_bus_event_carries_no_participants(django_capture_on_commit_callbacks):
    from apps.core import events as bus

    seen = []

    def handler(**data):
        seen.append(data)

    bus.subscribe("calendar.event_created", handler)
    try:
        actor = support.make_employee()
        with django_capture_on_commit_callbacks(execute=True):
            event = _create(actor)
    finally:
        bus.unsubscribe("calendar.event_created", handler)
    assert seen and seen[0]["calendar_event_id"] == event.pk
    assert seen[0]["revision"] == 1 and seen[0]["calendar_kind"] == "user"
    assert "participant_ids" not in seen[0]
    assert seen[0]["dedupe_key"].startswith(f"calendar-event:{event.pk}:1")


def test_bus_changed_and_cancelled(django_capture_on_commit_callbacks):
    from apps.core import events as bus

    seen = []

    def handler(**data):
        seen.append(data)

    bus.subscribe("calendar.event_changed", handler)
    bus.subscribe("calendar.event_cancelled", handler)
    try:
        actor = support.make_employee()
        event = _create(actor)
        with django_capture_on_commit_callbacks(execute=True):
            from apps.calendar.services import events

            events.update_event(actor, event, expected_revision=event.revision, title="Новое")
            events.cancel_event(actor, event)
    finally:
        bus.unsubscribe("calendar.event_changed", handler)
        bus.unsubscribe("calendar.event_cancelled", handler)
    assert [row["kind"] for row in seen] == ["changed", "cancelled"]
    assert seen[0]["changed"] == ["title"] and seen[0]["revision"] == 2
    assert "participant_ids" not in seen[0] and "participant_ids" not in seen[1]
