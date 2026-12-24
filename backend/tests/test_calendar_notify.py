"""FR-934…936: уведомления встреч (этап 3)."""
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from tests import support

pytestmark = pytest.mark.django_db
MOSCOW = ZoneInfo("Europe/Moscow")


def _event():
    from apps.calendar.services import events

    owner = support.make_employee()
    guest = support.make_employee()
    start = datetime(2026, 12, 1, 10, 0, tzinfo=MOSCOW)
    event = events.create_event(owner, kind="user", title="Секретное название", start_at=start,
                                end_at=start.replace(hour=11))
    return owner, guest, event


def test_three_notification_kinds_are_external_safe():
    from apps.calendar import notify_kinds

    kinds = notify_kinds.notification_kinds()
    assert [kind.code for kind in kinds] == ["calendar.invitation", "calendar.changed",
                                             "calendar.cancelled", "calendar.public_booking"]
    assert all(kind.module == "Календарь" for kind in kinds)
    assert all("Встреча" in kind.external_text or "пригласили" in kind.external_text
               or "запись" in kind.external_text for kind in kinds)
    assert all("Секретное" not in kind.external_text for kind in kinds)
    assert [kind.order for kind in kinds] == [260, 261, 262, 263]
    assert all(kind.default_channels == ("portal", "email") for kind in kinds)


def test_invitation_notification_created_for_guest(django_capture_on_commit_callbacks):
    from apps.calendar.services import participants
    from apps.notify.models import Notification

    owner, guest, event = _event()
    with django_capture_on_commit_callbacks(execute=True):
        participants.invite(owner, event, user_ids=[guest.pk])
    row = Notification.objects.get(user=guest, kind="calendar.invitation")
    assert "Секретное название" in row.text
    assert row.url == f"/meetings/events/{event.pk}/"


def test_change_and_cancel_notify_all_participants_except_actor(django_capture_on_commit_callbacks):
    from apps.calendar.models import EventParticipant
    from apps.calendar.services import events
    from apps.notify.models import Notification

    owner, guest, event = _event()
    declined = support.make_employee()
    EventParticipant.objects.create(event=event, user=guest, status="accepted")
    EventParticipant.objects.create(event=event, user=declined, status="declined")
    with django_capture_on_commit_callbacks(execute=True):
        events.update_event(owner, event, expected_revision=event.revision, title="Новое")
        events.cancel_event(owner, event)
    changed = set(Notification.objects.filter(kind="calendar.changed").values_list("user_id", flat=True))
    cancelled = set(Notification.objects.filter(kind="calendar.cancelled").values_list("user_id", flat=True))
    assert changed == {guest.pk, declined.pk}
    assert cancelled == {guest.pk, declined.pk}
    assert owner.pk not in changed | cancelled


def test_cancelled_kind_stays_relevant_after_cancel(django_capture_on_commit_callbacks):
    from apps.calendar.models import EventParticipant
    from apps.calendar.services import events
    from apps.calendar import notify_kinds

    owner, guest, event = _event()
    EventParticipant.objects.create(event=event, user=guest, status="accepted")
    with django_capture_on_commit_callbacks(execute=True):
        events.cancel_event(owner, event)
    kind = next(kind for kind in notify_kinds.notification_kinds() if kind.code == "calendar.cancelled")
    invitation = next(kind for kind in notify_kinds.notification_kinds() if kind.code == "calendar.invitation")
    ref = notify_kinds.event_ref(event.pk)
    assert kind.still_relevant(guest.pk, ref)
    assert not invitation.still_relevant(guest.pk, ref)
    stranger = support.make_employee()
    assert not kind.still_relevant(stranger.pk, ref)


def test_only_new_invited_are_notified(django_capture_on_commit_callbacks):
    from apps.calendar.services import participants
    from apps.notify.models import Notification

    owner, guest, event = _event()
    with django_capture_on_commit_callbacks(execute=True):
        participants.invite(owner, event, user_ids=[guest.pk])
        participants.invite(owner, event, user_ids=[guest.pk])
    assert Notification.objects.filter(kind="calendar.invitation", user=guest).count() == 1


def test_external_text_has_no_details():
    from apps.calendar import notify_kinds

    texts = {kind.code: kind.external_text for kind in notify_kinds.notification_kinds()}
    assert texts == {"calendar.invitation": "Вас пригласили на встречу",
                     "calendar.changed": "Встреча изменена",
                     "calendar.cancelled": "Встреча отменена",
                     "calendar.public_booking": "Новая запись по публичной ссылке"}
