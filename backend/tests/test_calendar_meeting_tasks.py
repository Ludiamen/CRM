"""FR-928, FR-932: задача из пункта повестки (этап 5)."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from apps.core.widgets import moscow_today
from tests import support

pytestmark = pytest.mark.django_db
MOSCOW = ZoneInfo("Europe/Moscow")


def _item(responsible=None):
    from apps.calendar.services import events, meetings

    owner = support.make_employee()
    start = datetime(2026, 12, 1, 10, 0, tzinfo=MOSCOW)
    event = events.create_event(owner, kind="user", title="Планёрка", start_at=start,
                                end_at=start.replace(hour=11))
    meeting = meetings.ensure(owner, event)
    item = meetings.save_agenda_item(owner, meeting.pk, title="Вопрос", description="Детали",
                                     responsible=responsible,
                                     due_date=moscow_today() + timedelta(days=7))
    return owner, event, meeting, item


def test_task_from_agenda_is_idempotent():
    from apps.calendar.services import meeting_tasks

    owner, _, _, item = _item()
    first = meeting_tasks.create_from_item(owner, item)
    second = meeting_tasks.create_from_item(owner, item)
    assert first == second
    item.refresh_from_db()
    assert item.task_number == first


def test_task_for_foreign_colleague_is_forbidden():
    import pytest

    from apps.calendar.models import AgendaItem
    from apps.calendar.services import meeting_tasks
    from apps.tasks.services.errors import TasksError

    owner, event, meeting, _ = _item()
    colleague = support.make_employee()
    support.model("calendar.EventParticipant").objects.create(event=event, user=colleague, status="pending")
    item = AgendaItem.objects.create(meeting=meeting, position=2, title="Делегировать", responsible=colleague)
    with pytest.raises(TasksError):
        meeting_tasks.create_from_item(owner, item)


def test_task_defaults_to_organizer():
    from apps.calendar.models import AgendaItem
    from apps.calendar.services import meeting_tasks
    from apps.tasks.models import Task

    owner, _, meeting, _ = _item()
    item = AgendaItem.objects.create(meeting=meeting, position=2, title="Себе")
    number = meeting_tasks.create_from_item(owner, item)
    assert Task.objects.get(pk=number).assignee_id == owner.pk


def test_participant_cannot_create_task():
    from apps.calendar.services import meeting_tasks
    from apps.calendar.services.errors import CalendarError

    owner, event, _, item = _item()
    guest = support.make_employee()
    support.model("calendar.EventParticipant").objects.create(event=event, user=guest, status="pending")
    with pytest.raises(CalendarError):
        meeting_tasks.create_from_item(guest, item)


def test_cancelled_event_blocks_task():
    from apps.calendar.services import events, meeting_tasks
    from apps.calendar.services.errors import CalendarError

    owner, event, _, item = _item()
    events.cancel_event(owner, event)
    with pytest.raises(CalendarError):
        meeting_tasks.create_from_item(owner, item)
