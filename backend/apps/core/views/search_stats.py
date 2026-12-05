"""Отчёт обезличенной статистики поиска `/settings/search-stats/` (PLAN-027, FR-1100/FR-1101)."""
import csv
import datetime
import io

from django.http import HttpResponse
from django.views.decorators.http import require_GET

from apps.core.services import search_stats
from apps.core.services.permissions import require_permission

from .common import render_page

URL = "/settings/search-stats/"
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def _date(value: str):
    try:
        return datetime.date.fromisoformat((value or "").strip())
    except ValueError:
        return None


def _cell(value) -> str:
    """Текстовая ячейка CSV с защитой от формул апострофом."""
    text = "" if value is None else str(value)
    return f"'{text}" if text.startswith(FORMULA_START) else text


def _rows(request):
    return search_stats.report(since=_date(request.GET.get("since", "")), until=_date(request.GET.get("until", "")),
                               zero_only=request.GET.get("zero") == "1",
                               order=request.GET.get("sort", "count"))


@require_permission("settings.portal")
@require_GET
def page(request):
    rows = _rows(request)
    if request.GET.get("format") == "csv":
        output = io.StringIO()
        writer = csv.writer(output, delimiter=";", lineterminator="\r\n")
        writer.writerow(["Фраза", "Поисков", "Без результата", "Первое появление", "Последнее появление"])
        for row in rows:
            writer.writerow([_cell(row.phrase), row.count, row.zero_count,
                             row.first_seen.strftime("%d.%m.%Y %H:%M"), row.last_seen.strftime("%d.%m.%Y %H:%M")])
        response = HttpResponse("\ufeff" + output.getvalue(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="search-stats.csv"'
        return response
    return render_page(request, "settings/search_stats.html", {
        "rows": rows, "since": request.GET.get("since", ""), "until": request.GET.get("until", ""),
        "zero": request.GET.get("zero") == "1", "sort": request.GET.get("sort", "count")})
