"""Включение и отключение модулей `/settings/modules/` (PLAN-027, FR-1090…FR-1092)."""
from django.http import HttpResponseRedirect
from django.views.decorators.http import require_GET, require_POST

from apps.core.services import modules
from apps.core.services.permissions import require_permission

from .common import flash, render_page

URL = "/settings/modules/"


@require_permission("modules.manage")
@require_GET
def page(request):
    return render_page(request, "settings/modules.html", {"modules": modules.registry()})


@require_permission("modules.manage")
@require_POST
def toggle(request, code: str):
    enable = request.POST.get("enabled") == "1"
    try:
        module = modules.toggle(code, enabled=enable, actor=request.user, ip=request.client_ip)
    except ValueError as error:
        flash(request, str(error), error=True)
    else:
        flash(request, f"Модуль «{module.title}» {'включён' if enable else 'выключен'}.")
    return HttpResponseRedirect(URL)