"""Хранилища диска и доступ к ним (SPEC-031, FR-1149…FR-1152, NFR-837).

Личный диск принадлежит сотруднику, общий — компании, групповой — рабочей
группе. Чужие личные диски администратор не видит; доступ к групповому
диску даёт членство в группе, а не право управления диском.
"""
from django.apps import apps as django_apps

from apps.core.services import permissions as perms

from ..models import Disk


class DiskError(ValueError):
    """Отказ диска: код и сообщение для формы."""

    def __init__(self, code: str, message: str, field: str = ""):
        super().__init__(message)
        self.code = code
        self.message = message
        self.field = field


def personal_for(user) -> Disk:
    """Личный диск сотрудника; создаётся при первом открытии."""
    disk, _ = Disk.objects.get_or_create(kind=Disk.Kind.PERSONAL, owner=user)
    return disk


def common() -> Disk:
    """Общий диск портала."""
    disk, _ = Disk.objects.get_or_create(kind=Disk.Kind.COMMON)
    return disk


def group_for(group) -> Disk:
    """Диск рабочей группы; создаётся при первом открытии."""
    disk, _ = Disk.objects.get_or_create(kind=Disk.Kind.GROUP, group=group)
    return disk


def collab_for(collab) -> Disk:
    """Диск коллабы; один на коллабу, создаётся при первом открытии (FR-1195)."""
    disk, _ = Disk.objects.get_or_create(kind=Disk.Kind.COLLAB, collab=collab)
    return disk


def collab_role(user, collab):
    """Роль участника коллабы или `None` (членство, без права `collabs.use`)."""
    CollabMember = django_apps.get_model("collabs", "CollabMember")
    return CollabMember.objects.filter(collab=collab, user=user).values_list("role", flat=True).first()


def _collab_alive(collab) -> bool:
    return collab is not None and collab.deleted_at is None


def group_role(user, group):
    """Роль сотрудника в группе или `None` по членству, без права `groups.use`."""
    GroupMember = django_apps.get_model("groups", "GroupMember")
    return GroupMember.objects.filter(group=group, user=user).values_list("role", flat=True).first()


def can_read(user, disk: Disk) -> bool:
    if disk is None or not getattr(user, "is_authenticated", False):
        return False
    if disk.kind == Disk.Kind.PERSONAL:
        return disk.owner_id == user.pk
    if disk.kind == Disk.Kind.COMMON:
        return perms.has_permission(user, "disk.use")
    if disk.kind == Disk.Kind.GROUP:
        group = disk.group
        return group is not None and group.deleted_at is None and group_role(user, group) is not None
    if disk.kind == Disk.Kind.COLLAB:
        return _collab_alive(disk.collab) and collab_role(user, disk.collab) is not None
    return False


def can_write(user, disk: Disk) -> bool:
    if not can_read(user, disk):
        return False
    if disk.kind == Disk.Kind.PERSONAL:
        return True
    if disk.kind == Disk.Kind.COMMON:
        return perms.has_permission(user, "disk.manage")
    if disk.kind == Disk.Kind.COLLAB:
        return True
    group = disk.group
    return bool(group and group.archived_at is None and group_role(user, group) is not None)


def can_manage(user, disk: Disk) -> bool:
    """Управление содержимым и настройками хранилища."""
    if not can_read(user, disk):
        return False
    if disk.kind == Disk.Kind.PERSONAL:
        return True
    if disk.kind == Disk.Kind.COMMON:
        return perms.has_permission(user, "disk.manage")
    if disk.kind == Disk.Kind.COLLAB:
        return collab_role(user, disk.collab) in ("owner", "moderator")
    group = disk.group
    if group is None or group.archived_at is not None:
        return False
    return group_role(user, group) in ("owner", "moderator")


def can_manage_item(user, disk: Disk, created_by_id=None) -> bool:
    """Может ли сотрудник удалять/менять конкретный файл или папку."""
    if not can_write(user, disk):
        return False
    if disk.kind in (Disk.Kind.GROUP, Disk.Kind.COLLAB):
        if can_manage(user, disk):
            return True
        return created_by_id == user.pk
    return True


def visible_disk(user, kind: str, group_id=None, collab_id=None) -> Disk | None:
    """Хранилище по виду для смотрящего или `None` (чужие — 404)."""
    if kind == Disk.Kind.PERSONAL:
        return personal_for(user)
    if kind == Disk.Kind.COMMON:
        return common()
    if kind == Disk.Kind.GROUP:
        Group = django_apps.get_model("groups", "Group")
        group = Group.objects.filter(pk=group_id, deleted_at__isnull=True).first()
        if group is None:
            return None
        return group_for(group)
    if kind == Disk.Kind.COLLAB:
        Collab = django_apps.get_model("collabs", "Collab")
        collab = Collab.objects.filter(pk=collab_id, deleted_at__isnull=True).first()
        if collab is None:
            return None
        return collab_for(collab)
    return None