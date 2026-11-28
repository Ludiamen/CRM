"""Участники встреч: приглашение и снимок узла (PLAN-016, T-16009)."""
from django.db import transaction

from apps.core.models import User
from apps.org.services import structure

from ..models import EventParticipant
from . import access
from .errors import CalendarError

ALLOWED_STATES = ("active", "blocked")


def _people(user_ids, unit_ids) -> list:
    ids = {int(pk) for pk in user_ids or ()}
    for unit_id in unit_ids or ():
        ids.update(structure.subtree_member_ids([int(unit_id)]))
    if not ids:
        return []
    return list(User.objects.filter(pk__in=ids, state__in=ALLOWED_STATES).order_by("full_name", "pk"))


@transaction.atomic
def invite(actor, event, *, user_ids=(), unit_ids=()) -> list:
    """Пригласить сотрудников и целые узлы; состав узла фиксируется снимком на момент вызова."""
    event = type(event).objects.select_for_update().select_related("calendar").get(pk=event.pk)
    if not access.can_edit_event(actor, event):
        raise CalendarError("forbidden", "Нет права приглашать в это событие.")
    if event.state != "active":
        raise CalendarError("cancelled", "Нельзя приглашать в отменённое событие.")
    explicit = {int(pk) for pk in user_ids or ()}
    added = []
    for user in _people(user_ids, unit_ids):
        if user.pk == event.organizer_id:
            continue
        row, created = EventParticipant.objects.get_or_create(
            event=event, user=user, defaults={"status": EventParticipant.Status.PENDING})
        if created:
            added.append(row)
        elif user.pk in explicit and row.status == EventParticipant.Status.DECLINED:
            row.status = EventParticipant.Status.PENDING
            row.answered_at = None
            row.save(update_fields=["status", "answered_at"])
            added.append(row)
    return added
