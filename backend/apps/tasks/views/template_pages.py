"""Шаблоны задач и расписания (срез 018, CAP-47)."""
from datetime import date, time

from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import redirect
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core.models import User, UserKind
from apps.core.services import permissions
from apps.core.views.common import render_page
from apps.core.widgets import parse_date
from apps.tasks.models import TaskCategory, TaskTemplateSchedule
from apps.tasks.services import access, categories as categories_service, templates, template_recurrence, template_runs
from apps.tasks.services.errors import TasksError
from apps.tasks.views import actions

FREQUENCIES = (("daily", "Каждый день"), ("weekly", "Каждую неделю"), ("monthly", "Каждый месяц"))
WEEKDAYS = (("1", "Пн"), ("2", "Вт"), ("3", "Ср"), ("4", "Чт"), ("5", "Пт"), ("6", "Сб"), ("7", "Вс"))


def _template(request, template_id):
    try:
        return templates.get_template(request.user, template_id)
    except TasksError:
        raise Http404


def _context(request, template, error=None, posted=None):
    from apps.groups.services import access as group_access

    schedule = TaskTemplateSchedule.objects.filter(template=template).first()
    runs = []
    if schedule is not None:
        for run in schedule.runs.order_by("-scheduled_at", "-pk")[:20].select_related("task"):
            visible = run.task is not None and access.visible(request.user, run.task)
            runs.append({"run": run, "task": run.task if visible else None})
    rule = template_runs.rule_of(schedule) if schedule is not None else None
    return {
        "template": template,
        "schedule": schedule,
        "rule": rule,
        "runs": runs,
        "error": error,
        "posted": posted if posted is not None else {},
        "people": User.objects.filter(kind=UserKind.EMPLOYEE).exclude(state="dismissed").order_by("full_name", "pk"),
        "categories": categories_service.ordered_categories(),
        "groups": group_access.visible_groups(request.user).filter(
            members__user=request.user, archived_at__isnull=True).order_by("title", "pk"),
        "selected_group": (posted.get("group", "") if posted is not None
                           else str(template.group_id or "")),
        "frequencies": FREQUENCIES,
        "weekdays": WEEKDAYS,
        "today": timezone.localdate().strftime("%d.%m.%Y"),
    }


def _error(exc):
    return {"field": exc.field, "code": exc.code, "message": exc.message}


def _parse_date(value, field):
    if not value:
        return None
    parsed = parse_date(value)
    if parsed is None:
        raise TasksError("template_rule_invalid", field)
    return parsed


def _int(raw, field, default=None):
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise TasksError("template_rule_invalid", field) from exc


def _rule(request):
    raw = request.POST
    start = _parse_date(raw.get("start_date", ""), "start_date")
    if start is None:
        raise TasksError("template_rule_invalid", "start_date")
    try:
        at = time.fromisoformat(raw.get("at") or "09:00")
    except ValueError as exc:
        raise TasksError("template_rule_invalid", "at") from exc
    interval = _int(raw.get("interval"), "interval", 1)
    month_day = _int(raw.get("month_day"), "month_day")
    max_runs = _int(raw.get("max_runs"), "max_runs")
    deadline_days = _int(raw.get("deadline_days"), "deadline_days")
    rule = template_recurrence.Rule(
        start_date=start, at=at, frequency=raw.get("frequency", "daily"), interval=interval,
        weekdays=tuple(int(day) for day in raw.getlist("weekdays") if day.isdigit()),
        month_day=month_day, end_date=_parse_date(raw.get("end_date"), "end_date"),
        max_runs=max_runs, deadline_days=deadline_days,
    )
    return rule


@require_GET
@permissions.require_permission("tasks.use")
def template_list(request):
    return render_page(request, "tasks/templates/list.html", {"templates": templates.visible_templates(request.user)})


@require_http_methods(["GET", "POST"])
@permissions.require_permission("tasks.use")
def template_edit(request, template_id):
    template = _template(request, template_id)
    if request.method == "GET":
        return render_page(request, "tasks/templates/edit.html", _context(request, template))
    data = request.POST
    try:
        fields = {
            "title": data.get("title", ""),
            "description": data.get("description", ""),
            "assignee": actions._user(data.get("assignee"), template.assignee),
            "category": actions._category(data.get("category")),
            "members": actions._people(request),
            "group": data.get("group") or None,
        }
        template = templates.save_template(request.user, template_id=template.pk, **fields)
    except TasksError as exc:
        return render_page(request, "tasks/templates/edit.html",
                           _context(request, template, _error(exc), data), status=200)
    return redirect("tasks:template", template_id=template.pk)


@require_POST
@permissions.require_permission("tasks.use")
def template_delete(request, template_id):
    template = _template(request, template_id)
    templates.delete_template(request.user, template.pk)
    return redirect("tasks:templates")


@require_POST
@permissions.require_permission("tasks.use")
def template_checklist(request, template_id):
    template = _template(request, template_id)
    groups = [{"title": group["title"], "items": list(group["items"])} for group in template.checklist_data]
    operation = request.POST.get("operation")
    title = request.POST.get("title", "")
    try:
        index = int(request.POST.get("group", ""))
        group = groups[index]
    except (ValueError, IndexError):
        if operation != "add_group":
            return HttpResponseBadRequest()
        group = None
    if operation == "add_group":
        groups.append({"title": title, "items": []})
    elif operation == "rename_group" and group is not None:
        group["title"] = title
    elif operation == "delete_group" and group is not None:
        groups.remove(group)
    elif operation == "add_item" and group is not None:
        group["items"].append(title)
    elif operation == "delete_item" and group is not None:
        try:
            group["items"].pop(int(request.POST.get("item", "")))
        except (ValueError, IndexError):
            return HttpResponseBadRequest()
    else:
        return HttpResponseBadRequest()
    try:
        templates.save_template(request.user, template_id=template.pk, checklist_data=groups)
    except TasksError as exc:
        return render_page(request, "tasks/templates/edit.html",
                           _context(request, template, _error(exc)), status=200)
    return redirect("tasks:template", template_id=template.pk)


@require_POST
@permissions.require_permission("tasks.use")
def template_create_task(request, template_id):
    template = _template(request, template_id)
    try:
        task = templates.create_task_from_template(request.user, template.pk)
    except TasksError as exc:
        return render_page(request, "tasks/templates/edit.html",
                           _context(request, template, _error(exc)), status=200)
    return redirect("tasks:card", task_id=task.pk)


@require_http_methods(["GET", "POST"])
@permissions.require_permission("tasks.use")
def schedule_edit(request, template_id):
    template = _template(request, template_id)
    if request.method == "POST":
        try:
            schedule = template_runs.save_schedule(request.user, template.pk, rule=_rule(request))
        except TasksError as exc:
            return render_page(request, "tasks/templates/schedule.html",
                               {**_context(request, template, _error(exc), request.POST)}, status=200)
        return redirect("tasks:template", template_id=template.pk)
    return render_page(request, "tasks/templates/schedule.html", _context(request, template))


@require_POST
@permissions.require_permission("tasks.use")
def schedule_pause(request, template_id):
    template = _template(request, template_id)
    template_runs.pause_schedule(request.user, template.pk)
    return redirect("tasks:template", template_id=template.pk)


@require_POST
@permissions.require_permission("tasks.use")
def schedule_resume(request, template_id):
    template = _template(request, template_id)
    template_runs.resume_schedule(request.user, template.pk)
    return redirect("tasks:template", template_id=template.pk)
