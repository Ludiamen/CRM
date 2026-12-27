"""Действия задач: создание, правка, статус, перенос, удаление (срез 009, T-9203/T-9209; CONTRACT-009, 6.2).

Обычный POST отвечает 302 на карточку или доску; HTMX — фрагментом. Отказ службы — 200 с `[data-error]` у поля.
"""
import datetime

from django.db.models import Q
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import redirect
from django.utils import timezone
from django.views.decorators.http import require_POST, require_http_methods

from apps.core.models import User
from apps.core.services import permissions
from apps.core.views.common import is_fragment, render_page
from apps.core.widgets import moscow_today
from apps.tasks.models import Task, TaskCategory, TaskLink
from apps.tasks.services import access, boards, categories, links, plan
from apps.tasks.services import tasks as service
from apps.tasks.services.errors import TasksError

BOARD_TITLES = {"status": "Стадии", "deadline": "Сроки", "plan": "Мой план", "category": "Категории"}
BOARD_URLS = {"status": "/tasks/board/status/", "deadline": "/tasks/board/deadline/",
              "plan": "/tasks/board/plan/", "category": "/tasks/board/category/"}


def _error(exc: TasksError) -> dict:
    return {"field": exc.field, "code": exc.code, "message": exc.message}


def _task_or_404(viewer, task_id) -> Task:
    task = Task.objects.filter(pk=task_id).first()
    if task is None or not access.visible(viewer, task):
        raise Http404
    return task


def _user(value, default=None):
    if value in (None, ""):
        return default
    try:
        return User.objects.get(pk=int(value))
    except (TypeError, ValueError, User.DoesNotExist):
        return default


def _category(value):
    if value in (None, "", "none"):
        return None
    category = categories.resolve(value)
    if category is None:
        raise TasksError("category_invalid", "category")
    return category


def _deadline(value):
    if value in (None, ""):
        return None
    for fmt in ("%Y-%m-%d", "%d.%m.%Y"):
        try:
            return datetime.datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    raise TasksError("deadline_past", "deadline")


def _workgroups(user):
    from apps.groups.services import access as group_access

    return (group_access.visible_groups(user).filter(members__user=user, archived_at__isnull=True)
            .distinct().order_by("title", "pk"))


def _people(request):
    return [user for user in (_user(value) for value in request.POST.getlist("members")) if user is not None]


def flow_hint(user, group_id):
    """Подсказка только для доступной группы; сервер создания проверяет её заново."""
    from apps.groups.services import flow

    try:
        group_id = int(group_id)
    except (ValueError, TypeError, OverflowError):
        return False
    group = _workgroups(user).filter(pk=group_id).first()
    if group is None:
        return False
    row = flow.settings_for(group)["flow"]
    return bool(row and row.enabled)


def _form(request, error=None, task=None, ticket=None, parent=None):
    from apps.core.models import User as People
    from apps.tasks.models import TaskCategory as Categories

    context = {
        "task": task,
        "assignee": _user(request.POST.get("assignee"), request.user),
        "people": People.objects.exclude(state="dismissed").order_by("full_name", "pk"),
        "categories": categories.ordered_categories(),
        "can_manage_categories": permissions.has_permission(request.user, "settings.portal"),
        "workgroups": _workgroups(request.user),
        "today": moscow_today().isoformat(),
        "posted": request.POST,
        "selected_members": request.POST.getlist("members"),
        "selected_category": request.POST.get("category", ""),
        "source_type": request.POST.get("source_type") or request.GET.get("source_type", ""),
        "source_id": request.POST.get("source_id") or request.GET.get("source_id", ""),
        "error": error,
        "ticket": ticket,
        "parent": parent,
        "flow_hint": task is None and flow_hint(request.user, request.POST.get("group")),
    }
    return render_page(request, "tasks/new.html" if task is None else "tasks/card.html", context, status=200)


@require_http_methods(["GET", "POST"])
@permissions.require_permission("tasks.use")
def tasks_root(request):
    """`/tasks/`: GET — список, POST — создание."""
    from apps.tasks.views import pages

    return create(request) if request.method == "POST" else pages.list_page(request)


