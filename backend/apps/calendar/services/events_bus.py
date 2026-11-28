"""Публикация событий шины встреч (PLAN-016, T-16012; SPEC-016, FR-937, FR-938).

Состава участников в данных нет: получателей уведомлений служба определяет сама.
Идентификатор сообщения (`event_id`/`dedupe_key`) отделён от номера события (`calendar_event_id`).
"""
from apps.core import events as bus


def _common(event) -> dict:
    return {
        "calendar_event_id": event.pk,
        "revision": event.revision,
        "calendar_kind": event.calendar.kind,
        "organizer_id": event.organizer_id,
        "state": event.state,
        "recurrence": event.recurrence,
        "start_at": event.start_at.isoformat(),
        "event_id": f"calendar-event:{event.pk}:{event.revision}",
    }


def created(event, *, actor) -> None:
    data = _common(event)
    data.update(kind="created", actor_id=getattr(actor, "pk", None), changed=[])
    data["dedupe_key"] = data["event_id"]
    bus.publish("calendar.event_created", **data)


def changed(event, *, actor, changed) -> None:
    data = _common(event)
    data.update(kind="changed", actor_id=getattr(actor, "pk", None), changed=list(changed))
    data["dedupe_key"] = f"{data['event_id']}:changed"
    bus.publish("calendar.event_changed", **data)


def cancelled(event, *, actor) -> None:
    data = _common(event)
    data.update(kind="cancelled", actor_id=getattr(actor, "pk", None), changed=[])
    data["dedupe_key"] = f"{data['event_id']}:cancelled"
    bus.publish("calendar.event_cancelled", **data)


def answered(row, *, actor) -> None:
    data = _common(row.event)
    data.update(kind="answered", actor_id=getattr(actor, "pk", None), participant_id=row.user_id,
                status=row.status, answer_count=row.answer_count)
    data["dedupe_key"] = f"calendar-answer:{row.pk}:{row.answer_count}"
    bus.publish("calendar.invitation_answered", **data)
