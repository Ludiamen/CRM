"""FR-912, FR-913, FR-915: приглашение и снимок узла (этап 2)."""
import pytest

pytestmark = pytest.mark.django_db


def test_invite_adds_participants():
    from django.utils import timezone

    from apps.calendar.services import participants
    from tests import support

    actor = support.make_employee()
    guest = support.make_employee()
    now = timezone.now()
    event = support.model("calendar.Event").objects.create(
        calendar=support.model("calendar.Calendar").objects.create(kind="user", owner_user=actor),
        title="Встреча", start_at=now, end_at=now + timezone.timedelta(hours=1), organizer=actor)
    participants.invite(actor, event, user_ids=[guest.pk])
    assert event.participants.filter(user=guest, status="pending").exists()


def test_unit_snapshot_excludes_invited_and_dismissed():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from apps.calendar.services import participants
    from tests import factories, support, support_org

    actor = support.make_employee()
    unit = support_org.make_unit("Отдел приглашения")
    active = support.make_employee()
    blocked = factories.make_user(state="blocked")
    invited = factories.make_user(state="invited")
    dismissed = factories.make_user(state="dismissed")
    for person in (active, blocked, invited, dismissed):
        support_org.make_member(person, unit)
    start = datetime(2026, 12, 1, 10, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    event = support.model("calendar.Event").objects.create(
        calendar=support.model("calendar.Calendar").objects.create(kind="user", owner_user=actor),
        title="Встреча", start_at=start, end_at=start.replace(hour=11), organizer=actor)
    participants.invite(actor, event, unit_ids=[unit.pk])
    ids = set(event.participants.values_list("user_id", flat=True))
    assert active.pk in ids and blocked.pk in ids
    assert invited.pk not in ids and dismissed.pk not in ids
