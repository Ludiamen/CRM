"""FR-919…923: планировщик занятости (этап 4)."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from tests import support

pytestmark = pytest.mark.django_db
MOSCOW = ZoneInfo("Europe/Moscow")


def _day():
    return datetime(2026, 12, 1, 0, 0, tzinfo=MOSCOW)


def _event(user, start, end, status="accepted", title="Чужая встреча"):
    from apps.calendar.models import EventParticipant
    from apps.calendar.services import events

    event = events.create_event(user, kind="user", title=title, start_at=start, end_at=end)
    if status != "organizer":
        row = event.participants.get(user=user)
        row.status = status
        row.save(update_fields=["status"])
    return event


def test_busy_intervals_are_half_open():
    from apps.calendar.services import availability

    actor = support.make_employee()
    _event(actor, _day() + timedelta(hours=11), _day() + timedelta(hours=12))
    result = availability.busy(actor, [actor.pk], _day(), _day() + timedelta(days=1))
    intervals = result[actor.pk]
    assert any(from_at <= _day() + timedelta(hours=11) and to_at >= _day() + timedelta(hours=12)
               for from_at, to_at in intervals)
    assert not any(from_at <= _day() + timedelta(hours=12, minutes=15) < to_at for from_at, to_at in intervals)


def test_declined_and_cancelled_do_not_busy():
    from apps.calendar.services import availability, events

    actor = support.make_employee()
    event = _event(actor, _day() + timedelta(hours=11), _day() + timedelta(hours=12), status="declined")
    assert availability.busy(actor, [actor.pk], _day(), _day() + timedelta(days=1))[actor.pk] == []
    events.cancel_event(actor, event)
    assert availability.busy(actor, [actor.pk], _day(), _day() + timedelta(days=1))[actor.pk] == []


def _absence(actor, start, end):
    from apps.org.models import Absence, AbsenceType

    return Absence.objects.create(user=actor, type=AbsenceType.objects.get(code="sick_leave"),
                                  start_date=start, end_date=end, state="approved", author=actor)


def test_unavailable_day_is_busy_without_reason():
    from apps.calendar.services import availability

    actor = support.make_employee()
    _absence(actor, _day().date(), _day().date())
    result = availability.busy(actor, [actor.pk], _day(), _day() + timedelta(days=1))
    assert result[actor.pk] == [(_day(), _day() + timedelta(days=1))]


def test_series_occurrences_count_as_busy():
    from apps.calendar.services import availability

    actor = support.make_employee()
    event = _event(actor, _day() + timedelta(hours=11), _day() + timedelta(hours=12))
    event.recurrence = "daily"
    event.recurrence_until = _day().date() + timedelta(days=3)
    event.save(update_fields=["recurrence", "recurrence_until"])
    result = availability.busy(actor, [actor.pk], _day(), _day() + timedelta(days=4))
    assert len(result[actor.pk]) == 4


def test_window_longer_than_31_days_is_rejected():
    from apps.calendar.services import availability
    from apps.calendar.services.errors import CalendarError

    actor = support.make_employee()
    with pytest.raises(CalendarError):
        availability.busy(actor, [actor.pk], _day(), _day() + timedelta(days=32))


def test_planner_view_returns_intervals_without_titles(client):
    from tests import support

    actor = support.make_employee()
    _event(actor, _day() + timedelta(hours=11), _day() + timedelta(hours=12))
    support.login(client, actor)
    response = client.get("/meetings/planner/", {"users": str(actor.pk),
                                                 "start": _day().isoformat(),
                                                 "end": (_day() + timedelta(days=1)).isoformat()})
    assert response.status_code == 200
    payload = response.json()
    assert payload["users"][str(actor.pk)]
    assert "Чужая встреча" not in response.content.decode()


def test_planner_view_rejects_bad_window(client):
    from tests import support

    actor = support.make_employee()
    support.login(client, actor)
    assert client.get("/meetings/planner/", {"users": str(actor.pk), "start": "x", "end": "y"}).status_code == 400
    assert client.get("/meetings/planner/", {"users": str(actor.pk), "start": _day().isoformat(),
                                             "end": (_day() + timedelta(days=32)).isoformat()}).status_code == 400


def test_long_unavailability_beyond_window_still_marks_days():
    from apps.calendar.services import availability

    actor = support.make_employee()
    _absence(actor, _day().date(), _day().date() + timedelta(days=100))
    result = availability.busy(actor, [actor.pk], _day(), _day() + timedelta(days=2))
    assert result[actor.pk] == [(_day(), _day() + timedelta(days=2))]


def test_dismissed_and_invited_are_not_in_planner():
    from apps.calendar.services import availability
    from tests import factories

    actor = support.make_employee()
    dismissed = factories.make_user(state="dismissed")
    invited = factories.make_user(state="invited")
    result = availability.busy(actor, [actor.pk, dismissed.pk, invited.pk], _day(), _day() + timedelta(days=1))
    assert actor.pk in result and dismissed.pk not in result and invited.pk not in result


def test_31_day_window_is_allowed():
    from apps.calendar.services import availability

    actor = support.make_employee()
    result = availability.busy(actor, [actor.pk], _day(), _day() + timedelta(days=31))
    assert result[actor.pk] == []


def test_planner_view_31_days_and_dismissed_target(client):
    from tests import factories, support

    actor = support.make_employee()
    dismissed = factories.make_user(state="dismissed")
    support.login(client, actor)
    ok = client.get("/meetings/planner/", {"users": f"{actor.pk},{dismissed.pk}",
                                           "start": _day().isoformat(),
                                           "end": (_day() + timedelta(days=31)).isoformat()})
    assert ok.status_code == 200
    assert str(actor.pk) in ok.json()["users"] and str(dismissed.pk) not in ok.json()["users"]
    too_long = client.get("/meetings/planner/", {"users": str(actor.pk), "start": _day().isoformat(),
                                                 "end": (_day() + timedelta(days=32)).isoformat()})
    assert too_long.status_code == 400
