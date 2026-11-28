"""Задача из пункта повестки (PLAN-016, T-16030)."""
from django.db import transaction

from apps.core.services import audit
from apps.tasks.services import tasks as task_service

from ..models import AgendaItem
from . import access
from .errors import CalendarError


@transaction.atomic
def create_from_item(actor, item: AgendaItem) -> int:
    item = AgendaItem.objects.select_for_update().select_related("meeting__event__calendar").get(pk=item.pk)
    from ..models import Event

    event = Event.objects.select_for_update().get(pk=item.meeting.event_id)
    item.meeting.event = event
    if event.state != "active":
        raise CalendarError("cancelled", "Встреча отменена: задача не ставится.")
    if not access.can_edit_event(actor, event):
        raise CalendarError("forbidden", "Ставить задачу из повестки может организатор.")
    if item.task_number:
        return item.task_number
    assignee = item.responsible or actor
    description = item.description or "Из повестки планёрки"
    task = task_service.create(actor, title=item.title, description=description,
                               deadline=item.due_date, assignee=assignee)
    item.task_number = task.pk
    item.save(update_fields=["task_number"])
    audit.record("calendar.task_from_agenda", actor=actor, object_type="calendar.agenda", object_id=item.pk,
                 after={"task_number": task.pk})
    return task.pk
