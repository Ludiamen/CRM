"""Переговорные: список, карточка, управление (PLAN-041, T-41004; CAP-55)."""
from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from apps.core.views.common import flash, render_page

from ..forms import RoomForm
from ..models import Room
from ..services import rooms
from ..services.errors import CalendarError


def _room_or_404(pk):
    room = Room.objects.filter(pk=pk).first()
    if room is None:
        raise Http404
    return room


@login_required
def index(request):
    return render_page(request, "calendar/rooms/list.html", {
        "rooms": rooms.visible_rooms(), "can_manage": rooms.can_manage(request.user),
        "nav_active": "meetings"})


@login_required
def card(request, pk: int):
    room = _room_or_404(pk)
    now = timezone.now()
    rows = rooms.schedule(request.user, room, now, now + timedelta(days=7))
    return render_page(request, "calendar/rooms/card.html", {
        "room": room, "rows": rows, "can_manage": rooms.can_manage(request.user),
        "nav_active": "meetings"})


@login_required
@require_http_methods(["GET", "POST"])
def room_new(request):
    if not rooms.can_manage(request.user):
        raise PermissionDenied
    form = RoomForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            rooms.create(request.user, **form.cleaned_data)
        except CalendarError as error:
            form.add_error(None, error.message)
        else:
            flash(request, "Переговорная создана")
            return HttpResponseRedirect("/meetings/rooms/")
    return render_page(request, "calendar/rooms/form.html", {"form": form, "nav_active": "meetings"})


@login_required
@require_http_methods(["GET", "POST"])
def room_edit(request, pk: int):
    if not rooms.can_manage(request.user):
        raise PermissionDenied
    room = _room_or_404(pk)
    form = RoomForm(request.POST or None, initial={
        "name": room.name, "capacity": room.capacity, "place": room.place, "equipment": room.equipment})
    if request.method == "POST" and form.is_valid():
        try:
            rooms.update(request.user, room, **form.cleaned_data)
        except CalendarError as error:
            form.add_error(None, error.message)
        else:
            flash(request, "Переговорная сохранена")
            return HttpResponseRedirect("/meetings/rooms/")
    return render_page(request, "calendar/rooms/form.html", {"form": form, "room": room, "nav_active": "meetings"})


@login_required
@require_POST
def room_archive(request, pk: int):
    if not rooms.can_manage(request.user):
        raise PermissionDenied
    room = _room_or_404(pk)
    rooms.archive(request.user, room, archived=not room.archived)
    flash(request, "Переговорная в архиве" if room.archived else "Переговорная возвращена")
    return HttpResponseRedirect("/meetings/rooms/")
