"""Страница настроек диска (SPEC-031, FR-1159)."""
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from apps.core.services.permissions import require_permission
from apps.core.views.common import flash, render_page

from ..services import settings as service
from ..services.storages import DiskError


@require_permission("disk.manage")
@require_http_methods(["GET", "POST"])
def page(request):
    row = service.get()
    errors = {}
    values = {"public_links_enabled": row.public_links_enabled, "version_limit": row.version_limit,
              "trash_days": row.trash_days}
    if request.method == "POST":
        values = {"public_links_enabled": request.POST.get("public_links_enabled") == "1",
                  "version_limit": request.POST.get("version_limit", ""),
                  "trash_days": request.POST.get("trash_days", "")}
        try:
            service.update(request.user, **values, ip=request.client_ip)
        except DiskError as error:
            errors[error.field or "form"] = error.message
        else:
            flash(request, "Настройки диска сохранены.")
            return redirect(reverse("disk:settings"))
    return render_page(request, "disk/settings.html", {"values": values, "errors": errors})