"""NFR-759: сквозная проверка ПДн в журнале, шине и внешних уведомлениях."""
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from tests import support

pytestmark = pytest.mark.django_db

MARKERS = ("ФИО-МАРКЕР", "адрес-маркер", "телефон-маркер", "комментарий-маркер")


def test_markers_do_not_reach_journal_bus_or_external_text(django_capture_on_commit_callbacks):
    from apps.calendar import notify_kinds
    from apps.calendar.models import EventParticipant
    from apps.calendar.services import events, participants
    from apps.core import events as bus
    from apps.core.models.audit import AuditEvent

    payloads = []

    def handler(**data):
        payloads.append(data)

    names = ("calendar.event_created", "calendar.event_changed", "calendar.event_cancelled",
             "calendar.invitation_answered")
    for name in names:
        bus.subscribe(name, handler)
    owner = support.make_employee()
    guest = support.make_employee()
    start = datetime(2026, 12, 1, 10, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    try:
        with django_capture_on_commit_callbacks(execute=True):
            event = events.create_event(owner, kind="user", title=MARKERS[0], description=MARKERS[1],
                                        place=MARKERS[2], start_at=start,
                                        end_at=start.replace(hour=11))
            participants.invite(owner, event, user_ids=[guest.pk])
            EventParticipant.objects.filter(event=event, user=guest).update(status="pending")
            participants.answer(guest, event, "maybe", comment=MARKERS[3])
            events.update_event(owner, event, expected_revision=event.revision, title=MARKERS[0] + "2")
            events.cancel_event(owner, event)
    finally:
        for name in names:
            bus.unsubscribe(name, handler)

    audit_text = " ".join(str(value) for row in AuditEvent.objects.filter(object_type__startswith="calendar.")
                          for value in (row.before, row.after))
    bus_text = " ".join(str(data) for data in payloads)
    for marker in MARKERS:
        assert marker not in audit_text, marker
        assert marker not in bus_text, marker
        assert all(marker not in kind.external_text for kind in notify_kinds.notification_kinds()), marker
    assert len(payloads) >= 4, "не все события шины получены"
