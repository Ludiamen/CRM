"""Страницы раздела «Задачи» (срез 009, T-9203…T-9209; CONTRACT-009, 6.2, 6.3).

Список с пресетами и фильтрами, карточка, форма создания и четыре доски. Права — `tasks.use`; видимость задачи
проверяет `services.access` (чужая и удалённая — 404).
"""
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods

from apps.core.services import permissions
from apps.core.views.common import is_fragment, render_page
from apps.core.models import User, UserKind
from apps.core.widgets import moscow_today
from apps.tasks.models import Task, TaskCategory
from apps.tasks.services import access, boards, categories, list as task_list, plan
from apps.tasks.services import card, links
from apps.tasks.services import reminders, tasks as task_service

PRESETS = (("mine", "Мои"), ("authored", "Поставленные мной"), ("subordinate", "Задачи подчинённых"),
           ("work", "В работе"), ("overdue", "Просрочены"), ("groups", "Мои группы"))
FILTERS = {"status": "", "deadline": "", "assignee": "", "category": "", "group": ""}


def _filters(request) -> dict:
    result = dict(FILTERS)
    for key in result:
        value = request.GET.get(key, "").strip()
        if value:
            result[key] = value
    if request.GET.get("q", "").strip():
        result["q"] = request.GET["q"].strip()
    return result


def _task_or_404(viewer, task_id) -> Task:
    task = Task.objects.filter(pk=task_id).first()
    if task is None or not access.visible(viewer, task):
        raise Http404
    return task


def _workgroups(user):
    from apps.groups.services import access as group_access

    return (group_access.visible_groups(user).filter(members__user=user, archived_at__isnull=True)
            .distinct().order_by("title", "pk"))


@require_GET
@permissions.require_permission("tasks.use")
def list_page(request):
    data = task_list.rows(request.user, preset=request.GET.get("preset", "mine"), filters=_filters(request),
                          sort=request.GET.get("sort", ""), page=request.GET.get("page", 1),
                          per_page=request.GET.get("per_page", 20))
    card = None
    card_id = request.GET.get("card", "")
    if card_id.isdigit():
        card = Task.objects.filter(pk=int(card_id)).first()
        if card is not None and not access.visible(request.user, card):
            card = None
    selected = card_context(request, card) if card else {}
    category_rows = categories.ordered_categories()
    counts = data.get("category_counts", {})
    category_options = [{"value": categories.value_of(row), "title": row.title,
                         "count": counts.get(categories.value_of(row), 0)} for row in category_rows]
    return render_page(request, "tasks/page.html", {
        "presets": PRESETS, "preset": request.GET.get("preset", "mine"), "filters": _filters(request),
        "sort": request.GET.get("sort", ""), "data": data, "rows": data["rows"], "card": card,
        "categories": category_rows, "category_options": category_options,
        "category_counts": counts,
        "workgroups": _workgroups(request.user),
        **selected,
    })


@require_GET
@permissions.require_permission("tasks.use")
def list_fragment(request):
    data = task_list.rows(request.user, preset=request.GET.get("preset", "mine"), filters=_filters(request),
                          sort=request.GET.get("sort", ""), page=request.GET.get("page", 1),
                          per_page=request.GET.get("per_page", 20))
    return render_page(request, "tasks/_list.html", {"rows": data["rows"], "data": data})


@require_GET
@permissions.require_permission("tasks.use")
def card_page(request, task_id):
    task = _task_or_404(request.user, task_id)
    return render_page(request, "tasks/card.html", card_context(request, task))


def card_context(request, task, custom_errors: dict | None = None):
    from apps.core.services import custom_fields
    from apps.tasks.services import sources
    from apps.tasks.services.task_links import ticket_for_task
    from apps.tasks.views import time_entries as time_views

    viewer = request.user
    parent, children = card.visible_relations(viewer, task)
    can_edit = access.can_edit_fields(viewer, task)
    return {
        "task": task,
        "feed": task_service.feed(task),
        "comments": task.comments.select_related("author").order_by("created_at", "pk"),
        "reminders": reminders_of(task),
        "can_edit": can_edit,
        "people": User.objects.filter(kind=UserKind.EMPLOYEE).exclude(state="dismissed").order_by("full_name", "pk"),
        "can_mark_checklist": can_edit or viewer.pk == task.assignee_id,
        "checklists": task.checklists.order_by("pk").prefetch_related("items"),
        "parent_task": parent,
        "subtasks": children,
        "task_links": links.manage_context(viewer, task),
        "can_status": access.can_change_status(request.user, task),
        "can_delete": access.can_delete(request.user, task),
        "can_comment": access.can_comment(request.user, task),
        "columns": plan.columns_of(task.assignee),
        "categories": categories.ordered_categories(),
        "ticket": ticket_for_task(request.user, task),
        "source": sources.brief(request.user, task),
        "source_label": sources.source_label(task.source_type) if task.source_type else "",
        "workgroups": _workgroups(viewer),
        "card_parts": card.card_parts(request, task),
        "entity_key": "task",
        "custom_values": custom_fields.values_for("task", task.pk),
        "custom_errors": custom_errors or {},
        **time_views.context(request, task),
    }


