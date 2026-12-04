"""Страницы «Рабочие отчёты» (SPEC-026, этап 4)."""
from datetime import timedelta

from django.http import Http404, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core.services import permissions
from apps.core.services.permissions import require_permission
from apps.core.views.common import flash, render_page
from apps.org.models import WorkReport
from apps.org.services import reports
from apps.org.services.errors import OrgError


def _week(value):
    from apps.core.widgets import parse_date

    day = parse_date((value or "").strip()) or reports.last_completed_week()
    return day - timedelta(days=day.weekday())


def _visible_or_404(request, pk):
    row = get_object_or_404(WorkReport.objects.select_related("author", "confirmer"), pk=pk)
    if not reports.can_view(request.user, row):
        raise Http404
    return row


def _can_reopen(actor, row):
    return row.state == WorkReport.State.CONFIRMED and (
        row.confirmer_id == actor.pk or permissions.has_permission(actor, "org.manage"))


def _allowed_weeks(limit=26):
    start = reports.last_completed_week()
    return [start - timedelta(days=7 * index) for index in range(limit)]


@require_permission("staff.view")
@require_GET
def index(request):
    week = _week(request.GET.get("week"))
    state = request.GET.get("state", "")
    only_mine = request.GET.get("mine") == "1"
    rows = reports.visible_reports(request.user).filter(week_start=week)
    if state:
        rows = rows.filter(state=state)
    if only_mine:
        rows = rows.filter(author_id__in=reports.subordinate_ids(request.user))
    rows = rows.order_by("author__full_name", "pk")
    missing = reports.missing_for_week(request.user) if week == reports.last_completed_week() else []
    from apps.core.widgets import PortalDateInput

    return render_page(request, "org/reports/index.html", {
        "rows": rows, "week": week, "state": state, "only_mine": only_mine,
        "missing": missing, "is_latest": week == reports.last_completed_week(),
        "week_field": PortalDateInput().render("week", week, attrs={"id": "id_report_week"}),
        "can_manage": permissions.has_permission(request.user, "org.manage"),
    })


@require_permission("staff.view")
@require_http_methods(["GET", "POST"])
def new(request):
    from apps.core.widgets import PortalDateInput

    week = _week(request.GET.get("week") or request.POST.get("week"))
    if request.method == "GET":
        return render_page(request, "org/reports/form.html", {
            "week": week, "weeks": _allowed_weeks(),
            "week_field": PortalDateInput().render("week", week, attrs={"id": "id_report_week"}),
        })
    try:
        row = reports.create(request.user, week_start=week, text=request.POST.get("text", ""),
                             plans=request.POST.get("plans", ""), version=0)
    except (OrgError, ValueError) as error:
        flash(request, str(error), error=True)
        return render_page(request, "org/reports/form.html", {
            "week": week, "weeks": _allowed_weeks(), "data": request.POST,
            "week_field": PortalDateInput().render("week", request.POST.get("week", week),
                                                   attrs={"id": "id_report_week"}),
        }, status=400)
    return HttpResponseRedirect(reverse("report", args=[row.pk]))


@require_permission("staff.view")
@require_GET
def card(request, pk):
    row = _visible_or_404(request, pk)
    return render_page(request, "org/reports/card.html", {
        "row": row,
        "can_edit": row.author_id == request.user.pk and row.state == WorkReport.State.SUBMITTED
                    and row.text_cleared_at is None,
        "can_confirm": reports.can_confirm(request.user, row),
        "can_reopen": _can_reopen(request.user, row),
    })


@require_permission("staff.view")
@require_http_methods(["GET", "POST"])
def edit(request, pk):
    row = _visible_or_404(request, pk)
    if row.author_id != request.user.pk:
        raise Http404
    if request.method == "GET":
        from apps.core.widgets import PortalDateInput
        return render_page(request, "org/reports/form.html", {
            "row": row, "week": row.week_start,
            "week_field": PortalDateInput().render("week", row.week_start, attrs={"id": "id_report_week"}),
        })
    try:
        reports.update(row, actor=request.user, version=int(request.POST.get("version", 0)),
                       text=request.POST.get("text", ""), plans=request.POST.get("plans", ""))
    except (OrgError, ValueError) as error:
        flash(request, str(error), error=True)
        return HttpResponseRedirect(reverse("report-edit", args=[pk]))
    return HttpResponseRedirect(reverse("report", args=[pk]))


@require_permission("staff.view")
@require_POST
def confirm(request, pk):
    row = _visible_or_404(request, pk)
    try:
        reports.confirm(row, actor=request.user, version=int(request.POST.get("version", 0)),
                        rating=request.POST.get("rating", "none"), comment=request.POST.get("comment", ""))
    except (OrgError, ValueError) as error:
        flash(request, str(error), error=True)
    return HttpResponseRedirect(reverse("report", args=[pk]))


@require_permission("staff.view")
@require_POST
def reopen(request, pk):
    row = _visible_or_404(request, pk)
    try:
        reports.reopen(row, actor=request.user, version=int(request.POST.get("version", 0)))
    except (OrgError, ValueError) as error:
        flash(request, str(error), error=True)
    return HttpResponseRedirect(reverse("report", args=[pk]))


@require_permission("org.manage")
@require_http_methods(["GET", "POST"])
def settings(request):
    if request.method == "POST":
        try:
            reports.save_settings(request.user,
                                  text_retention_months=int(request.POST.get("text_months", 0)),
                                  history_retention_months=int(request.POST.get("history_months", 0)))
            flash(request, "Настройки сохранены.")
        except (OrgError, ValueError) as error:
            flash(request, str(error), error=True)
    return render_page(request, "org/reports/settings.html", {"settings": reports.settings_row()})