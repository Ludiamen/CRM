"""Личное избранное `/me/favorites/` (PLAN-027, FR-1078…FR-1082)."""
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseRedirect
from django.views.decorators.http import require_GET, require_POST

from apps.core.services import favorites

from .common import flash, render_page, safe_next

URL = "/me/favorites/"


@login_required
@require_GET
def page(request):
    return render_page(request, "me/favorites.html", {"sections": favorites.listing(request.user)})


@login_required
@require_POST
def add_page(request):
    path = request.POST.get("favorite_path", "").strip()
    title = request.POST.get("favorite_title", "").strip() or favorites.page_title(request.user, path)
    redirect_to = safe_next(request, request.POST.get("favorite_next"), default=path if path.startswith("/") else URL)
    try:
        favorites.add_page(request.user, path=path, title=title)
    except favorites.FavoritesError as error:
        flash(request, str(error), error=True)
    else:
        flash(request, "Страница добавлена в избранное.")
    return HttpResponseRedirect(redirect_to)


@login_required
@require_POST
def add_object(request):
    raw_id = request.POST.get("object_id", "")
    target_key = request.POST.get("target_key", "")
    redirect_to = safe_next(request, request.POST.get("next"), default=URL)
    try:
        object_id = int(raw_id)
    except (TypeError, ValueError):
        flash(request, "Объект не распознан.", error=True)
        return HttpResponseRedirect(redirect_to)
    try:
        favorites.add_object(request.user, target_key=target_key, object_id=object_id)
    except favorites.FavoritesError as error:
        flash(request, str(error), error=True)
    else:
        flash(request, "Объект добавлен в избранное.")
    return HttpResponseRedirect(redirect_to)


@login_required
@require_POST
def remove(request, favorite_id: int):
    redirect_to = safe_next(request, request.POST.get("next"), default=URL)
    if favorites.remove(request.user, favorite_id):
        flash(request, "Запись убрана из избранного.")
    else:
        flash(request, "Такой записи нет.", error=True)
    return HttpResponseRedirect(redirect_to)


@login_required
@require_POST
def clear(request):
    count = favorites.clear(request.user)
    flash(request, "Избранное очищено." if count else "Избранное уже пусто.")
    return HttpResponseRedirect(URL)