def reminders_of(task):
    """Напоминания задачи по моменту (для карточки)."""
    return task.reminders.select_related("user").order_by("moment", "pk")


@require_http_methods(["GET", "POST"])
@permissions.require_permission("tasks.use")
def new_page(request):
    is_post = request.method == "POST"

    def _pair(name):
        own = request.POST if is_post else request.GET
        other = request.GET if is_post else request.POST
        return own.get(name) or other.get(name)

    ticket_number = _pair("ticket")
    source_type = (_pair("source_type") or "").strip()
    source_id = _pair("source_id")
    ticket = None
    seed = None
    source = None
    if ticket_number and source_type:
        raise PermissionDenied
    if bool(source_type) != bool(source_id):
        raise PermissionDenied
    if request.method == "POST" and source_type:
        from apps.tasks.views import actions

        return actions.create(request, source_type=source_type, source_id=source_id)
    if source_type:
        from apps.tasks.services import sources

        if source_type not in sources.TASK_SOURCE_TYPES:
            raise PermissionDenied
        source = sources.seed(request.user, source_type, source_id)
        if source is None:
            raise PermissionDenied
        try:
            title, description = sources.copy_fields(source)
        except sources.SourceError:
            raise PermissionDenied
        seed = {"title": title, "description": description, "group": request.GET.get("group", ""),
                "source_type": source_type, "source_id": str(source_id)}
    elif ticket_number:
        try:
            ticket_number = int(ticket_number)
        except (TypeError, ValueError):
            raise Http404
        from apps.tasks.services import task_links
        seed = task_links.seed_for_ticket(request.user, ticket_number)
        if seed is None:
            raise PermissionDenied
        ticket = {"number": seed["number"], "subject": seed["title"]}
    if request.method == "POST":
        from apps.tasks.views import actions

        if ticket is not None:
            return actions.create(request, ticket_number=ticket_number)
        if source_type:
            return actions.create(request, source_type=source_type, source_id=source_id)
        return actions.create(request)
    from apps.tasks.views import actions

    posted = seed or {"group": request.GET.get("group", "")}
    context = {
        "assignee": posted.get("assignee") or request.user,
        "people": User.objects.filter(kind=UserKind.EMPLOYEE).exclude(state="dismissed").order_by("full_name", "pk"),
        "categories": categories.ordered_categories(),
        "can_manage_categories": permissions.has_permission(request.user, "settings.portal"),
        "today": moscow_today().isoformat(),
        "workgroups": _workgroups(request.user),
        "posted": posted, "ticket": ticket,
        "source": source,
        "flow_hint": actions.flow_hint(request.user, posted.get("group")),
    }
    if request.headers.get("HX-Target") == "task-assignee" and is_fragment(request):
        return render_page(request, "tasks/_assignee.html", context)
    return render_page(request, "tasks/new.html", context)


@require_GET
@permissions.require_permission("tasks.use")
def board_status(request):
    return render_page(request, "tasks/board.html", {"board": "status", "title": "Стадии",
                                                      "columns": boards.status_columns(request.user)})


@require_GET
@permissions.require_permission("tasks.use")
def board_deadline(request):
    return render_page(request, "tasks/board.html", {"board": "deadline", "title": "Сроки",
                                                      "columns": boards.deadline_columns(request.user)})


@require_GET
@permissions.require_permission("tasks.use")
def board_plan(request):
    owner = request.user
    owner_id = request.GET.get("user", "")
    if owner_id.isdigit():
        found = User.objects.filter(pk=int(owner_id)).first()
        if found is not None and found.state != "dismissed":
            owner = found
    return render_page(request, "tasks/board.html", {
        "board": "plan", "title": "Мой план", "columns": boards.plan_columns(request.user, owner),
        "plan_owner": owner, "plan_readonly": owner.pk != request.user.pk,
    })


@require_GET
@permissions.require_permission("tasks.use")
def board_category(request):
    return render_page(request, "tasks/board.html", {"board": "category", "title": "Категории",
                                                      "columns": boards.category_columns(request.user)})
