"""Файлы диска: загрузка, версии, скачивание и корзина (SPEC-031)."""
from django.http import Http404, HttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from apps.core.models import StoredFile
from apps.core.services import file_response
from apps.core.services.permissions import require_permission
from apps.core.views.common import flash, safe_next

from ..models import Disk, DiskFile, DiskFolder, DiskVersion
from ..services import files as service, storages
from ..services.storages import DiskError


def _back(request, default="/disk/"):
    return safe_next(request, request.POST.get("next"), default)


def _disk_from_post(request, folder_id=None):
    folder_id = folder_id or request.POST.get("folder")
    if folder_id:
        folder = DiskFolder.objects.select_related("disk", "disk__group").filter(pk=folder_id).first()
        if folder is None:
            raise Http404
        return folder.disk, folder
    kind = request.POST.get("kind", Disk.Kind.PERSONAL)
    disk = storages.visible_disk(request.user, kind)
    if disk is None or not storages.can_read(request.user, disk):
        raise Http404
    return disk, None


def _fail(request, error, fallback):
    flash(request, error.message, error=True)
    return redirect(_back(request, fallback))


@require_POST
@require_permission("disk.use")
def upload(request, folder_id=None):
    try:
        disk, folder = _disk_from_post(request, folder_id)
        row = service.upload(request.user, disk, folder, request.FILES.get("file"),
                             name=request.POST.get("name") or None,
                             description=request.POST.get("description", ""),
                             ip=request.client_ip)
    except DiskError as error:
        return _fail(request, error, reverse("disk:index"))
    target = reverse("disk:folder", args=[folder.pk]) if folder else (
        reverse("disk:common") if disk.kind == Disk.Kind.COMMON else reverse("disk:index"))
    return redirect(target)


@require_GET
@require_permission("disk.use")
def download(request, file_id):
    row = service.file_or_none(request.user, file_id)
    path = service.download_path(request.user, row) if row else None
    if path is None:
        raise Http404
    return file_response.download(row.current_version.stored_file, row.name)


@require_GET
@require_permission("disk.use")
def version_download(request, file_id, number):
    row = service.file_or_none(request.user, file_id)
    if row is None:
        raise Http404
    version = row.versions.select_related("stored_file").filter(number=number).first()
    if version is None or version.state != DiskVersion.State.ACTIVE:
        raise Http404
    return file_response.download(version.stored_file, f"{row.name}.v{number}")


@require_POST
@require_permission("disk.use")
def upload_version(request, file_id):
    row = service.file_or_none(request.user, file_id)
    if row is None:
        raise Http404
    try:
        service.new_version(request.user, row, request.FILES.get("file"), ip=request.client_ip)
    except DiskError as error:
        return _fail(request, error, reverse("disk:file", args=[row.pk]))
    return redirect(reverse("disk:file", args=[row.pk]))


@require_POST
@require_permission("disk.use")
def restore_version(request, file_id, number):
    row = service.file_or_none(request.user, file_id)
    if row is None:
        raise Http404
    try:
        service.restore_version(request.user, row, number, ip=request.client_ip)
    except DiskError as error:
        return _fail(request, error, reverse("disk:file", args=[row.pk]))
    return redirect(reverse("disk:file", args=[row.pk]))


@require_POST
@require_permission("disk.use")
def delete_version(request, file_id, number):
    row = service.file_or_none(request.user, file_id)
    if row is None:
        raise Http404
    try:
        stored = service.delete_version(request.user, row, number, ip=request.client_ip)
    except DiskError as error:
        return _fail(request, error, reverse("disk:file", args=[row.pk]))
    service.remove_stored(stored)
    return redirect(reverse("disk:file", args=[row.pk]))


@require_POST
@require_permission("disk.use")
def trash(request, file_id):
    row = service.file_or_none(request.user, file_id)
    if row is None:
        raise Http404
    try:
        service.trash(request.user, row, ip=request.client_ip)
    except DiskError as error:
        return _fail(request, error, reverse("disk:file", args=[row.pk]))
    return redirect(reverse("disk:common") if row.disk.kind == Disk.Kind.COMMON else reverse("disk:index"))


@require_POST
@require_permission("disk.use")
def restore(request, file_id):
    row = DiskFile.objects.select_related("disk").filter(pk=file_id).first()
    if row is None or not storages.can_read(request.user, row.disk):
        raise Http404
    try:
        service.restore(request.user, row, ip=request.client_ip)
    except DiskError as error:
        return _fail(request, error, reverse("disk:trash"))
    return redirect(reverse("disk:trash"))


@require_POST
@require_permission("disk.use")
def destroy(request, file_id):
    row = DiskFile.objects.select_related("disk").filter(pk=file_id).first()
    if row is None or not storages.can_read(request.user, row.disk):
        raise Http404
    try:
        stored = service.destroy(request.user, row, ip=request.client_ip)
    except DiskError as error:
        return _fail(request, error, reverse("disk:trash"))
    service.remove_stored(stored)
    return redirect(reverse("disk:trash"))