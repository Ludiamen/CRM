"""Состав группы, приглашения и заявки (срез 021; SPEC-021, FR-982…985)."""
from django.db import transaction

from apps.core.extensions import Draft
from apps.core.models import User, UserKind, UserState
from apps.core.services import audit
from apps.groups.models import Group, GroupInvite, GroupMember, GroupRequest
from apps.groups.services import access
from apps.groups.services.groups import GroupError, _advisory, _locked, _require_active
from apps.notify.services import dispatch

INVITED = "groups.invited"
REQUESTED = "groups.requested"
DECIDED = "groups.decided"
REMOVED = "groups.removed"


def _notify(code: str, user_id: int, text: str, group: Group) -> None:
    dispatch.create(code, [Draft(user_id=user_id, text=text, url=f"/groups/{group.pk}/",
                                 object_ref=f"groups.group:{group.pk}")])


def _active(user) -> None:
    row = User.objects.filter(pk=user.pk).values_list("state", "kind").first() if user else None
    if row != (UserState.ACTIVE, UserKind.EMPLOYEE):
        raise GroupError("group_user_inactive", "user", "Сотрудник неактивен")


def _require_use(actor) -> None:
    if not access.has_use(actor, fresh=True):
        raise GroupError("groups_forbidden", "group", "Недостаточно прав для работы с группами")


def _manager(actor, group) -> None:
    _require_use(actor)
    if not access.can_manage_members(actor, group):
        raise GroupError("group_members_forbidden", "group", "Недостаточно прав для управления составом")


def _owner(actor, group) -> None:
    _require_use(actor)
    if not access.can_edit(actor, group):
        raise GroupError("group_role_forbidden", "group", "Действие доступно владельцу")


def _revoke_access(actor) -> None:
    """Эксклюзивный ключ времени до строк: отзыв меняет видимость задач группы."""
    from apps.tasks.services import time_entries

    time_entries._advisory(False)


def _revoke_tasks(group, user) -> None:
    """Отозвать доступ к задачам группы и закрыть таймеры потерявшего доступ."""
    from apps.tasks.services import time_entries

    ids = list(group.tasks.values_list("pk", flat=True))
    if ids:
        time_entries.record_revocation([user.pk], task_ids=ids)
        for task in group.tasks.select_related("author", "assignee"):
            time_entries.close_lost_access(task, [user.pk])


def _group_lock() -> None:
    _advisory(False)


def join(actor, group) -> GroupMember:
    with transaction.atomic():
        _group_lock()
        locked = _locked(group.pk)
        _require_use(actor)
        _active(actor)
        _require_active(locked)
        if access.is_member(actor, locked):
            return locked.members.get(user=actor)
        if locked.privacy != Group.Privacy.OPEN:
            raise GroupError("group_closed", "group", "В закрытую группу можно вступить по приглашению или заявке")
        row = GroupMember.objects.create(group=locked, user=actor, role=GroupMember.Role.MEMBER)
        GroupInvite.objects.filter(group=locked, user=actor).delete()
        GroupRequest.objects.filter(group=locked, user=actor).delete()
        audit.record("groups.member_added", actor=actor, object_type="groups.member", object_id=row.pk,
                     after={"group": locked.pk, "user": actor.pk, "role": "member"})
    return row


def accept_invite(actor, group) -> GroupMember:
    with transaction.atomic():
        _group_lock()
        locked = _locked(group.pk)
        _require_use(actor)
        _active(actor)
        _require_active(locked)
        invite = GroupInvite.objects.select_for_update().filter(group=locked, user=actor).first()
        if invite is None:
            raise GroupError("group_invite_missing", "group", "Приглашение не найдено")
        row, _created = GroupMember.objects.get_or_create(
            group=locked, user=actor, defaults={"role": GroupMember.Role.MEMBER})
        invite.delete()
        GroupRequest.objects.filter(group=locked, user=actor).delete()
        audit.record("groups.member_added", actor=actor, object_type="groups.member", object_id=row.pk,
                     after={"group": locked.pk, "user": actor.pk, "role": row.role})
    return row


def decline_invite(actor, group) -> None:
    with transaction.atomic():
        _group_lock()
        locked = _locked(group.pk)
        _require_use(actor)
        _require_active(locked)
        invite = GroupInvite.objects.select_for_update().filter(group=locked, user=actor).first()
        if invite is None:
            raise GroupError("group_invite_missing", "group", "Приглашение не найдено")
        invite_pk = invite.pk
        invite.delete()
        audit.record("groups.invited", actor=actor, object_type="groups.invite", object_id=invite_pk,
                     after={"group": locked.pk, "user": actor.pk, "decision": "declined"})


