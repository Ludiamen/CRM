"""Сброс данных встреч на стенде (PLAN-016, T-16004).

Пишет под владельцем схемы (`migrate`), если алиас есть: иначе `default` блокируется и
`e2e_reset_stand` зависает (как в `approvals/stand.py`).
"""
from django.db import connections


def stand_reset() -> None:
    from .models import AgendaItem, Calendar, Event, EventParticipant, Meeting, ProtocolItem

    db = "migrate" if "migrate" in connections.databases else "default"
    for model in (ProtocolItem, AgendaItem, Meeting, EventParticipant, Event, Calendar):
        model.objects.using(db).all().delete()
