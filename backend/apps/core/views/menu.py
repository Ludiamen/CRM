"""Личная настройка левого меню `/me/menu/` (PLAN-027, FR-1083…FR-1086)."""
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseRedirect
from django.views.decorators.http import require_GET, require_POST

from apps.core.services import menu_settings, permissions

from .common import flash, render_page

URL = "/me/menu/"


@login_required
@require_GET
def page(request):
    described = permissions.menu_for(request.user, include_hidden=True)
    visible, hidden = menu_settings.apply(request.user, described)
    context = {"visible": visible, "hidden": hidden, "all_count": len(described)}
    return render_page(request, "me/menu.html", context)


@login_required
@require_POST
def save(request):
    described = permissions.menu_for(request.user, include_hidden=True)
    available = {item["url"] for item in described}
    order = [url for url in request.POST.getlist("order") if url in available]
    hidden = [url for url in request.POST.getlist("hidden") if url in available]
    menu_settings.save(request.user, hidden=hidden, order=order)
    flash(request, "Меню сохранено.")
    return HttpResponseRedirect(URL)


@login_required
@require_POST
def reset(request):
    menu_settings.reset(request.user)
    flash(request, "Меню возвращено по умолчанию.")
    return HttpResponseRedirect(URL)
