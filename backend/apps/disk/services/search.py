"""Поиск по диску: названия и описания доступных файлов и папок (FR-1158)."""
from django.apps import apps as django_apps
from django.db.models import Q

from apps.core.extensions import SearchProvider, SearchRow
from apps.core.services import permissions

from ..models import Disk, DiskFile, DiskFolder
from . import folders

CAP = 1000


def _storage_title(disk: Disk) -> str:
    if disk.kind == Disk.Kind.PERSONAL:
        return "Мой диск"
    if disk.kind == Disk.Kind.COMMON:
        return "Общий диск"
    return f"Диск группы «{disk.group.title}»" if disk.group_id else "Диск группы"


def _disks(user):
    if not permissions.has_permission(user, "disk.use"):
        return []
    result = list(Disk.objects.filter(kind=Disk.Kind.PERSONAL, owner=user))
    result.append(Disk.objects.get_or_create(kind=Disk.Kind.COMMON)[0])
    GroupMember = django_apps.get_model("groups", "GroupMember")
    group_ids = list(GroupMember.objects.filter(user=user, group__deleted_at__isnull=True)
                     .values_list("group_id", flat=True))
    result.extend(Disk.objects.filter(kind=Disk.Kind.GROUP, group_id__in=group_ids)
                  .select_related("group"))
    return result


def _matches(disk, parsed):
    text = parsed.text
    folders_qs = (DiskFolder.objects.filter(disk=disk, deleted_at__isnull=True)
                  .filter(Q(name__icontains=text) | Q(description__icontains=text))
                  .select_related("parent", "created_by"))
    files_qs = (DiskFile.objects.filter(disk=disk, deleted_at__isnull=True)
                .filter(Q(name__icontains=text) | Q(description__icontains=text))
                .select_related("folder", "current_version", "created_by"))
    return folders_qs, files_qs


def _rows(user, parsed, limit, offset):
    rows = []
    for disk in _disks(user):
        folders_qs, files_qs = _matches(disk, parsed)
        for folder in folders_qs[:CAP]:
            if folders.hidden(folder):
                continue
            rows.append(SearchRow(title=folder.name, subtitle=_storage_title(disk),
                                  url=f"/disk/folder/{folder.pk}/"))
        for file in files_qs[:CAP]:
            if folders.hidden(file.folder):
                continue
            rows.append(SearchRow(title=file.name, subtitle=_storage_title(disk),
                                  url=f"/disk/file/{file.pk}/"))
    return rows[offset:offset + limit]


def search(user, parsed, limit, offset):
    return _rows(user, parsed, limit, offset)


def count(user, parsed):
    total = 0
    for disk in _disks(user):
        folders_qs, files_qs = _matches(disk, parsed)
        total += sum(1 for folder in folders_qs[:CAP] if not folders.hidden(folder))
        total += sum(1 for file in files_qs[:CAP] if not folders.hidden(file.folder))
        if total > CAP:
            return total, True
    return total, False


def available(user) -> bool:
    return permissions.has_permission(user, "disk.use")


def search_providers() -> list:
    return [SearchProvider(key="disk", title="Диск", order=35, search=search, count=count,
                           available=available)]