"""Страница «Встречи» — заготовка этапа 1 (PLAN-016, T-16001)."""
from django.contrib.auth.decorators import login_required

from apps.core.views.common import render_page


@login_required
def index(request):
    return render_page(request, "calendar/grid/page.html", {"nav_active": "calendar"})
