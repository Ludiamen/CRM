"""Страница и выгрузка отчёта по эффективности (срез 020; FR-969…976, NFR-765, NFR-766)."""
from django.http import HttpResponse, HttpResponseBadRequest
from django.views.decorators.http import require_GET

from apps.core.services import permissions
from apps.core.views.common import render_page
from apps.core.widgets import moscow_today
from apps.tasks.services import reports


def _error(exc):
    body = f'<div role="alert" data-code="{exc.code}">{exc.message}</div>'
    return HttpResponseBadRequest(body)


def _minutes(value):
    if value is None:
        return None
    hours, minutes = divmod(value, 60)
    return f"{hours} ч {minutes} мин" if hours else f"{minutes} мин"


@require_GET
@permissions.require_permission("tasks.use")
def report_page(request):
    try:
        data = reports.build(request.user, request.GET)
    except reports.ReportError as exc:
        return _error(exc)
    for row in data["rows"]:
        row["avg_text"] = _minutes(row["avg_minutes"])
    period = data["period"]
    return render_page(request, "tasks/reports/page.html", {
        **data, "params": request.GET, "date_value": period.display,
        "picker_month": period.date_from.strftime("%Y-%m"),
        "periods": (("day", "День"), ("week", "Неделя"), ("month", "Месяц"),
                    ("year", "Год"), ("custom", "Произвольный")),
    })


@require_GET
@permissions.require_permission("tasks.use")
def report_export(request):
    try:
        period = reports.period_from_params(request.GET)
        content = reports.export(request.user, request.GET)
    except reports.ReportError as exc:
        return _error(exc)
    response = HttpResponse(content, content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{reports.filename(period)}"'
    return response
