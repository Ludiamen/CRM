"""Область видимости отсутствий (SPEC-025, FR-1044)."""
from django.db.models import Q

from apps.core.services import permissions
from apps.org.models import Absence
from apps.org.services import approvers


def _subtree_from_index(index, viewer):
    units_by_user = index[0]
    paths = [unit["path"] for unit in units_by_user.get(viewer.pk, [])
             if unit.get("mark") in ("head", "deputy")]
    if not paths:
        return set()
    return {user_id for user_id, units in units_by_user.items()
            if any(unit["path"].startswith(path) for path in paths for unit in units)}


def visible_ids(viewer):
    """Номера записей, видимых `viewer`; один и тот же набор для графика, карточки, CSV и уведомлений."""
    canonical = Q(legacy_stage__isnull=True) | Q(legacy_stage="final")
    admin = permissions.has_permission(viewer, "org.manage")
    index = approvers._index()
    own = Q(user_id=viewer.pk) | Q(author_id=viewer.pk)
    if admin:
        ids = set(Absence.objects.filter(canonical).exclude(state=Absence.State.PENDING)
                  .values_list("pk", flat=True))
    else:
        ids = set(Absence.objects.filter(own).filter(canonical).values_list("pk", flat=True))
    subtree = _subtree_from_index(index, viewer)
    if subtree and not admin:
        ids.update(Absence.objects.filter(user_id__in=subtree, state=Absence.State.APPROVED)
                   .filter(canonical).values_list("pk", flat=True))
    pending = list(Absence.objects.filter(state=Absence.State.PENDING).filter(canonical)
                   .values_list("pk", "user_id", "author_id"))
    for pk, user_id, author_id in pending:
        if viewer.pk in (user_id, author_id) or viewer.pk in {
                row["pk"] for row in approvers._eligible(index, user_id, author_id)}:
            ids.add(pk)
    return ids


def visible(viewer):
    return Absence.objects.filter(pk__in=visible_ids(viewer)).select_related("user", "type", "author", "approver")
