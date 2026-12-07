"""Участники и роли коллабы (SPEC-033, T-33013, FR-1188, FR-1196, FR-1197, FR-1199).

Добавление, смена роли, исключение и выход меняют `CollabMember` и
`ChatMember` в одной транзакции; исключённому ставится `left_at`, история
остаётся. Сессии гостя закрываются сразу, а гость без других живых коллаб
обезличивается. Гость не приглашает и не меняет роли: службы отвечают
`PermissionDenied`.
"""
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from apps.collabs.models import Collab, CollabMember
from apps.core.models import User, UserKind, UserState
from apps.core.services import audit, sessions
from apps.disk.models import Disk
from apps.messenger.models import ChatMember

from . import access, collabs as collab_service

ROLES = (CollabMember.Role.OWNER, CollabMember.Role.MODERATOR, CollabMember.Role.MEMBER)


class MemberError(Exception):
    """Участника нельзя добавить, исключить или сделать владельцем."""


def _moment(now=None):
    return now or timezone.now()


def _locked_collab(collab) -> Collab:
    locked = Collab.objects.select_for_update().get(pk=collab.pk)
    if locked.deleted_at is not None:
        raise MemberError("Коллаба удалена.")
    return locked


def _live_membership(collab, user) -> CollabMember | None:
    return CollabMember.objects.filter(collab=collab, user=user).first()


def _chat_join(collab, user, moment) -> None:
    """Строка состава чата: вернувшемуся обнуляется `left_at`."""
    row, created = ChatMember.objects.get_or_create(
        chat_id=collab.chat_id, user=user,
        defaults={"is_creator": user.pk == collab.owner_id, "joined_at": moment})
    if not created and row.left_at is not None:
        ChatMember.objects.filter(pk=row.pk).update(left_at=None, joined_at=moment)


def _chat_leave(collab, user, moment) -> None:
    ChatMember.objects.filter(chat_id=collab.chat_id, user=user, left_at__isnull=True).update(left_at=moment)


def _employee_eligible(user) -> bool:
    return (user is not None and user.kind == UserKind.EMPLOYEE
            and user.state not in (UserState.DISMISSED, UserState.INVITED))


def add_employee(actor, collab, user, *, role=CollabMember.Role.MEMBER, now=None) -> CollabMember:
    """Добавить сотрудника из справочника; он сразу в составе чата (FR-1188, FR-1196)."""
    access.require_manager(actor, collab)
    if not _employee_eligible(user):
        raise MemberError("В коллабу добавляют действующего сотрудника.")
    if role not in (CollabMember.Role.MODERATOR, CollabMember.Role.MEMBER):
        raise MemberError("Сотруднику можно дать роль модератора или участника.")
    moment = _moment(now)
    with transaction.atomic():
        locked = _locked_collab(collab)
        existing = _live_membership(locked, user)
        if existing is not None:
            _chat_join(locked, user, moment)
            return existing
        member = CollabMember.objects.create(collab=locked, user=user, role=role, created_at=moment)
        _chat_join(locked, user, moment)
        audit.record("collab.member_added", actor=actor, object_type="collab", object_id=locked.pk,
                     after={"user": user.pk, "role": role})
    return member


def change_role(actor, collab, user, role, *, now=None) -> CollabMember:
    """Сменить роль: только владелец; владельцем никого не назначают, гость — только участник."""
    access.require_owner(actor, collab)
    if role not in ROLES:
        raise MemberError("Неизвестная роль.")
    if role == CollabMember.Role.OWNER:
        raise MemberError("Владелец коллабы один и меняется только вместе с коллабой.")
    moment = _moment(now)
    with transaction.atomic():
        locked = _locked_collab(collab)
        member = CollabMember.objects.select_for_update().filter(collab=locked, user=user).first()
        if member is None:
            raise MemberError("Этот человек не участник коллабы.")
        if member.role == CollabMember.Role.OWNER:
            raise MemberError("Роль владельца не меняется.")
        if user.kind == UserKind.GUEST and role != CollabMember.Role.MEMBER:
            raise MemberError("Гость всегда участник.")
        if member.role != role:
            before = member.role
            member.role = role
            member.save(update_fields=["role"])
            audit.record("collab.role_changed", actor=actor, object_type="collab", object_id=locked.pk,
                         before={"user": user.pk, "role": before},
                         after={"user": user.pk, "role": role})
    return member


