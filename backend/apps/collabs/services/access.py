"""Роли и видимость коллаб (SPEC-033, PLAN-033, «Службы» → `access`).

Не-член на странице живой коллабы и гость вне своей коллабы получают 404
(несуществующая и чужая неотличимы); действие без нужной роли — 403.
Список — только свои живые коллабы; открыть его можно правом `collabs.use`
или членством (сотрудник и гость).
"""
from django.core.exceptions import PermissionDenied
from django.http import Http404

from apps.collabs.models import Collab, CollabMember
from apps.core.models import UserKind
from apps.core.services import permissions

ROLE_OWNER = CollabMember.Role.OWNER
ROLE_MODERATOR = CollabMember.Role.MODERATOR
ROLE_MEMBER = CollabMember.Role.MEMBER


def role_of(user, collab) -> str | None:
    """Роль участника коллабы или `None` (гость всегда участник)."""
    if user is None or not getattr(user, "is_authenticated", False):
        return None
    if getattr(user, "kind", None) == UserKind.GUEST and not getattr(user, "is_active", False):
        return None
    if collab is None or getattr(collab, "deleted_at", None) is not None:
        return None
    return CollabMember.objects.filter(collab=collab, user=user).values_list("role", flat=True).first()


def is_member(user, collab) -> bool:
    return role_of(user, collab) is not None


def member_ids(collab) -> frozenset[int]:
    """Номера участников коллабы одним запросом."""
    return frozenset(CollabMember.objects.filter(collab=collab).values_list("user_id", flat=True))


def can_view(user, collab) -> bool:
    """Живая коллаба видна только своему участнику."""
    return role_of(user, collab) is not None


def can_manage_members(user, collab) -> bool:
    """Добавлять и исключать участников могут владелец и модератор; гость — нет."""
    return role_of(user, collab) in (ROLE_OWNER, ROLE_MODERATOR) and getattr(user, "kind", None) != UserKind.GUEST


def can_edit(user, collab) -> bool:
    """Название, роли и удаление — только владелец-сотрудник."""
    return role_of(user, collab) == ROLE_OWNER and getattr(user, "kind", None) != UserKind.GUEST


def list_for(user):
    """Свои живые коллабы; гость видит только те, где состоит (FR-1187, FR-1192)."""
    if user is None or not getattr(user, "is_authenticated", False):
        return Collab.objects.none()
    return Collab.objects.filter(deleted_at__isnull=True, members__user=user).distinct()


def can_use_list(user) -> bool:
    """Список коллаб открыт по праву `collabs.use` или по членству (сотрудник и гость)."""
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    if getattr(user, "kind", None) == UserKind.EMPLOYEE and permissions.has_permission(user, "collabs.use"):
        return True
    return CollabMember.objects.filter(user=user, collab__deleted_at__isnull=True).exists()


def can_create(user) -> bool:
    """Создавать коллабу может сотрудник с правом `collabs.use` (FR-1187)."""
    return bool(user is not None and getattr(user, "is_authenticated", False)
                and getattr(user, "kind", None) == UserKind.EMPLOYEE
                and permissions.has_permission(user, "collabs.use"))


def require_member(user, collab):
    """Не-член, гость вне своей коллабы и удалённая коллаба — один и тот же 404."""
    if not can_view(user, collab):
        raise Http404
    return collab


def require_manager(user, collab):
    require_member(user, collab)
    if not can_manage_members(user, collab):
        raise PermissionDenied
    return collab


def require_owner(user, collab):
    require_member(user, collab)
    if not can_edit(user, collab):
        raise PermissionDenied
    return collab