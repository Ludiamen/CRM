"""FR-914…918: ответы на приглашение (этап 3)."""
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from tests import support

pytestmark = pytest.mark.django_db
MOSCOW = ZoneInfo("Europe/Moscow")


def _event_with_guest(status="pending"):
    from apps.calendar.models import EventParticipant
    from apps.calendar.services import events

    owner = support.make_employee()
    guest = support.make_employee()
    start = datetime(2026, 12, 1, 10, 0, tzinfo=MOSCOW)
    event = events.create_event(owner, kind="user", title="Встреча", start_at=start,
                                end_at=start.replace(hour=11))
    EventParticipant.objects.create(event=event, user=guest, status=status)
    return owner, guest, event


def test_answer_maybe_with_comment():
    from apps.calendar.services import participants

    _, guest, event = _event_with_guest()
    participants.answer(guest, event, "maybe", comment="Уточню")
    row = event.participants.get(user=guest)
    assert (row.status, row.comment, row.answer_count) == ("maybe", "Уточню", 1)
    assert row.answered_at is not None


def test_answer_changes_and_counts():
    from apps.calendar.services import participants

    _, guest, event = _event_with_guest()
    participants.answer(guest, event, "accepted")
    participants.answer(guest, event, "declined", comment="Планы")
    row = event.participants.get(user=guest)
    assert row.status == "declined" and row.answer_count == 2


def test_organizer_cannot_answer_and_stranger_rejected():
    from apps.calendar.services import participants
    from apps.calendar.services.errors import CalendarError

    owner, _, event = _event_with_guest()
    stranger = support.make_employee()
    with pytest.raises(CalendarError):
        participants.answer(owner, event, "accepted")
    with pytest.raises(CalendarError):
        participants.answer(stranger, event, "accepted")


def test_answer_requires_active_event():
    from apps.calendar.services import participants
    from apps.calendar.services.errors import CalendarError

    owner, guest, event = _event_with_guest()
    from apps.calendar.services import events

    events.cancel_event(owner, event)
    with pytest.raises(CalendarError):
        participants.answer(guest, event, "accepted")


def test_answer_comment_too_long():
    from apps.calendar.services import participants
    from apps.calendar.services.errors import CalendarError

    _, guest, event = _event_with_guest()
    with pytest.raises(CalendarError):
        participants.answer(guest, event, "maybe", comment="я" * 501)


def test_answer_through_view(client):
    from tests import support

    _, guest, event = _event_with_guest()
    row = event.participants.get(user=guest)
    support.login(client, guest)
    response = client.post(f"/meetings/participants/{row.pk}/answer/", {"status": "accepted", "comment": "Буду"})
    assert response.status_code == 302
    row.refresh_from_db()
    assert row.status == "accepted" and row.comment == "Буду"


def test_answer_view_rejects_foreign_participant(client):
    from tests import support

    owner, guest, event = _event_with_guest()
    row = event.participants.get(user=guest)
    support.login(client, owner)
    assert client.post(f"/meetings/participants/{row.pk}/answer/", {"status": "accepted"}).status_code == 403


def test_answer_view_requires_csrf():
    from django.test import Client

    from tests import support

    _, guest, event = _event_with_guest()
    row = event.participants.get(user=guest)
    client = Client(enforce_csrf_checks=True)
    client.force_login(guest)
    assert client.post(f"/meetings/participants/{row.pk}/answer/", {"status": "accepted"}).status_code == 403


def test_journal_answer_has_no_comment():
    from apps.core.models.audit import AuditEvent
    from apps.calendar.services import participants

    _, guest, event = _event_with_guest()
    participants.answer(guest, event, "maybe", comment="Секретный комментарий")
    row = AuditEvent.objects.filter(action="calendar.answer", object_id=str(event.pk)).latest("pk")
    assert "Секретный комментарий" not in f"{row.before} {row.after}"
    assert "maybe" in str(row.after)


def test_bus_answer_carries_status_not_comment(django_capture_on_commit_callbacks):
    from apps.core import events as bus

    seen = []

    def handler(**data):
        seen.append(data)

    bus.subscribe("calendar.invitation_answered", handler)
    try:
        _, guest, event = _event_with_guest()
        from apps.calendar.services import participants

        with django_capture_on_commit_callbacks(execute=True):
            participants.answer(guest, event, "maybe", comment="Секретный комментарий")
    finally:
        bus.unsubscribe("calendar.invitation_answered", handler)
    assert seen and seen[0]["status"] == "maybe" and seen[0]["answer_count"] == 1
    assert "participant_ids" not in seen[0] and "Секретный комментарий" not in str(seen[0])


def test_organizer_direct_answer_is_forbidden(client):
    from tests import support

    owner, _, event = _event_with_guest()
    row = event.participants.get(status="organizer")
    support.login(client, owner)
    assert client.post(f"/meetings/participants/{row.pk}/answer/", {"status": "accepted"}).status_code == 403


def test_answer_get_is_404(client):
    from tests import support

    _, guest, event = _event_with_guest()
    row = event.participants.get(user=guest)
    support.login(client, guest)
    assert client.get(f"/meetings/participants/{row.pk}/answer/").status_code == 404


def test_change_resets_accepted_and_maybe_but_not_declined():
    from apps.calendar.services import events, participants

    owner, guest, event = _event_with_guest()
    third = support.make_employee()
    event.participants.create(user=third, status="declined")
    participants.answer(guest, event, "accepted")
    from datetime import timedelta

    events.update_event(owner, event, expected_revision=event.revision,
                        start_at=event.start_at + timedelta(hours=1),
                        end_at=event.end_at + timedelta(hours=1))
    assert event.participants.get(user=guest).status == "pending"
    assert event.participants.get(user=third).status == "declined"