def _anonymize_if_last(user_id, moment) -> None:
    """Гость без других живых коллаб обезличивается: почта и приглашения стираются."""
    user = User.objects.filter(pk=user_id).first()
    if user is None or user.kind != UserKind.GUEST:
        return
    if not CollabMember.objects.filter(user_id=user_id, collab__deleted_at__isnull=True).exists():
        collab_service.anonymize_guest(user, now=moment)


def _detach(collab, member, moment) -> None:
    CollabMember.objects.filter(pk=member.pk).delete()
    _chat_leave(collab, member.user, moment)


def remove_member(actor, collab, user, *, now=None) -> None:
    """Исключить участника: владелец — любого, кроме себя; модератор — только участника."""
    access.require_manager(actor, collab)
    moment = _moment(now)
    with transaction.atomic():
        locked = _locked_collab(collab)
        member = CollabMember.objects.select_for_update().filter(collab=locked, user=user).first()
        if member is None:
            raise MemberError("Этот человек не участник коллабы.")
        if member.user_id == locked.owner_id:
            raise MemberError("Владельца исключить нельзя.")
        if member.user_id == getattr(actor, "pk", None):
            raise MemberError("Чтобы выйти из коллабы, используйте «Выйти».")
        if (access.role_of(actor, locked) == CollabMember.Role.MODERATOR
                and member.role != CollabMember.Role.MEMBER):
            raise MemberError("Модератор исключает только участников.")
        _detach(locked, member, moment)
        audit.record("collab.member_removed", actor=actor, object_type="collab", object_id=locked.pk,
                     after={"user": user.pk, "role": member.role})
        if user.kind == UserKind.GUEST:
            sessions.close_all(user)
            _anonymize_if_last(user.pk, moment)


def leave(user, collab, *, now=None) -> None:
    """Выйти из коллабы: владелец не выходит, история и чат остаются (FR-1197)."""
    access.require_member(user, collab)
    if access.role_of(user, collab) == CollabMember.Role.OWNER:
        raise MemberError("Владелец не может выйти из своей коллабы: её можно удалить.")
    moment = _moment(now)
    with transaction.atomic():
        locked = _locked_collab(collab)
        member = CollabMember.objects.select_for_update().filter(collab=locked, user=user).first()
        if member is None:
            raise MemberError("Вы не участник коллабы.")
        _detach(locked, member, moment)
        audit.record("collab.left", actor=user, object_type="collab", object_id=locked.pk,
                     after={"user": user.pk, "role": member.role})
        if user.kind == UserKind.GUEST:
            sessions.close_all(user)
            _anonymize_if_last(user.pk, moment)


def sync_chat(collab) -> None:
    """Привести состав чата к составу коллабы (для восстановления после сбоя)."""
    moment = timezone.now()
    members = {row.user_id for row in CollabMember.objects.filter(collab=collab).select_related("user")}
    for user_id in members:
        row = ChatMember.objects.filter(chat_id=collab.chat_id, user_id=user_id).first()
        if row is None or row.left_at is not None:
            _chat_join(collab, User.objects.get(pk=user_id), moment)
    ChatMember.objects.filter(chat_id=collab.chat_id, left_at__isnull=True).exclude(
        user_id__in=members).update(left_at=moment)


def close_sessions(user) -> int:
    """Закрыть все сессии гостя (исключение, выход из последней коллабы)."""
    return sessions.close_all(user)


def anonymize_guest(user, *, now=None) -> User:
    """Обезличить гостя службой жизненного цикла (T-33013, FR-1199)."""
    return collab_service.anonymize_guest(user, now=now)


def collab_disk(collab) -> Disk:
    """Диск коллабы: `get_or_create` при открытии (FR-1195)."""
    return collab_service.disk_for(collab)