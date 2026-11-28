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


def test_actions_return_404_403_409_422(client):
    from tests import support

    owner, event, meeting = _meeting()
    guest = support.make_employee()
    support.model("calendar.EventParticipant").objects.create(event=event, user=guest, status="pending")
    assert support.logged_in(owner).post("/meetings/999999/state/", {"state": "ongoing"}).status_code == 404
    assert support.logged_in(guest).post(f"/meetings/{meeting.pk}/state/", {"state": "ongoing"}).status_code == 403
    assert support.logged_in(owner).post(f"/meetings/{meeting.pk}/state/", {"state": "finished"}).status_code == 409
    assert support.logged_in(owner).post(f"/meetings/{meeting.pk}/agenda/", {"title": ""}).status_code == 422


def test_done_marker_and_move_are_journaled(client):
    from apps.core.models.audit import AuditEvent
    from tests import support

    owner, event, meeting = _meeting()
    first = support.model("calendar.AgendaItem").objects.create(meeting=meeting, position=1, title="Первый")
    second = support.model("calendar.AgendaItem").objects.create(meeting=meeting, position=2, title="Второй")
    client = support.logged_in(owner)
    assert client.post(f"/meetings/{meeting.pk}/agenda/{first.pk}/done/", {"done": "1"}).status_code == 302
    first.refresh_from_db()
    assert first.done
    client.post(f"/meetings/{meeting.pk}/agenda/{first.pk}/move/", {"direction": "1"})
    actions = list(AuditEvent.objects.filter(object_type="calendar.agenda").values_list("after", flat=True))
    assert any("done" in str(row) for row in actions)
    assert any("move" in str(row) for row in actions)


def test_resume_keeps_started_at():
    from apps.calendar.services import meetings

    owner, event, meeting = _meeting()
    meetings.set_state(owner, meeting.pk, "ongoing")
    meeting.refresh_from_db()
    started = meeting.started_at
    meetings.set_state(owner, meeting.pk, "finished")
    meetings.set_state(owner, meeting.pk, "ongoing")
    meeting.refresh_from_db()
    assert meeting.started_at == started


def test_cancelled_meeting_state_is_409(client):
    from apps.calendar.services import events
    from tests import support

    owner, event, meeting = _meeting()
    events.cancel_event(owner, event)
    assert support.logged_in(owner).post(f"/meetings/{meeting.pk}/state/", {"state": "ongoing"}).status_code == 409


def test_task_forbidden_assignee_returns_422(client):
    from tests import support

    owner, event, meeting = _meeting()
    colleague = support.make_employee()
    support.model("calendar.EventParticipant").objects.create(event=event, user=colleague, status="pending")
    item = support.model("calendar.AgendaItem").objects.create(meeting=meeting, position=1,
                                                               title="Чужому", responsible=colleague)
    response = support.logged_in(owner).post(f"/meetings/{meeting.pk}/agenda/{item.pk}/task/")
    assert response.status_code == 422


def test_non_numeric_item_is_422(client):
    from tests import support

    owner, event, meeting = _meeting()
    response = support.logged_in(owner).post(f"/meetings/{meeting.pk}/agenda/", {"item": "abc", "title": "Вопрос"})
    assert response.status_code == 422


def test_agenda_task_codes_and_responsible_filter(client):
    from apps.calendar.services import events
    from tests import support

    owner, event, meeting = _meeting()
    guest = support.make_employee()
    support.model("calendar.EventParticipant").objects.create(event=event, user=guest, status="pending")
    item = support.model("calendar.AgendaItem").objects.create(meeting=meeting, position=1, title="Вопрос")
    assert support.logged_in(guest).post(f"/meetings/{meeting.pk}/agenda/{item.pk}/task/").status_code == 403
    events.cancel_event(owner, event)
    assert support.logged_in(owner).post(f"/meetings/{meeting.pk}/agenda/{item.pk}/task/").status_code == 409


def test_enable_cancelled_event_is_409(client):
    from apps.calendar.services import events
    from tests import support

    owner, event, _ = _meeting()
    events.cancel_event(owner, event)
    assert support.logged_in(owner).post(f"/meetings/events/{event.pk}/meeting/").status_code == 409


def test_responsible_filter_and_past_deadline(client):
    from tests import support

    owner, event, meeting = _meeting()
    stranger = support.make_employee(full_name="Посторонний Сотрудник")
    response = support.logged_in(owner).post(f"/meetings/{meeting.pk}/agenda/",
                                             {"title": "Чужому", "responsible": str(stranger.pk)})
    assert response.status_code == 422
    page = support.logged_in(owner).get(f"/meetings/{meeting.pk}/")
    assert stranger.full_name not in page.content.decode()
    response = support.logged_in(owner).post(f"/meetings/{meeting.pk}/agenda/",
                                             {"title": "Прошлый срок", "due_date": "2020-01-01"})
    assert response.status_code == 422
