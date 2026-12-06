"""Действия с папками диска (SPEC-031, FR-1153, FR-1156)."""
from django.http import Http404
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.core.services.permissions import require_permission
from apps.core.views.common import flash, safe_next
from apps.core.services.permissions import has_permission

from ..models import Disk, DiskFolder
from ..services import folders as service, storages
from ..services.storages import DiskError


def _back(request, default="/disk/"):
    return safe_next(request, request.POST.get("next"), default)


def _folder(request, folder_id, *, write=True):
    row = DiskFolder.objects.select_related("disk", "disk__group").filter(pk=folder_id).first()
    if row is None or service.hidden(row) or not storages.can_read(request.user, row.disk):
        raise Http404
    if write and not storages.can_write(request.user, row.disk):
        raise Http404
    return row


def _fail(request, error: DiskError, fallback):
    flash(request, error.message, error=True)
    return redirect(_back(request, fallback))


@require_POST
@require_permission("disk.use")
def create(request):
    folder = None
    if request.POST.get("parent"):
        folder = _folder(request, request.POST.get("parent"))
    if folder is not None:
        disk = folder.disk
    else:
        kind = request.POST.get("kind", Disk.Kind.PERSONAL)
        disk = storages.visible_disk(request.user, kind)
        if disk is None or not storages.can_read(request.user, disk):
            raise Http404
    try:
        row = service.create(request.user, disk, folder, name=request.POST.get("name", ""),
                             description=request.POST.get("description", ""), ip=request.client_ip)
    except DiskError as error:
        return _fail(request, error, reverse("disk:index"))
    return redirect(reverse("disk:folder", args=[row.pk]))


@require_POST
@require_permission("disk.use")
def rename(request, folder_id):
    row = _folder(request, folder_id)
    try:
        service.rename(request.user, row, name=request.POST.get("name", ""),
                       description=request.POST.get("description"), ip=request.client_ip)
    except DiskError as error:
        return _fail(request, error, reverse("disk:folder", args=[row.pk]))
    return redirect(reverse("disk:folder", args=[row.pk]))


@require_POST
@require_permission("disk.use")
def move(request, folder_id):
    row = _folder(request, folder_id)
    parent = None
    if request.POST.get("parent"):
        parent = _folder(request, request.POST.get("parent"))
    try:
        service.move(request.user, row, parent, ip=request.client_ip)
    except DiskError as error:
        return _fail(request, error, reverse("disk:folder", args=[row.pk]))
    return redirect(reverse("disk:folder", args=[row.pk]))


@require_POST
@require_permission("disk.use")
def trash(request, folder_id):
    row = _folder(request, folder_id)
    try:
        service.trash(request.user, row, ip=request.client_ip)
    except DiskError as error:
        return _fail(request, error, reverse("disk:folder", args=[row.pk]))
    disk = row.disk
    return redirect(reverse("disk:common") if disk.kind == Disk.Kind.COMMON else reverse("disk:index"))


@require_POST
@require_permission("disk.use")
def restore(request, folder_id):
    row = DiskFolder.objects.select_related("disk").filter(pk=folder_id).first()
    if row is None or not storages.can_read(request.user, row.disk):
        raise Http404
    try:
        service.restore(request.user, row, ip=request.client_ip)
    except DiskError as error:
        return _fail(request, error, reverse("disk:trash"))
    return redirect(reverse("disk:trash"))


@require_POST
@require_permission("disk.use")
def destroy(request, folder_id):
    row = DiskFolder.objects.select_related("disk").filter(pk=folder_id).first()
    if row is None or not storages.can_read(request.user, row.disk):
        raise Http404
    try:
        stored = service.destroy(request.user, row, ip=request.client_ip)
    except DiskError as error:
        return _fail(request, error, reverse("disk:trash"))
    from ..services import files as file_service

    file_service.remove_stored(stored)
    return redirect(reverse("disk:trash"))