def invite(actor, group, user) -> GroupInvite:
    with transaction.atomic():
        _group_lock()
        locked = _locked(group.pk)
        _manager(actor, locked)
        _require_active(locked)
        _active(user)
        if GroupMember.objects.filter(group=locked, user=user).exists():
            raise GroupError("group_already_member", "user", "Сотрудник уже состоит в группе")
        if GroupInvite.objects.filter(group=locked, user=user).exists():
            raise GroupError("group_invite_exists", "user", "Приглашение уже отправлено")
        invite = GroupInvite.objects.create(group=locked, user=user, invited_by=actor)
        audit.record("groups.invited", actor=actor, object_type="groups.invite", object_id=invite.pk,
                     after={"group": locked.pk, "user": user.pk})
        _notify(INVITED, user.pk, "Вас пригласили в группу", locked)
    return invite


def cancel_invite(actor, group, user) -> None:
    with transaction.atomic():
        _group_lock()
        locked = _locked(group.pk)
        _manager(actor, locked)
        _require_active(locked)
        invite = GroupInvite.objects.select_for_update().filter(group=locked, user=user).first()
        if invite is None:
            raise GroupError("group_invite_missing", "user", "Приглашение не найдено")
        invite_pk = invite.pk
        invite.delete()
        audit.record("groups.invited", actor=actor, object_type="groups.invite", object_id=invite_pk,
                     after={"group": locked.pk, "user": user.pk, "decision": "cancelled"})


def request_join(actor, group, message="") -> GroupRequest:
    text = (message or "").strip()
    if len(text) > 500:
        raise GroupError("group_request_text", "message", "Текст заявки — до 500 знаков")
    with transaction.atomic():
        _group_lock()
        locked = _locked(group.pk)
        _require_use(actor)
        _active(actor)
        _require_active(locked)
        if locked.privacy != Group.Privacy.CLOSED:
            raise GroupError("group_open", "group", "В открытую группу вступают без заявки")
        if GroupMember.objects.filter(group=locked, user=actor).exists():
            raise GroupError("group_already_member", "user", "Сотрудник уже состоит в группе")
        if GroupInvite.objects.filter(group=locked, user=actor).exists():
            raise GroupError("group_invited", "group", "Есть приглашение: примите его")
        if GroupRequest.objects.filter(group=locked, user=actor).exists():
            raise GroupError("group_request_exists", "group", "Заявка уже подана")
        row = GroupRequest.objects.create(group=locked, user=actor, message=text)
        audit.record("groups.requested", actor=actor, object_type="groups.request", object_id=row.pk,
                     after={"group": locked.pk, "user": actor.pk})
        recipients = {locked.owner_id}
        recipients |= set(locked.members.filter(role=GroupMember.Role.MODERATOR).values_list("user_id", flat=True))
        for user_id in sorted(recipients):
            _notify(REQUESTED, user_id, "Новая заявка на вступление в группу", locked)
    return row


def cancel_request(actor, group) -> None:
    with transaction.atomic():
        _group_lock()
        locked = _locked(group.pk)
        _require_use(actor)
        _require_active(locked)
        request = GroupRequest.objects.select_for_update().filter(group=locked, user=actor).first()
        if request is None:
            raise GroupError("group_request_missing", "group", "Заявка не найдена")
        request_pk = request.pk
        request.delete()
        audit.record("groups.requested", actor=actor, object_type="groups.request", object_id=request_pk,
                     after={"group": locked.pk, "user": actor.pk, "decision": "cancelled"})


def approve_request(actor, group, user) -> GroupMember:
    with transaction.atomic():
        _group_lock()
        locked = _locked(group.pk)
        _manager(actor, locked)
        _require_active(locked)
        request = GroupRequest.objects.select_for_update().filter(group=locked, user=user).first()
        if request is None:
            raise GroupError("group_request_missing", "user", "Заявка не найдена")
        request_pk = request.pk
        _active(user)
        row, _created = GroupMember.objects.get_or_create(
            group=locked, user=user, defaults={"role": GroupMember.Role.MEMBER})
        request.delete()
        GroupInvite.objects.filter(group=locked, user=user).delete()
        audit.record("groups.request_decided", actor=actor, object_type="groups.request", object_id=request_pk,
                     before={"group": locked.pk, "user": user.pk}, after={"decision": "approved"})
        _notify(DECIDED, user.pk, "Заявка на вступление одобрена", locked)
    return row


