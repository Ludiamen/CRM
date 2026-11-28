"""Уведомления встреч (PLAN-016, T-16018).

Получателей определяет служба календаря; в шину состав не передаётся. Внешние каналы получают
общий текст вида, портал — название, время и организатора.
"""
from django.db import transaction

from .. import notify_kinds
from ..models import EventParticipant


def _url(event) -> str:
    return f"/meetings/events/{event.pk}/"


def _draft(user_id: int, text: str, event):
    from apps.core.extensions import Draft

    return Draft(user_id=user_id, text=text, url=_url(event), object_ref=notify_kinds.event_ref(event.pk))


def _send(kind: str, event, user_ids, text: str) -> None:
    ids = sorted({int(user_id) for user_id in user_ids})
    if not ids:
        return
    from apps.notify.services import dispatch

    dispatch.create(kind, [_draft(user_id, text, event) for user_id in ids])


def _when(event) -> str:
    local = event.start_at.astimezone(__import__("zoneinfo").ZoneInfo("Europe/Moscow"))
    return local.strftime("%d.%m.%Y %H:%M")


def invitation(event, user_ids) -> None:
    _send(notify_kinds.INVITATION, event, user_ids,
          f"Приглашение на встречу «{event.title}» {_when(event)}, организатор {event.organizer.full_name}")


def changed(event, *, actor, changed_fields) -> None:
    people = list(EventParticipant.objects.filter(event=event).exclude(user_id=getattr(actor, "pk", None))
                  .values_list("user_id", flat=True))
    _send(notify_kinds.CHANGED, event, people,
          f"Встреча «{event.title}» изменена: {_when(event)}. Организатор {event.organizer.full_name}")


def cancelled(event, *, actor) -> None:
    people = list(EventParticipant.objects.filter(event=event).exclude(user_id=getattr(actor, "pk", None))
                  .values_list("user_id", flat=True))
    _send(notify_kinds.CANCELLED, event, people,
          f"Встреча «{event.title}» {_when(event)} отменена. Организатор {event.organizer.full_name}")


def after(event, func, *args, **kwargs) -> None:
    transaction.on_commit(lambda: func(event, *args, **kwargs))
