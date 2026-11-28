"""FR-924…931: планёрки (этап 5)."""
from datetime import datetime, date
from zoneinfo import ZoneInfo

import pytest

from tests import support

pytestmark = pytest.mark.django_db
MOSCOW = ZoneInfo("Europe/Moscow")


def _meeting():
    from apps.calendar.services import events, meetings

    owner = support.make_employee()
    start = datetime(2026, 12, 1, 10, 0, tzinfo=MOSCOW)
    event = events.create_event(owner, kind="user", title="Планёрка", start_at=start,
                                end_at=start.replace(hour=11))
    return owner, event, meetings.ensure(owner, event)


def test_meeting_states_and_read_only():
    from apps.calendar.services import meetings
    from apps.calendar.services.errors import CalendarError

    owner, event, meeting = _meeting()
    meetings.set_state(owner, meeting.pk, "ongoing")
    meeting.refresh_from_db()
    assert meeting.state == "ongoing" and meeting.started_at is not None
    meetings.set_state(owner, meeting.pk, "finished")
    meeting.refresh_from_db()
    assert meeting.finished_at is not None
    with pytest.raises(CalendarError):
        meetings.save_agenda_item(owner, meeting.pk, title="Поздно")
    meetings.set_state(owner, meeting.pk, "ongoing")
    meetings.save_agenda_item(owner, meeting.pk, title="Снова можно")


def test_invalid_transition_and_participant_cannot_edit():
    from apps.calendar.services import meetings
    from apps.calendar.services.errors import CalendarError

    owner, event, meeting = _meeting()
    with pytest.raises(CalendarError):
        meetings.set_state(owner, meeting.pk, "finished")
    guest = support.make_employee()
    support.model("calendar.EventParticipant").objects.create(event=event, user=guest, status="pending")
    with pytest.raises(CalendarError):
        meetings.set_state(guest, meeting.pk, "ongoing")


def test_cancelled_event_makes_meeting_read_only():
    from apps.calendar.services import events, meetings
    from apps.calendar.services.errors import CalendarError

    owner, event, meeting = _meeting()
    meetings.save_agenda_item(owner, meeting.pk, title="Вопрос")
    events.cancel_event(owner, event)
    with pytest.raises(CalendarError):
        meetings.set_state(owner, meeting.pk, "ongoing")
    with pytest.raises(CalendarError):
        meetings.save_agenda_item(owner, meeting.pk, title="Ещё вопрос")


def test_agenda_order_and_protocol_outside():
    from apps.calendar.services import meetings

    owner, event, meeting = _meeting()
    first = meetings.save_agenda_item(owner, meeting.pk, title="Первый")
    second = meetings.save_agenda_item(owner, meeting.pk, title="Второй")
    meetings.move_agenda_item(owner, meeting.pk, second.pk, -1)
    first.refresh_from_db(); second.refresh_from_db()
    assert second.position < first.position
    row = meetings.save_protocol_item(owner, meeting.pk, text="Вне повестки", outside=True)
    assert row.outside


def test_page_permissions_and_forms(client):
    from tests import support

    owner, event, meeting = _meeting()
    guest = support.make_employee()
    support.model("calendar.EventParticipant").objects.create(event=event, user=guest, status="pending")
    page = support.logged_in(guest).get(f"/meetings/{meeting.pk}/")
    assert page.status_code == 200
    assert "Добавить вопрос" not in page.content.decode()
    page = support.logged_in(owner).get(f"/meetings/{meeting.pk}/")
    assert "Добавить вопрос" in page.content.decode()
    stranger = support.make_employee()
    assert support.logged_in(stranger).get(f"/meetings/{meeting.pk}/").status_code == 403


def test_meeting_is_enabled_from_event_card(client):
    from datetime import datetime

    from tests import support
    from apps.calendar.services import events

    owner = support.make_employee()
    start = datetime(2026, 12, 1, 10, 0, tzinfo=MOSCOW)
    event = events.create_event(owner, kind="user", title="Будущая планёрка", start_at=start,
                                end_at=start.replace(hour=11))
    client = support.logged_in(owner)
    card = client.get(f"/meetings/events/{event.pk}/")
    assert "Сделать планёркой" in card.content.decode()
    response = client.post(f"/meetings/events/{event.pk}/meeting/")
    assert response.status_code == 302
    meeting = event.meeting
    page = client.get(f"/meetings/{meeting.pk}/")
    assert page.status_code == 200 and "Повестка" in page.content.decode()
