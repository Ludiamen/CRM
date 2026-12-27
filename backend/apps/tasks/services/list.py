"""Список задач: видимость, пресеты, фильтры, сортировки, страницы (срез 009, T-9204; FR-685, FR-686, NFR-712).

Один запрос с видимостью (автор, участник, управляемые узлы автора и исполнителя на момент просмотра) и
`deleted_at IS NULL`; ключи фильтров и сортировок — из белого списка, значения уходят параметрами. «Просрочены» —
календарная дата по Москве и статус не «Готово» (правило списка, отличное от момента уведомления).
"""
import datetime

from django.db.models import BooleanField, Case, Count, F, IntegerField, OuterRef, Q, Subquery, Sum, Value, When
from django.db.models.functions import Coalesce

from apps.core.models import UserKind
from apps.core.widgets import moscow_today
from apps.org.services import structure
from apps.tasks.models import Task, TimeEntry
from apps.tasks.services import access, categories

PRESETS = ("mine", "authored", "subordinate", "work", "overdue", "groups")
DEADLINE_FILTERS = ("today", "week", "overdue", "none")
SORTS = ("deadline", "updated")
PER_PAGE = (20, 50)


def _visible(viewer) -> Q:
    """Условие видимости задач зрителем (без удалённых — отдельно)."""
    if getattr(viewer, "kind", None) == UserKind.GUEST:
        return Q(collab__members__user=viewer, collab__deleted_at__isnull=True)
    managed = structure.subtree_member_ids(access.managed_units(viewer))
    condition = Q(author=viewer) | Q(assignee=viewer) | Q(members__user=viewer)
    condition |= Q(collab__members__user=viewer, collab__deleted_at__isnull=True)
    if managed:
        ids = sorted(managed)
        condition |= Q(author_id__in=ids) | Q(assignee_id__in=ids)
    from apps.core.services import permissions as core_permissions
    from apps.groups.models import GroupMember

    if GroupMember.objects.filter(user=viewer).exists():
        if (core_permissions.has_permission(viewer, "groups.use")
                and core_permissions.has_permission(viewer, "tasks.use")):
            condition |= Q(group__members__user=viewer, group__deleted_at__isnull=True)
    return condition


def _base(viewer):
    return (Task.objects.filter(_visible(viewer))
            .filter(Q(collab__isnull=True) | Q(collab__deleted_at__isnull=True))
            .filter(deleted_at__isnull=True).distinct())


def _deadline_condition(value: str) -> Q | None:
    today = moscow_today()
    if value == "today":
        return Q(deadline=today)
    if value == "week":
        return Q(deadline__gt=today, deadline__lte=today + datetime.timedelta(days=7))
    if value == "overdue":
        return Q(deadline__lt=today) & ~Q(status=Task.Status.DONE)
    if value == "none":
        return Q(deadline__isnull=True)
    return None


def _with_time(query):
    """Факт задачи подзапросом (без JOIN с участниками) и пакетная подсветка превышения."""
    total = (TimeEntry.objects.filter(task=OuterRef("pk"), ended_at__isnull=False)
             .order_by().values("task").annotate(total=Sum("minutes")).values("total"))
    visible = Case(When(tracking_enabled=False, then=Value(0)),
                   default=Coalesce(Subquery(total, output_field=IntegerField()), Value(0)),
                   output_field=IntegerField())
    query = query.annotate(time_minutes=visible)
    overrun = Case(
        When(Q(tracking_enabled=True) & Q(planned_minutes__gt=0) & Q(time_minutes__gt=F("planned_minutes")),
             then=Value(True)),
        default=Value(False), output_field=BooleanField())
    return query.annotate(time_overrun=overrun)


def _filtered(viewer, preset: str, filters: dict, *, ignore_category: bool = False):
    if preset not in PRESETS:
        preset = "mine"
    query = _base(viewer)
    if preset == "mine":
        query = query.filter(assignee=viewer)
    elif preset == "authored":
        query = query.filter(author=viewer)
    elif preset == "subordinate":
        managed = structure.subtree_member_ids(access.managed_units(viewer)) - {viewer.pk}
        query = query.filter(assignee_id__in=sorted(managed))
    elif preset == "work":
        query = query.filter(status=Task.Status.IN_PROGRESS)
    elif preset == "groups":
        query = query.filter(group__members__user=viewer, group__deleted_at__isnull=True)
    else:  # overdue
        query = query.filter(deadline__lt=moscow_today()).exclude(status=Task.Status.DONE)

    status = filters.get("status")
    if status in Task.Status.values:
        query = query.filter(status=status)
    deadline_filter = filters.get("deadline")
    if deadline_filter in DEADLINE_FILTERS:
        query = query.filter(_deadline_condition(deadline_filter))
    assignee = filters.get("assignee")
    if assignee not in (None, ""):
        try:
            query = query.filter(assignee_id=int(assignee))
        except (TypeError, ValueError):
            pass
    group_id = filters.get("group")
    if group_id not in (None, ""):
        try:
            query = query.filter(group_id=int(group_id))
        except (TypeError, ValueError):
            pass
    if not ignore_category:
        category = filters.get("category")
        if category == "none":
            query = query.filter(category__isnull=True)
        elif category not in (None, ""):
            found = categories.resolve(category)
            if found is not None:
                query = query.filter(category=found)
    return query


def category_counts(viewer, *, preset="mine", filters=None) -> dict:
    """Счётчики по категориям (и «Без категории» / «Все») с учётом прав и остальных фильтров."""
    filters = dict(filters or {})
    query = _filtered(viewer, preset, filters, ignore_category=True)
    by_id = {row["category_id"]: row["total"]
             for row in query.values("category_id").annotate(total=Count("id", distinct=True))}
    all_count = query.count()
    result = {"all": all_count, "none": by_id.get(None, 0)}
    for category in categories.ordered_categories():
        result[category.key or str(category.pk)] = by_id.get(category.pk, 0)
    return result


def rows(viewer, *, preset="mine", filters=None, sort="", page=1, per_page=20) -> dict:
    """Страница списка: `rows`, `total`, `pages`, `page`, `per_page`, `category_counts`."""
    filters = dict(filters or {})
    if preset not in PRESETS:
        preset = "mine"
    try:
        per_page = int(per_page)
    except (TypeError, ValueError):
        per_page = 20
    if per_page not in PER_PAGE:
        per_page = 20
    try:
        page = max(1, int(page))
    except (TypeError, ValueError):
        page = 1

    query = _filtered(viewer, preset, filters)
    if sort == "updated":
        query = query.order_by("-updated_at", "-pk")
    else:  # по умолчанию и sort=deadline
        query = query.order_by(F("deadline").asc(nulls_last=True), "-updated_at", "-pk")

    total = query.count()
    pages = max(1, (total + per_page - 1) // per_page)
    page = min(page, pages)
    offset = (page - 1) * per_page
    query = _with_time(query).select_related("assignee", "category")
    return {"rows": list(query[offset:offset + per_page]), "total": total, "pages": pages, "page": page,
            "per_page": per_page,
            "category_counts": category_counts(viewer, preset=preset, filters=filters)}