@require_POST
@permissions.require_permission("tasks.use")
def create(request, ticket_number=None, source_type=None, source_id=None):
    try:
        if source_type is not None:
            from apps.tasks.services import sources
            from apps.tasks.services.sources import SourceError

            payload = {
                "title": request.POST.get("title", ""),
                "deadline": _deadline(request.POST.get("deadline")),
                "assignee": _user(request.POST.get("assignee"), request.user),
                "members": _people(request),
                "category": _category(request.POST.get("category")),
                "group": request.POST.get("group") or None,
            }
            if "description" in request.POST:
                payload["description"] = request.POST.get("description", "")
            try:
                task = sources.create(request.user, source_type, source_id, **payload)
            except SourceError as exc:
                return _form(request, {"field": exc.field, "code": exc.code, "message": exc.message})
        elif ticket_number is not None:
            from apps.tasks.services.task_links import create_from_ticket
            task = create_from_ticket(
                request.user, ticket_number, title=request.POST.get("title", ""),
                description=request.POST.get("description", ""),
                deadline=_deadline(request.POST.get("deadline")),
                assignee=_user(request.POST.get("assignee"), request.user),
                members=_people(request), category=_category(request.POST.get("category")),
            group=request.POST.get("group") or None)
        else:
            task = service.create(
            request.user, title=request.POST.get("title", ""), description=request.POST.get("description", ""),
            deadline=_deadline(request.POST.get("deadline")),
            assignee=_user(request.POST.get("assignee"), request.user),
            members=_people(request), category=_category(request.POST.get("category")),
            group=request.POST.get("group") or None)
    except TasksError as exc:
        return _form(request, _error(exc))
    return redirect(f"/tasks/{task.pk}/")


@require_http_methods(["GET", "POST"])
@permissions.require_permission("tasks.use")
def task_detail(request, task_id):
    """`/tasks/<id>/`: GET — карточка, POST — правка полей."""
    from apps.tasks.views import pages

    return update(request, task_id) if request.method == "POST" else pages.card_page(request, task_id)


@require_POST
@permissions.require_permission("tasks.use")
def update(request, task_id):
    task = _task_or_404(request.user, task_id)
    changes = {}
    for key in ("title", "description"):
        if key in request.POST:
            changes[key] = request.POST.get(key, "")
    if "deadline" in request.POST:
        changes["deadline"] = _deadline(request.POST.get("deadline"))
    if "assignee" in request.POST:
        changes["assignee"] = _user(request.POST.get("assignee"), task.assignee)
    if "members" in request.POST:
        changes["members"] = _people(request)
    if "category" in request.POST:
        try:
            changes["category"] = _category(request.POST.get("category"))
        except TasksError as exc:
            return _card(request, task, _error(exc))
    if "group" in request.POST:
        value = request.POST.get("group") or None
        if value is not None:
            from apps.groups.models import Group
            try:
                group_pk = int(value)
            except (TypeError, ValueError):
                return _card(request, task, {"field": "group", "code": "group_missing", "message": "Группа не найдена"})
            changes["group"] = Group.objects.filter(pk=group_pk).first()
            if changes["group"] is None:
                return _card(request, task, {"field": "group", "code": "group_missing", "message": "Группа не найдена"})
        else:
            changes["group"] = None
    try:
        task = service.update(request.user, task, **changes)
    except TasksError as exc:
        return _card(request, task, _error(exc))
    if is_fragment(request):
        return _card(request, task)
    return redirect(f"/tasks/{task.pk}/")


@require_POST
@permissions.require_permission("tasks.use")
def change_status(request, task_id):
    task = _task_or_404(request.user, task_id)
    try:
        service.change_status(request.user, task, request.POST.get("status", ""))
    except TasksError as exc:
        return _card(request, task, _error(exc))
    if is_fragment(request):
        return _card(request, task)
    return redirect(f"/tasks/{task.pk}/")


def _card(request, task, error=None):
    from apps.tasks.views.pages import card_context

    return render_page(request, "tasks/_card.html", {**card_context(request, task), "error": error})


