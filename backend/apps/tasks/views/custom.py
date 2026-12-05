"""Сохранение пользовательских полей задачи (PLAN-027, FR-1095/FR-1096)."""
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponseRedirect
from django.views.decorators.http import require_POST

from apps.core.services import custom_fields
from apps.core.services.permissions import require_permission
from apps.tasks.models import Task
from apps.tasks.services import access
from apps.tasks.views import pages

from apps.core.views.common import flash, render_page


@require_permission("tasks.use")
@require_POST
def save(request, task_id: int):
    task = Task.objects.filter(pk=task_id).first()
    if task is None or not access.visible(request.user, task):
        raise Http404
    if not access.can_edit_fields(request.user, task):
        raise PermissionDenied
    data = {field.code: request.POST.get(field.code) for field in custom_fields.fields_for("task")}
    try:
        custom_fields.save_values("task", task.pk, data, actor=request.user, ip=request.client_ip)
    except custom_fields.CustomFieldError as error:
        context = pages.card_context(request, task, custom_errors={error.field or "__all__": str(error)})
        return render_page(request, "tasks/card.html", context)
    flash(request, "Дополнительные поля сохранены.")
    return HttpResponseRedirect(f"/tasks/{task.pk}/")
