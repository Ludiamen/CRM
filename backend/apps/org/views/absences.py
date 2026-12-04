"""Страницы «Отсутствия» (SPEC-025, этап 4)."""
import csv
import io

from django.http import Http404, HttpResponse, HttpResponseRedirect
from django.utils import timezone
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
    import datetime

    from apps.core.widgets import PortalDateInput, parse_date
    from apps.org.models import Membership, Unit

    period = request.GET.get("period", "month")
    anchor = parse_date(request.GET.get("date", "")) or timezone.localdate()
    if period == "day":
        start_date = end_date = anchor
    elif period == "week":
        start_date = anchor - datetime.timedelta(days=anchor.weekday())
        end_date = start_date + datetime.timedelta(days=6)
    else:
        start_date = anchor.replace(day=1)
        next_month = (start_date + datetime.timedelta(days=32)).replace(day=1)
        end_date = next_month - datetime.timedelta(days=1)
    query = absence_visibility.visible(request.user).filter(start_date__lte=end_date, end_date__gte=start_date)
    type_code = request.GET.get("type", "")
    if type_code:
        query = query.filter(type__code=type_code)
    state = request.GET.get("state", "")
    if state:
        query = query.filter(state=state)
    unit_id = request.GET.get("unit", "")
    if unit_id:
        try:
            query = query.filter(user__memberships__unit_id=int(unit_id)).distinct()
        except ValueError:
            query = query.none()
    if request.GET.get("only_absent") == "1":
        query = query.filter(state=Absence.State.APPROVED)
    try:
        page = max(int(request.GET.get("page", "1") or 1), 1)
    except ValueError:
        page = 1
    total = query.count()
    rows = list(query.order_by("start_date", "pk")[(page - 1) * 200:page * 200])
    from urllib.parse import urlencode

    params = {key: request.GET.get(key, "") for key in ("period", "date", "type", "state", "unit", "only_absent")}
    return render_page(request, "org/absences/index.html", {
        "query_suffix": urlencode({key: value for key, value in params.items() if value}),
        "rows": rows, "types": AbsenceType.objects.filter(active=True).order_by("order"),
        "units": Unit.objects.order_by("path"), "period": period, "anchor": anchor,
        "date_field": PortalDateInput().render("date", anchor, attrs={"id": "id_absence_date"}),
        "page": page, "total": total, "has_next": page * 200 < total,
        "filters": {"type": type_code, "state": state, "unit": unit_id,
                    "only_absent": request.GET.get("only_absent") == "1"},
        "can_manage": permissions.has_permission(request.user, "org.manage")})


@require_permission("staff.view")
@require_GET
def card(request, pk):
    row = _visible_or_404(request, pk)
    can_decide = row.state == Absence.State.PENDING and approvers.can_decide(request.user, row)
    return render_page(request, "org/absences/card.html", {
        "row": row, "can_decide": can_decide,
        "can_edit": absence_service.can_edit(request.user, row),
        "can_cancel": absence_service.can_cancel(request.user, row)})


@require_permission("staff.view")
@require_http_methods(["GET", "POST"])
def new(request):
    if request.method == "GET":
        from apps.core.widgets import PortalDateInput
        return render_page(request, "org/absences/form.html", {
            "types": AbsenceType.objects.filter(active=True, system=False).order_by("order"),
            "employees": _employees(request.user),
            "start_field": PortalDateInput().render("start_date", "", attrs={"id": "id_start_date"}),
            "end_field": PortalDateInput().render("end_date", "", attrs={"id": "id_end_date"}),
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
        from apps.core.widgets import PortalDateInput
        return render_page(request, "org/absences/form.html", {
            "types": AbsenceType.objects.filter(active=True, system=False).order_by("order"),
            "employees": _employees(request.user), "data": data,
            "start_field": PortalDateInput().render("start_date", data.get("start_date", ""),
                                                    attrs={"id": "id_start_date"}),
            "end_field": PortalDateInput().render("end_date", data.get("end_date", ""),
                                                  attrs={"id": "id_end_date"})}, status=400)
    return HttpResponseRedirect(f"/absences/{row.pk}/")


@require_permission("staff.view")
@require_http_methods(["GET", "POST"])
def edit(request, pk):
    row = _visible_or_404(request, pk)
    if not absence_service.can_edit(request.user, row):
        raise Http404
    if request.method == "GET":
        from apps.core.widgets import PortalDateInput
        return render_page(request, "org/absences/form.html", {
            "row": row, "types": AbsenceType.objects.filter(active=True, system=False).order_by("order"),
            "employees": _employees(request.user),
            "start_field": PortalDateInput().render("start_date", row.start_date, attrs={"id": "id_start_date"}),
            "end_field": PortalDateInput().render("end_date", row.end_date, attrs={"id": "id_end_date"})})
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
            action = request.POST.get("action", "retention")
            if action == "add":
                from django.utils.text import slugify

                title = (request.POST.get("title") or "").strip()
                code = slugify(request.POST.get("code") or title).replace("-", "_")[:32]
                if not title or not code or AbsenceType.objects.filter(code=code).exists():
                    raise ValueError
                AbsenceType.objects.create(code=code, title=title[:64], order=90,
                                           requires_approval=request.POST.get("requires_approval") == "on")
            elif action in ("rename", "toggle", "delete"):
                item = get_object_or_404(AbsenceType, pk=request.POST.get("type_id"))
                if item.system:
                    raise ValueError
                if action == "rename":
                    item.title = (request.POST.get("title") or "").strip()[:64]
                    if not item.title:
                        raise ValueError
                    item.save(update_fields=["title"])
                elif action == "toggle":
                    item.active = not item.active
                    item.save(update_fields=["active"])
                elif item.absences.exists():
                    raise ValueError
                else:
                    item.delete()
            else:
                reason = int(request.POST.get("reason_months", 0))
                history = int(request.POST.get("history_months", 0))
                if not 1 <= reason <= 120 or not 12 <= history <= 120:
                    raise ValueError
                settings_row.reason_retention_months = reason
                settings_row.history_retention_months = history
                settings_row.updated_by = request.user
                settings_row.updated_at = timezone.now()
                settings_row.save(update_fields=["reason_retention_months", "history_retention_months",
                                                 "updated_by", "updated_at"])
            flash(request, "Настройки сохранены.")
        except ValueError:
            flash(request, "Проверьте данные: код/название, тип, сроки хранения.", error=True)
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

    from apps.org.models import Membership
    from apps.org.services import structure

    User = get_user_model()
    if permissions.has_permission(actor, "org.manage"):
        return User.objects.filter(state__in=("active", "blocked")).order_by("full_name")
    managed = {unit.id for unit in structure.units_of(actor)} & set(structure.managed_units(actor))
    ids = {actor.pk}
    ids.update(Membership.objects.filter(unit_id__in=managed).values_list("user_id", flat=True))
    return User.objects.filter(pk__in=ids, state__in=("active", "blocked")).order_by("full_name")


def _target(actor, value):
    from django.contrib.auth import get_user_model

    if value:
        return get_object_or_404(get_user_model().objects, pk=value)
    return actor
