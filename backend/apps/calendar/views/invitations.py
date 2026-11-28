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
