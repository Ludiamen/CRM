"""Страница Ганта месяца только для чтения (SPEC-023, этап 4)."""
from datetime import date
from urllib.parse import urlencode

from django.http import HttpResponseBadRequest
from django.views.decorators.http import require_GET

from apps.core.services import permissions
from apps.core.views.common import render_page
from apps.tasks.services import gantt, list as task_list


def _month_key(value):
    return f"{value.year:04d}-{value.month:02d}"


def _neighbor(start, delta):
    offset = (start.year - 1) * 12 + start.month - 1 + delta
    if not 0 <= offset < 9999 * 12:
        return None
    return date(offset // 12 + 1, offset % 12 + 1, 1)


@require_GET
@permissions.require_permission("tasks.use")
def gantt_page(request):
    try:
        start, _ = gantt.month_bounds(request.GET.get("month"))
        filters = {field: gantt.filter_id(request.GET.get(field)) for field in ("group", "assignee")}
    except ValueError:
        return HttpResponseBadRequest("Некорректный месяц или фильтр")
    data = gantt.rows(request.user, _month_key(start), **filters)
    # Варианты фильтров тоже основаны на видимых задачах, не на общем справочнике.
    # Одна выборка, только нужные поля; заголовки задач здесь не нужны.
    choices = (task_list._base(request.user).order_by().values_list(
        "group_id", "group__title", "group__deleted_at", "assignee_id", "assignee__full_name"))
    groups, people = {}, {}
    for group_id, title, deleted_at, assignee_id, name in choices:
        if group_id is not None and deleted_at is None:
            groups[group_id] = title
        people[assignee_id] = name
    navigation = {}
    for direction, delta in (("prev", -1), ("next", 1)):
        neighbor = _neighbor(start, delta)
        navigation[direction] = (
            "?" + urlencode({"month": _month_key(neighbor),
                             **{key: value for key, value in filters.items() if value is not None}})
            if neighbor is not None else None)
    return render_page(request, "tasks/gantt.html", {
        "month": _month_key(start), "data": data, "chart": gantt.layout(data, data["links"]),
        "filters": filters, "navigation": navigation,
        "groups": sorted(groups.items(), key=lambda item: (item[1], item[0])),
        "people": sorted(people.items(), key=lambda item: (item[1], item[0])),
    })
