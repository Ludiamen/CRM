"""Список приглашений сотрудника (PLAN-016, T-16019)."""
from django.contrib.auth.decorators import login_required

from apps.core.views.common import render_page

from ..models import EventParticipant


@login_required
def invitations(request):
    rows = (EventParticipant.objects.filter(user=request.user, event__state="active")
            .exclude(status=EventParticipant.Status.ORGANIZER)
            .select_related("event", "event__organizer", "event__calendar")
            .order_by("event__start_at", "pk"))
    return render_page(request, "calendar/invitations/page.html", {
        "rows": rows, "nav_active": "calendar"})


@login_required
def answer(request, pk):
    from django.core.exceptions import PermissionDenied
    from django.http import Http404
    from django.shortcuts import get_object_or_404, redirect

    from apps.core.views.common import flash

    from ..models import Event
    from ..services import access, participants
    from ..services.errors import CalendarError

    if request.method != "POST":
        raise Http404
    event = get_object_or_404(Event.objects.select_related("calendar"), pk=pk)
    if not access.can_answer(request.user, event):
        raise PermissionDenied
    try:
        participants.answer(request.user, event, request.POST.get("status", ""),
                            request.POST.get("comment", ""))
    except CalendarError as error:
        flash(request, error.message, error=True)
        return redirect("calendar:event", pk=event.pk)
    flash(request, "Ответ сохранён.")
    target = request.POST.get("next") or ""
    if target.startswith("/meetings/"):
        return redirect(target)
    return redirect("calendar:event", pk=event.pk)
