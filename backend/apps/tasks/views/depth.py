"""Чек-листы и создание подзадачи из карточки."""
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import redirect
from django.views.decorators.http import require_http_methods, require_POST

from apps.core.services import permissions
from apps.core.views.common import is_fragment, render_page
from apps.tasks.services import access, checklists, tasks, templates
from apps.tasks.services.errors import TasksError
from apps.tasks.views import actions, pages


@require_POST
@permissions.require_permission("tasks.use")
def template_from_task(request, task_id):
    pages._task_or_404(request.user, task_id)
    try:
        template = templates.save_from_task(request.user, task_id)
    except TasksError as exc:
        if exc.code == "template_source_missing":
            raise Http404 from exc
        if exc.code == "template_forbidden":
            raise PermissionDenied from exc
        task = pages._task_or_404(request.user, task_id)
        return actions._card(request, task, actions._error(exc))
    return redirect("tasks:template", template_id=template.pk)


@require_POST
@permissions.require_permission("tasks.use")
def checklist_action(request, task_id):
    task = pages._task_or_404(request.user, task_id)
    actor = request.user
    submitted = request.POST
    title = submitted.get("title", "")
    operation = submitted.get("operation")
    try:
        if operation == "create_checklist":
            checklists.create_checklist(actor, task_id, title=title)
        elif operation in ("rename_checklist", "delete_checklist", "add_item"):
            checklist_id = int(submitted.get("checklist_id", ""))
            if operation == "rename_checklist":
                checklists.rename_checklist(actor, task_id, checklist_id, title=title)
            elif operation == "delete_checklist":
                checklists.delete_checklist(actor, task_id, checklist_id)
            else:
                checklists.add_item(actor, task_id, checklist_id, title=title)
        elif operation in ("rename_item", "delete_item", "mark_item"):
            item_id = int(submitted.get("item_id", ""))
            if operation == "rename_item":
                checklists.rename_item(actor, task_id, item_id, title=title)
            elif operation == "delete_item":
                checklists.delete_item(actor, task_id, item_id)
            else:
                done = submitted.get("done")
                if done not in ("0", "1"):
                    return HttpResponseBadRequest()
                checklists.set_item_done(actor, task_id, item_id, done=done == "1")
        else:
            return HttpResponseBadRequest()
    except ValueError:
        return HttpResponseBadRequest()
    except TasksError as exc:
        if exc.code == "checklist_missing":
            raise Http404 from exc
        if exc.code == "edit_forbidden":
            raise PermissionDenied from exc
        task = pages._task_or_404(actor, task_id)
        error = actions._error(exc)
        if is_fragment(request):
            return actions._card(request, task, error)
        return render_page(request, "tasks/card.html", {**pages.card_context(request, task), "error": error})
    if is_fragment(request):
        return actions._card(request, pages._task_or_404(actor, task_id))
    return redirect("tasks:card", task_id=task_id)


@require_http_methods(["GET", "POST"])
@permissions.require_permission("tasks.use")
def subtask_new(request, task_id):
    parent = pages._task_or_404(request.user, task_id)
    if not access.can_edit_fields(request.user, parent):
        raise PermissionDenied
    if request.method == "GET":
        return actions._form(request, parent=parent)
    try:
        task = tasks.create_subtask(
            request.user, task_id, title=request.POST.get("title", ""),
            description=request.POST.get("description", ""),
            deadline=actions._deadline(request.POST.get("deadline")),
            assignee=actions._user(request.POST.get("assignee"), request.user),
            members=actions._people(request),
        )
    except TasksError as exc:
        if exc.code == "task_parent_missing":
            raise Http404 from exc
        if exc.code == "edit_forbidden":
            raise PermissionDenied from exc
        parent = pages._task_or_404(request.user, task_id)
        if not access.can_edit_fields(request.user, parent):
            raise PermissionDenied from exc
        return actions._form(request, actions._error(exc), parent=parent)
    return redirect("tasks:card", task_id=task.pk)
