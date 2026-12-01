"""Доступ к группам и карточкам (срез 021; SPEC-021, FR-981, FR-997)."""
from django.db.models import Q

from apps.core.models import User, UserState
from apps.core.services import permissions
from apps.groups.models import Group, GroupInvite, GroupMember, GroupRequest


def has_use(user, *, fresh: bool = False) -> bool:
    """Есть ли `groups.use`; `fresh` перечитывает права без кэша после блокировок."""
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    if fresh:
        state = User.objects.filter(pk=user.pk).values_list("state", flat=True).first()
        if state != UserState.ACTIVE:
            return False
        return "groups.use" in permissions.permissions_of(user, fresh=True)
    return user.state == UserState.ACTIVE and permissions.has_permission(user, "groups.use")


def role(user, group) -> str | None:
    """Роль участника или `None`; без `groups.use` и у неактивных — `None`."""
    if not has_use(user, fresh=True):
        return None
    row = GroupMember.objects.filter(group=group, user=user).first()
    return row.role if row else None


def member_role(user, group) -> str | None:
    """Псевдоним `role` для сервисного контракта SPEC-021."""
    return role(user, group)


def is_member(user, group) -> bool:
    return role(user, group) is not None


def can_view(user, group) -> bool:
    """Полная карточка: участник или открытая неудалённая активная группа."""
    if group is None or group.deleted_at is not None or not has_use(user, fresh=True):
        return False
    if is_member(user, group):
        return True
    if group.archived_at is not None:
        return False
    return group.privacy == Group.Privacy.OPEN


def can_view_card(user, group) -> bool:
    """Прямая ссылка: участник/открытая группа или краткая карточка закрытой."""
    if group is None or group.deleted_at is not None:
        return False
    if can_view(user, group):
        return True
    return group.archived_at is None and has_use(user, fresh=True)


def can_request(user, group) -> bool:
    return (can_view_card(user, group) and not is_member(user, group)
            and group.privacy == Group.Privacy.CLOSED and group.archived_at is None
            and not GroupInvite.objects.filter(group=group, user=user).exists()
            and not GroupRequest.objects.filter(group=group, user=user).exists())


def visible_groups(user):
    """Группы в списке: открытые активные и мои; закрытые чужие не входят."""
    if not has_use(user):
        return Group.objects.none()
    return (Group.objects.filter(deleted_at__isnull=True)
            .filter(Q(privacy=Group.Privacy.OPEN, archived_at__isnull=True)
                    | Q(members__user=user))
            .distinct())


def archived_groups(user):
    if not has_use(user):
        return Group.objects.none()
    return Group.objects.filter(deleted_at__isnull=True, archived_at__isnull=False, members__user=user).distinct()


def can_edit(user, group) -> bool:
    return role(user, group) == GroupMember.Role.OWNER


def can_manage_members(user, group) -> bool:
    return role(user, group) in (GroupMember.Role.OWNER, GroupMember.Role.MODERATOR)


def can_delete(user, group) -> bool:
    return can_edit(user, group) and group.archived_at is not None and group.deleted_at is None