def _link_id(value):
    """Недоверенные номера: никаких переполнений PostgreSQL и отражения ввода."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise TasksError("link_task_missing", "depends_on") from None
    if not 0 < number <= 2**63 - 1:
        raise TasksError("link_task_missing", "depends_on")
    return number


@require_POST
@permissions.require_permission("tasks.use")
def link_action(request, task_id):
    task = _task_or_404(request.user, task_id)
    try:
        action = request.POST.get("action")
        if action == "create":
            # Сервис перечитает оба конца под блокировками, в том числе
            # отсутствующий/невидимый id; наружу не попадают названия.
            other = Task(pk=_link_id(request.POST.get("depends_on")))
            links.create_link(request.user, task, other,
                              request.POST.get("type", TaskLink.Type.FINISH_START))
        elif action == "delete":
            link = TaskLink.objects.filter(
                Q(task_id=task.pk) | Q(depends_on_id=task.pk),
                pk=_link_id(request.POST.get("link"))).first()
            if link is None:
                raise TasksError("link_task_missing", "link")
            links.delete_link(request.user, link)
        else:
            raise TasksError("link_action_invalid", "action")
    except TasksError as exc:
        from apps.tasks.views.pages import card_context

        context = {**card_context(request, task), "link_error": _error(exc)}
        return render_page(request, "tasks/_card.html" if is_fragment(request) else "tasks/card.html", context)
    if is_fragment(request):
        return _card(request, task)
    return redirect(f"/tasks/{task.pk}/")


@require_POST
@permissions.require_permission("tasks.use")
def move(request, task_id):
    task = _task_or_404(request.user, task_id)
    board = request.POST.get("board", "")
    value = request.POST.get("value", "")
    try:
        if board not in BOARD_TITLES:
            raise TasksError("board_unknown", "board")
        if not access.can_move(request.user, task, board):
            raise TasksError("plan_forbidden" if board == "plan" else "move_forbidden", "board")
        if board == "status":
            if value not in Task.Status.values:
                raise TasksError("value_invalid", "board")
            service.change_status(request.user, task, value)
        elif board == "deadline":
            today = moscow_today()
            if value == "overdue":
                raise TasksError("overdue_move", "board")
            if value == "today":
                service.update(request.user, task, deadline=today)
            elif value == "week":
                days = (4 - today.weekday()) % 7
                service.update(request.user, task, deadline=today + datetime.timedelta(days=days or 7))
            elif value == "none":
                service.update(request.user, task, deadline=None)
            else:
                raise TasksError("value_invalid", "board")
        elif board == "category":
            service.update(request.user, task, category=_category(value))
        else:  # plan
            column = plan.columns_of(task.assignee or request.user)
            target = None
            for item in column:
                if str(item.pk) == str(value):
                    target = item
            if target is None or task.assignee_id != request.user.pk:
                raise TasksError("plan_forbidden", "board")
            plan.move_task(request.user, task, target)
    except TasksError as exc:
        safe = board if board in BOARD_TITLES else "status"
        context = {**_board_context(request, safe), "error": _error(exc)}
        if is_fragment(request):
            return render_page(request, "tasks/_board.html", context, status=200)
        return render_page(request, "tasks/board.html", context, status=200)
    if is_fragment(request):
        return render_page(request, "tasks/_board.html", _board_context(request, board))
    return HttpResponseRedirect(BOARD_URLS[board])


def _board_context(request, board) -> dict:
    if board == "status":
        columns = boards.status_columns(request.user)
    elif board == "deadline":
        columns = boards.deadline_columns(request.user)
    elif board == "plan":
        columns = boards.plan_columns(request.user)
    else:
        columns = boards.category_columns(request.user)
    return {"board": board, "title": BOARD_TITLES[board], "columns": columns, "move": True}


@require_POST
@permissions.require_permission("tasks.use")
def delete(request, task_id):
    task = _task_or_404(request.user, task_id)
    if not access.can_delete(request.user, task):
        raise Http404
    if request.POST.get("confirm") != "1":
        return _card(request, task, {"field": "confirm", "code": "delete_confirm",
                                     "message": "Удалить задачу без возможности вернуть?"})
    try:
        service.soft_delete(request.user, task)
    except TasksError as exc:
        return _card(request, task, _error(exc))
    return redirect("/tasks/")
