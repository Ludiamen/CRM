"""Корзина диска (SPEC-031, FR-1156)."""
from django.http import Http404
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from apps.core.services.permissions import require_permission
from apps.core.views.common import flash, render_page

from ..models import Disk, DiskFile, DiskFolder
from ..services import files as file_service, folders as folder_service, storages


def _trash(disk):
    folders = (DiskFolder.objects.filter(disk=disk, deleted_at__isnull=False)
               .select_related("created_by", "parent").order_by("-deleted_at"))
    files = (DiskFile.objects.filter(disk=disk, deleted_at__isnull=False)
             .select_related("created_by", "folder").order_by("-deleted_at"))
    folders = [row for row in folders if row.parent_id is None or not folder_service.hidden(row.parent)]
    files = [row for row in files if row.folder_id is None or not folder_service.hidden(row.folder)]
    return folders, files


@require_GET
@require_permission("disk.use")
def page(request):
    kind = request.GET.get("kind", "personal")
    disk = storages.visible_disk(request.user, kind, request.GET.get("group"))
    if disk is None or not storages.can_read(request.user, disk):
        raise Http404
    folders, files = _trash(disk)
    return render_page(request, "disk/trash.html", {"disk": disk, "folders": folders, "files": files,
                                                    "storage_kind": kind, "group": disk.group if kind == "group" else None})

@require_POST
@require_permission("disk.use")
def empty(request):
    kind = request.POST.get("kind", "personal")
    disk = storages.visible_disk(request.user, kind, request.POST.get("group"))
    if disk is None or not storages.can_read(request.user, disk):
        raise Http404
    try:
        stored = folder_service.empty_trash(request.user, disk, ip=request.client_ip)
    except folder_service.storages.DiskError as error:
        flash(request, error.message, error=True)
    else:
        file_service.remove_stored(stored)
        flash(request, "Корзина очищена.")
    return redirect(reverse("disk:trash") + ("?kind=" + kind if kind != "personal" else ""))