def reject_request(actor, group, user) -> None:
    with transaction.atomic():
        _group_lock()
        locked = _locked(group.pk)
        _manager(actor, locked)
        _require_active(locked)
        request = GroupRequest.objects.select_for_update().filter(group=locked, user=user).first()
        if request is None:
            raise GroupError("group_request_missing", "user", "Заявка не найдена")
        request_pk = request.pk
        request.delete()
        audit.record("groups.request_decided", actor=actor, object_type="groups.request", object_id=request_pk,
                     before={"group": locked.pk, "user": user.pk}, after={"decision": "rejected"})
        _notify(DECIDED, user.pk, "Заявка на вступление отклонена", locked)


def remove_member(actor, group, user) -> None:
    with transaction.atomic():
        _revoke_access(actor)
        _group_lock()
        locked = _locked(group.pk)
        _manager(actor, locked)
        _require_active(locked)
        row = GroupMember.objects.select_for_update().filter(group=locked, user=user).first()
        if row is None:
            raise GroupError("group_member_missing", "user", "Сотрудник не состоит в группе")
        if row.role == GroupMember.Role.OWNER:
            raise GroupError("group_owner_protected", "user", "Владельца нельзя исключить")
        if row.role == GroupMember.Role.MODERATOR and not access.can_edit(actor, locked):
            raise GroupError("group_moderator_protected", "user", "Модератора исключает только владелец")
        row_pk, role = row.pk, row.role
        row.delete()
        _revoke_tasks(locked, user)
        audit.record("groups.member_removed", actor=actor, object_type="groups.member", object_id=row_pk,
                     before={"group": locked.pk, "user": user.pk, "role": role})
        _notify(REMOVED, user.pk, "Вас исключили из группы", locked)


def leave(actor, group) -> None:
    with transaction.atomic():
        _revoke_access(actor)
        _group_lock()
        locked = _locked(group.pk)
        _require_use(actor)
        _require_active(locked)
        row = GroupMember.objects.select_for_update().filter(group=locked, user=actor).first()
        if row is None:
            raise GroupError("group_member_missing", "group", "Вы не состоите в группе")
        if row.role == GroupMember.Role.OWNER:
            raise GroupError("group_owner_transfer_required", "group", "Сначала передайте владение")
        row_pk, role = row.pk, row.role
        row.delete()
        _revoke_tasks(locked, actor)
        audit.record("groups.member_removed", actor=actor, object_type="groups.member", object_id=row_pk,
                     before={"group": locked.pk, "user": actor.pk, "role": role})


def set_moderator(actor, group, user) -> GroupMember:
    with transaction.atomic():
        _group_lock()
        locked = _locked(group.pk)
        _owner(actor, locked)
        _require_active(locked)
        row = GroupMember.objects.select_for_update().filter(group=locked, user=user).first()
        if row is None or row.role == GroupMember.Role.OWNER:
            raise GroupError("group_member_missing", "user", "Сотрудник не может стать модератором")
        if row.role == GroupMember.Role.MODERATOR:
            return row
        row.role = GroupMember.Role.MODERATOR
        row.save(update_fields=["role"])
        audit.record("groups.role_changed", actor=actor, object_type="groups.member", object_id=row.pk,
                     before={"group": locked.pk, "user": user.pk, "role": "member"},
                     after={"group": locked.pk, "user": user.pk, "role": "moderator"})
    return row


def unset_moderator(actor, group, user) -> GroupMember:
    with transaction.atomic():
        _group_lock()
        locked = _locked(group.pk)
        _owner(actor, locked)
        _require_active(locked)
        row = GroupMember.objects.select_for_update().filter(group=locked, user=user).first()
        if row is None or row.role != GroupMember.Role.MODERATOR:
            raise GroupError("group_member_missing", "user", "Сотрудник не модератор")
        row.role = GroupMember.Role.MEMBER
        row.save(update_fields=["role"])
        audit.record("groups.role_changed", actor=actor, object_type="groups.member", object_id=row.pk,
                     before={"group": locked.pk, "user": user.pk, "role": "moderator"},
                     after={"group": locked.pk, "user": user.pk, "role": "member"})
    return row
