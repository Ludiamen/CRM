"""Регистрации диска в точках расширения ядра (SPEC-031)."""
from apps.core.extensions import FilePurpose


def menu_items() -> list[dict]:
    return [
        {"permissions": ("disk.use",), "url": "/disk/", "title": "Диск",
         "icon": "icons/lists.html", "order": 6},
    ]


def file_purposes() -> list:
    from apps.disk.services import files

    return [FilePurpose(purpose="disk", still_waiting=files.still_waiting,
                        clean=files.clean, found=files.found)]


def group_delete_guards() -> list:
    return [_group_guard]


def _group_guard(group):
    """Группа с непустым диском не удаляется (SPEC-031, FR-1152)."""
    from apps.disk.models import Disk, DiskFile, DiskFolder

    disk = Disk.objects.filter(kind=Disk.Kind.GROUP, group=group).first()
    if disk is None:
        return ""
    if DiskFile.objects.filter(disk=disk).exists() or DiskFolder.objects.filter(disk=disk).exists():
        return "Сначала очистите диск группы"
    return ""


def register_all() -> None:
    from apps.core import extensions
    from apps.disk import audit_labels
    from apps.disk.services import search

    extensions.register("menu_items", menu_items)
    extensions.register("file_purposes", file_purposes)
    extensions.register("audit_labels", audit_labels.audit_labels)
    extensions.register("search_providers", search.search_providers)
    extensions.register("group_delete_guards", _group_guard)