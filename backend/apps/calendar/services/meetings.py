"""Планёрки: состояния, повестка и протокол (PLAN-016, T-16027…T-16029)."""
from django.db import transaction
from django.utils import timezone

from apps.core.services import audit

from ..models import AgendaItem, Event, Meeting, ProtocolItem
from . import access
from .errors import CalendarError

TRANSITIONS = {"preparation": {"ongoing"}, "ongoing": {"finished"}, "finished": {"ongoing"}}


def _meeting(meeting_id: int) -> Meeting:
    return Meeting.objects.select_for_update().select_related("event", "event__calendar").get(pk=meeting_id)


def ensure(actor, event) -> Meeting:
    """Включить планёрку у активного события (организатор или держатель права правки)."""
    if not access.can_manage_event(actor, event):
        raise CalendarError("forbidden", "Включать планёрку может организатор.")
    if event.state != "active":
        raise CalendarError("cancelled", "Встреча отменена: планёрку не включить.")
    meeting, _ = Meeting.objects.get_or_create(event=event)
    return meeting


def _check_editable(actor, meeting: Meeting) -> None:
    event = Event.objects.select_for_update().select_related("calendar").get(pk=meeting.event_id)
    meeting.event = event
    if event.state != "active":
        raise CalendarError("cancelled", "Встреча отменена: планёрка только для чтения.")
    if not access.can_edit_event(actor, event):
        raise CalendarError("forbidden", "Менять планёрку может организатор.")


@transaction.atomic
def set_state(actor, meeting_id: int, state: str) -> Meeting:
    meeting = _meeting(meeting_id)
    _check_editable(actor, meeting)
    if state not in TRANSITIONS.get(meeting.state, set()):
        raise CalendarError("transition", "Такой переход состояния недоступен.")
    meeting.state = state
    if state == "ongoing":
        if meeting.started_at is None:
            meeting.started_at = timezone.now()
        meeting.finished_at = None
    elif state == "finished":
        meeting.finished_at = timezone.now()
    meeting.save(update_fields=["state", "started_at", "finished_at"])
    audit.record("calendar.meeting_state", actor=actor, object_type="calendar.meeting", object_id=meeting.pk,
                 after={"state": state})
    return meeting


def _agenda_locked(meeting_id: int) -> Meeting:
    meeting = _meeting(meeting_id)
    return meeting


@transaction.atomic
def save_agenda_item(actor, meeting_id: int, *, item_id=None, title, description="", responsible=None,
                     due_date=None) -> AgendaItem:
    meeting = _agenda_locked(meeting_id)
    _check_editable(actor, meeting)
    if meeting.state == Meeting.State.FINISHED:
        raise CalendarError("finished", "Собрание завершено: повестка только для чтения.")
    title = (title or "").strip()
    if not title:
        raise CalendarError("required", "Заполните вопрос повестки.", "title")
    if len(title) > 300:
        raise CalendarError("too_long", "Вопрос длиннее 300 знаков.", "title")
    description = (description or "").strip()
    if len(description) > 2_000:
        raise CalendarError("too_long", "Описание длиннее 2 000 знаков.", "description")
    if item_id is None:
        position = (meeting.agenda.order_by("-position").values_list("position", flat=True).first() or 0) + 1
        item = AgendaItem.objects.create(meeting=meeting, position=position, title=title,
                                         description=description, responsible=responsible, due_date=due_date)
        action = "create"
    else:
        item = AgendaItem.objects.select_for_update().get(pk=item_id, meeting=meeting)
        item.title, item.description = title, description
        item.responsible, item.due_date = responsible, due_date
        item.save()
        action = "edit"
    audit.record("calendar.agenda_changed", actor=actor, object_type="calendar.agenda", object_id=item.pk,
                 after={"action": action, "position": item.position})
    return item


