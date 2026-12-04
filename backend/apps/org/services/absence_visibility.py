"""Область видимости отсутствий (SPEC-025, FR-1044)."""
from django.db.models import Q

from apps.core.services import permissions
from apps.org.models import Absence
from apps.org.services import approvers, structure


def _subtree(viewer):
    units = structure.managed_units(viewer)
    if not units:
        return set()
    return structure.subtree_member_ids(units)


def visible_ids(viewer):
    """Номера записей, видимых `viewer`; один и тот же набор для графика, карточки, CSV и уведомлений."""
    if permissions.has_permission(viewer, "org.manage"):
        return set(Absence.objects.filter(
            Q(legacy_stage__isnull=True) | Q(legacy_stage="final")).values_list("pk", flat=True))
    own = Q(user_id=viewer.pk) | Q(author_id=viewer.pk)
    ids = set(Absence.objects.filter(own).filter(
        Q(legacy_stage__isnull=True) | Q(legacy_stage="final")).values_list("pk", flat=True))
    subtree = _subtree(viewer)
    if subtree:
        ids.update(Absence.objects.filter(user_id__in=subtree, state=Absence.State.APPROVED)
                   .filter(Q(legacy_stage__isnull=True) | Q(legacy_stage="final"))
                   .values_list("pk", flat=True))
    pending = list(Absence.objects.filter(state=Absence.State.PENDING)
                   .filter(Q(legacy_stage__isnull=True) | Q(legacy_stage="final"))
                   .values_list("pk", "user_id", "author_id"))
    index = approvers._index()
    for pk, user_id, author_id in pending:
        if viewer.pk in {row["pk"] for row in approvers._eligible(index, user_id, author_id)}:
            ids.add(pk)
    return ids


def visible(viewer):
    return Absence.objects.filter(pk__in=visible_ids(viewer)).select_related("user", "type", "author", "approver")
