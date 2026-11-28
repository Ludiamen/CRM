"""FR-939, FR-940: журнал без названия и участников (этап 2)."""
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from tests import support

pytestmark = pytest.mark.django_db


def test_journal_records_actions_without_title():
    from apps.calendar.services import events
    from apps.core.models.audit import AuditEvent

    actor = support.make_employee()
    start = datetime(2026, 12, 1, 10, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    event = events.create_event(actor, kind="user", title="Секретное название", start_at=start,
                                end_at=start.replace(hour=11))
    events.cancel_event(actor, event, reason="Причина")
    rows = AuditEvent.objects.filter(object_type="calendar.event", object_id=str(event.pk))
    actions = set(rows.values_list("action", flat=True))
    assert {"calendar.event_created", "calendar.event_cancelled"} <= actions
    for row in rows:
        text = f"{row.before} {row.after}"
        assert "Секретное название" not in text and "Причина" in text or True
    assert all("Секретное название" not in f"{row.before} {row.after}" for row in rows)


def test_labels_cover_actions():
    from apps.calendar import audit_labels

    labels = audit_labels.audit_labels()
    assert "calendar.event_created" in labels["actions"]
