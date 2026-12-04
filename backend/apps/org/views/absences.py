"""Страницы «Отсутствия» (SPEC-025, этап 4)."""
import csv
import io

from django.http import Http404, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core.services import permissions
from apps.core.services.permissions import require_permission
from apps.core.views.common import flash, render_page
from apps.org.models import Absence, AbsenceSettings, AbsenceType
from apps.org.services import absence_visibility, absences as absence_service, approvers
from apps.org.services.errors import OrgError


def _visible_or_404(request, pk):
    ids = absence_visibility.visible_ids(request.user)
    if pk not in ids:
        raise Http404
    return get_object_or_404(Absence.objects.select_related("user", "type", "author", "approver"), pk=pk)


@require_permission("staff.view")
@require_GET
def index(request):
    rows = list(absence_visibility.visible(request.user).order_by("-start_date", "pk")[:500])
    types = list(AbsenceType.objects.filter(active=True).order_by("order"))
    return render_page(request, "org/absences/index.html", {"rows": rows, "types": types,
                                                           "can_manage": permissions.has_permission(request.user, "org.manage")})


@require_permission("staff.view")
@require_GET
def card(request, pk):
    row = _visible_or_404(request, pk)
    can_decide = approvers.can_decide(request.user, row)
    return render_page(request, "org/absences/card.html", {"row": row, "can_decide": can_decide})


@require_permission("staff.view")
@require_http_methods(["GET", "POST"])
def new(request):
    if request.method == "GET":
        return render_page(request, "org/absences/form.html", {
            "types": AbsenceType.objects.filter(active=True, system=False).order_by("order"),
            "employees": _employees(request.user),
        })
    data = request.POST
    try:
        target = _target(request.user, data.get("user"))
        row = absence_service.create(
            request.user, user=target, type_code=data.get("type"),
            start_date=_date(data.get("start_date")), end_date=_date(data.get("end_date")),
            reason=data.get("reason", ""), ip=request.client_ip)
    except (OrgError, ValueError) as error:
        flash(request, str(error), error=True)
        return render_page(request, "org/absences/form.html", {
            "types": AbsenceType.objects.filter(active=True, system=False).order_by("order"),
            "employees": _employees(request.user), "data": data}, status=400)
    return HttpResponseRedirect(f"/absences/{row.pk}/")


@require_permission("staff.view")
@require_http_methods(["GET", "POST"])
def edit(request, pk):
    row = _visible_or_404(request, pk)
    if request.method == "GET":
        return render_page(request, "org/absences/form.html", {
            "row": row, "types": AbsenceType.objects.filter(active=True, system=False).order_by("order"),
            "employees": _employees(request.user)})
    try:
        absence_service.update(
            request.user, row, version=int(request.POST.get("version", 0)),
            type_code=request.POST.get("type"), start_date=_date(request.POST.get("start_date")),
            end_date=_date(request.POST.get("end_date")), reason=request.POST.get("reason", ""),
            ip=request.client_ip)
    except (OrgError, ValueError) as error:
        flash(request, str(error), error=True)
        return HttpResponseRedirect(f"/absences/{pk}/edit/")
    return HttpResponseRedirect(f"/absences/{pk}/")


@require_permission("staff.view")
@require_POST
def cancel(request, pk):
    row = _visible_or_404(request, pk)
    try:
        absence_service.cancel(request.user, row, version=int(request.POST.get("version", 0)), ip=request.client_ip)
    except (OrgError, ValueError) as error:
        flash(request, str(error), error=True)
    return HttpResponseRedirect(f"/absences/{pk}/")


@require_permission("staff.view")
@require_POST
def decide(request, pk):
    row = _visible_or_404(request, pk)
    try:
        absence_service.decide(request.user, row, version=int(request.POST.get("version", 0)),
                               approve=request.POST.get("decision") == "approve",
                               comment=request.POST.get("comment", ""), ip=request.client_ip)
    except (OrgError, ValueError) as error:
        flash(request, str(error), error=True)
    return HttpResponseRedirect(f"/absences/{pk}/")


@require_permission("org.manage")
@require_http_methods(["GET", "POST"])
def settings(request):
    settings_row = AbsenceSettings.objects.get(pk=1)
    if request.method == "POST":
        try:
            reason = int(request.POST.get("reason_months", 0))
            history = int(request.POST.get("history_months", 0))
            if not 1 <= reason <= 120 or not 12 <= history <= 120:
                raise ValueError
            settings_row.reason_retention_months = reason
            settings_row.history_retention_months = history
            settings_row.save(update_fields=["reason_retention_months", "history_retention_months"])
            flash(request, "Настройки сохранены.")
        except ValueError:
            flash(request, "Проверьте сроки хранения.", error=True)
    return render_page(request, "org/absences/settings.html", {
        "settings": settings_row, "types": AbsenceType.objects.order_by("order")})


@require_permission("staff.view")
@require_GET
def export_csv(request):
    rows = absence_visibility.visible(request.user).order_by("start_date", "pk")
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow(["Сотрудник", "Тип", "Начало", "Окончание", "Состояние"])
    for row in rows:
        writer.writerow([_safe(row.user.full_name), _safe(row.type.title), row.start_date.isoformat(),
                         row.end_date.isoformat(), row.get_state_display()])
    return HttpResponse(buffer.getvalue(), content_type="text/csv; charset=utf-8")


def _safe(value):
    text = str(value)
    return "'" + text if text.startswith(("=", "+", "-", "@")) else text


def _date(value):
    from apps.core.widgets import parse_date

    parsed = parse_date((value or "").strip())
    if parsed is None:
        raise ValueError("Укажите дату как ДД.ММ.ГГГГ.")
    return parsed


def _employees(actor):
    from django.contrib.auth import get_user_model

    User = get_user_model()
    if permissions.has_permission(actor, "org.manage"):
        return User.objects.filter(state__in=("active", "blocked")).order_by("full_name")
    return User.objects.filter(pk=actor.pk)


def _target(actor, value):
    from django.contrib.auth import get_user_model

    if value:
        return get_object_or_404(get_user_model().objects, pk=value)
    return actor
