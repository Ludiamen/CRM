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

    from ..models import EventParticipant
    from ..services import access, participants
    from ..services.errors import CalendarError

    if request.method != "POST":
        raise Http404
    row = get_object_or_404(EventParticipant.objects.select_related("event", "event__calendar"), pk=pk)
    if row.user_id != request.user.pk or not access.can_answer(request.user, row.event):
        raise PermissionDenied
    try:
        participants.answer(request.user, row.event, request.POST.get("status", ""),
                            request.POST.get("comment", ""))
    except CalendarError as error:
        flash(request, error.message, error=True)
        return redirect("calendar:event", pk=row.event_id)
    flash(request, "Ответ сохранён.")
    target = request.POST.get("next") or ""
    if target.startswith("/meetings/"):
        return redirect(target)
    return redirect("calendar:event", pk=row.event_id)
