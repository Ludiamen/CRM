"""Страницы диска: хранилище, папка, карточка файла (SPEC-031)."""
from django.apps import apps as django_apps
from django.http import Http404
from django.views.decorators.http import require_GET

from apps.core.services.permissions import require_permission
from apps.core.views.common import render_page

from ..models import Disk, DiskFile, DiskFolder
from ..services import folders as folder_service, storages


def _listing(disk: Disk, folder: DiskFolder | None) -> dict:
    folders = (DiskFolder.objects.filter(disk=disk, parent=folder, deleted_at__isnull=True)
               .select_related("created_by").order_by("name"))
    files = (DiskFile.objects.filter(disk=disk, folder=folder, deleted_at__isnull=True)
             .select_related("created_by", "current_version").order_by("name"))
    return {"folders": folders, "files": files}


def _storage_context(request, disk: Disk, *, title: str, folder: DiskFolder | None = None, **extra) -> dict:
    return {"disk": disk, "title": title, "folder": folder,
            "breadcrumbs": folder_service.breadcrumbs(folder),
            "can_write": storages.can_write(request.user, disk),
            "can_manage": storages.can_manage(request.user, disk),
            **_listing(disk, folder), **extra}


@require_GET
@require_permission("disk.use")
def index(request):
    disk = storages.personal_for(request.user)
    context = _storage_context(request, disk, title="Мой диск")
    context["storage_kind"] = "personal"
    return render_page(request, "disk/index.html", context)


@require_GET
@require_permission("disk.use")
def common(request):
    disk = storages.common()
    context = _storage_context(request, disk, title="Общий диск")
    context["storage_kind"] = "common"
    return render_page(request, "disk/index.html", context)


@require_GET
@require_permission("disk.use")
def folder(request, folder_id):
    row = folder_service.folder_or_none(request.user, folder_id)
    if row is None:
        raise Http404
    context = _storage_context(request, row.disk, title=row.name, folder=row)
    context["storage_kind"] = "personal" if row.disk.kind == Disk.Kind.PERSONAL else row.disk.kind
    return render_page(request, "disk/index.html", context)


@require_GET
@require_permission("disk.use")
def file_card(request, file_id):
    from ..services import files

    row = files.file_or_none(request.user, file_id)
    if row is None:
        raise Http404
    versions = row.versions.select_related("uploaded_by").order_by("-number")
    context = {"disk": row.disk, "file": row, "versions": versions,
               "breadcrumbs": folder_service.breadcrumbs(row.folder),
               "can_write": storages.can_write(request.user, row.disk),
               "can_manage": storages.can_manage_item(request.user, row.disk, row.created_by_id)}
    return render_page(request, "disk/file.html", context)

@require_GET
@require_permission("disk.use")
def groups(request):
    GroupMember = django_apps.get_model("groups", "GroupMember")
    rows = (GroupMember.objects.filter(user=request.user, group__deleted_at__isnull=True)
            .select_related("group").order_by("group__title"))
    return render_page(request, "disk/groups.html", {"rows": rows})


@require_GET
@require_permission("disk.use")
def group(request, group_id):
    disk = storages.visible_disk(request.user, "group", group_id)
    if disk is None or not storages.can_read(request.user, disk):
        raise Http404
    context = _storage_context(request, disk, title=f"Диск группы «{disk.group.title}»")
    context["storage_kind"] = "group"
    context["group"] = disk.group
    return render_page(request, "disk/index.html", context)