@transaction.atomic
def delete_agenda_item(actor, meeting_id: int, item_id: int) -> None:
    meeting = _agenda_locked(meeting_id)
    _check_editable(actor, meeting)
    if meeting.state == Meeting.State.FINISHED:
        raise CalendarError("finished", "Собрание завершено: повестка только для чтения.")
    item = AgendaItem.objects.select_for_update().get(pk=item_id, meeting=meeting)
    position = item.position
    item.delete()
    audit.record("calendar.agenda_changed", actor=actor, object_type="calendar.agenda", object_id=item_id,
                 after={"action": "delete", "position": position})


@transaction.atomic
def move_agenda_item(actor, meeting_id: int, item_id: int, direction: int) -> None:
    meeting = _agenda_locked(meeting_id)
    _check_editable(actor, meeting)
    if meeting.state == Meeting.State.FINISHED:
        raise CalendarError("finished", "Собрание завершено: повестка только для чтения.")
    items = list(AgendaItem.objects.select_for_update().filter(meeting=meeting).order_by("position", "pk"))
    index = next((i for i, item in enumerate(items) if item.pk == item_id), None)
    target = None if index is None else index + (1 if direction > 0 else -1)
    if index is None or target < 0 or target >= len(items):
        return
    first, second = items[index], items[target]
    first_raw, second_raw = first.position, second.position
    first.position = 0
    first.save(update_fields=["position"])
    second.position = first_raw
    second.save(update_fields=["position"])
    first.position = second_raw
    first.save(update_fields=["position"])
    audit.record("calendar.agenda_changed", actor=actor, object_type="calendar.agenda",
                 object_id=first.pk, after={"action": "move", "position": first.position})


@transaction.atomic
def set_agenda_done(actor, meeting_id: int, item_id: int, done: bool) -> AgendaItem:
    meeting = _agenda_locked(meeting_id)
    _check_editable(actor, meeting)
    if meeting.state == Meeting.State.FINISHED:
        raise CalendarError("finished", "Собрание завершено: повестка только для чтения.")
    item = AgendaItem.objects.select_for_update().get(pk=item_id, meeting=meeting)
    item.done = bool(done)
    item.save(update_fields=["done"])
    audit.record("calendar.agenda_changed", actor=actor, object_type="calendar.agenda", object_id=item.pk,
                 after={"action": "done", "done": item.done})
    return item


@transaction.atomic
def save_protocol_item(actor, meeting_id: int, *, item_id=None, text, outside=False) -> ProtocolItem:
    meeting = _agenda_locked(meeting_id)
    _check_editable(actor, meeting)
    if meeting.state == Meeting.State.FINISHED:
        raise CalendarError("finished", "Собрание завершено: протокол только для чтения.")
    text = (text or "").strip()
    if not text:
        raise CalendarError("required", "Заполните текст протокола.", "text")
    if len(text) > 4_000:
        raise CalendarError("too_long", "Текст длиннее 4 000 знаков.", "text")
    if item_id is None:
        position = (meeting.protocol.order_by("-position").values_list("position", flat=True).first() or 0) + 1
        item = ProtocolItem.objects.create(meeting=meeting, position=position, text=text, outside=outside)
        action = "create"
    else:
        item = ProtocolItem.objects.select_for_update().get(pk=item_id, meeting=meeting)
        item.text, item.outside = text, bool(outside)
        item.save()
        action = "edit"
    audit.record("calendar.protocol_changed", actor=actor, object_type="calendar.protocol", object_id=item.pk,
                 after={"action": action, "position": item.position})
    return item


@transaction.atomic
def delete_protocol_item(actor, meeting_id: int, item_id: int) -> None:
    meeting = _agenda_locked(meeting_id)
    _check_editable(actor, meeting)
    if meeting.state == Meeting.State.FINISHED:
        raise CalendarError("finished", "Собрание завершено: протокол только для чтения.")
    item = ProtocolItem.objects.select_for_update().get(pk=item_id, meeting=meeting)
    position = item.position
    item.delete()
    audit.record("calendar.protocol_changed", actor=actor, object_type="calendar.protocol", object_id=item_id,
                 after={"action": "delete", "position": position})
