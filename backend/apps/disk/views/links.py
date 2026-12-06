"""Публичные ссылки: создание, отзыв, страница без входа (SPEC-031)."""
from django.core.cache import cache
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from apps.core.services import file_response
from apps.core.services.permissions import require_permission
from apps.core.views.common import flash, render_page

from ..models import DiskFile, DiskFolder, ExternalLink
from ..services import links as service, storages
from ..services.storages import DiskError


def _public(response):
    response["Cache-Control"] = "no-store"
    response["Referrer-Policy"] = "no-referrer"
    response["X-Robots-Tag"] = "noindex"
    return response


def _file(request, file_id):
    row = DiskFile.objects.select_related("disk", "folder").filter(pk=file_id).first()
    if row is None or not storages.can_read(request.user, row.disk):
        raise Http404
    return row


@require_POST
@require_permission("disk.use")
def create(request, file_id=None, folder_id=None):
    kind = request.POST.get("kind", "personal")
    disk = storages.visible_disk(request.user, kind, request.POST.get("group"))
    if disk is None or not storages.can_read(request.user, disk):
        raise Http404
    file = folder = None
    target_file = file_id or request.POST.get("file")
    target_folder = folder_id or request.POST.get("folder")
    if target_file:
        file = _file(request, target_file)
        disk = file.disk
    elif target_folder:
        folder = DiskFolder.objects.select_related("disk").filter(pk=target_folder).first()
        if folder is None or not storages.can_read(request.user, folder.disk):
            raise Http404
        disk = folder.disk
    try:
        _, token = service.create(request.user, disk, file=file, folder=folder, ip=request.client_ip)
    except DiskError as error:
        flash(request, error.message, error=True)
    else:
        url = service.url_for(token)
        flash(request, "Публичная ссылка создана.", link=(url, url))
    return redirect(request.POST.get("next") or reverse("disk:index"))


@require_POST
@require_permission("disk.use")
def revoke(request, link_id):
    link = ExternalLink.objects.select_related("disk").filter(pk=link_id).first()
    if link is None or not storages.can_read(request.user, link.disk):
        raise Http404
    try:
        service.revoke(request.user, link, ip=request.client_ip)
        flash(request, "Публичная ссылка отозвана.")
    except DiskError as error:
        flash(request, error.message, error=True)
    return redirect(request.POST.get("next") or reverse("disk:index"))


@require_GET
def public_open_page(request):
    return _public(render(request, "disk/public_shell.html"))


@csrf_exempt
@require_POST
def public_open(request):
    key = f"disk_open:{request.client_ip or 'unknown'}"
    attempts = cache.get(key, 0)
    if attempts >= 30:
        return _public(render(request, "disk/public_gone.html", status=429))
    cache.set(key, attempts + 1, 60)
    link = service.open_token(request.POST.get("token", ""), request)
    if link is None:
        return _public(render(request, "disk/public_gone.html", status=404))
    return redirect(reverse("disk:public_view"))


@require_GET
def public_view(request):
    link = service.current(request)
    if link is None:
        return _public(render(request, "disk/public_gone.html", status=404))
    if link.file_id:
        row = DiskFile.objects.select_related("current_version").filter(pk=link.file_id).first()
        if row is None:
            return _public(render(request, "disk/public_gone.html", status=404))
        return _public(render_page(request, "disk/public_file.html", {"link": link, "file": row}))
    folder = DiskFolder.objects.filter(pk=link.folder_id).first()
    if folder is None:
        return _public(render(request, "disk/public_gone.html", status=404))
    return _public(render_page(request, "disk/public_folder.html", {
        "link": link, "folder": folder, "files": service.folder_files(folder)}))


@require_GET
def public_download(request, file_id):
    link = service.current(request)
    if link is None:
        raise Http404
    row = DiskFile.objects.select_related("current_version", "current_version__stored_file").filter(pk=file_id).first()
    if row is None or not service.can_download(link, row) or row.current_version is None:
        raise Http404
    if row.current_version.state != "active":
        raise Http404
    service.count_download(link)
    return _public(file_response.download(row.current_version.stored_file, row.name))