"""Определения пользовательских полей `/settings/fields/` (PLAN-027, FR-1094, FR-1097)."""
from django.http import HttpResponseRedirect
from django.views.decorators.http import require_http_methods

from apps.core.models import CustomField
from apps.core.services import custom_fields
from apps.core.services.permissions import require_permission

from .common import flash, render_page

URL = "/settings/fields/"


def _choices(raw: str) -> list[str]:
    return [value.strip() for value in (raw or "").replace("\n", ",").split(",") if value.strip()]


@require_permission("fields.manage")
@require_http_methods(["GET", "POST"])
def page(request):
    if request.method == "POST":
        action = request.POST.get("action", "create")
        try:
            if action == "create":
                custom_fields.create_field(
                    entity=request.POST.get("entity", ""), code=request.POST.get("code", ""),
                    title=request.POST.get("title", ""), kind=request.POST.get("kind", ""),
                    choices=_choices(request.POST.get("choices", "")),
                    required=request.POST.get("required") == "1",
                    order=request.POST.get("order", "100"), actor=request.user, ip=request.client_ip)
                flash(request, "Поле создано.")
            elif action in ("update", "deactivate", "delete"):
                field = CustomField.objects.filter(pk=request.POST.get("field_id", "")).first()
                if field is None:
                    raise custom_fields.CustomFieldError("Такого поля нет.")
                if action == "update":
                    custom_fields.update_field(
                        field, title=request.POST.get("title", ""), kind=field.kind,
                        choices=_choices(request.POST.get("choices", "")),
                        required=request.POST.get("required") == "1",
                        order=request.POST.get("order", "100"),
                        active=request.POST.get("active") == "1", actor=request.user, ip=request.client_ip)
                    flash(request, "Поле сохранено.")
                elif action == "deactivate":
                    custom_fields.deactivate_field(field, actor=request.user, ip=request.client_ip)
                    flash(request, "Поле выключено.")
                else:
                    custom_fields.delete_field(field, actor=request.user, ip=request.client_ip)
                    flash(request, "Поле удалено.")
        except custom_fields.CustomFieldError as error:
            flash(request, str(error), error=True)
        return HttpResponseRedirect(URL)
    entities = [{"key": key, "title": entity.title, "fields": custom_fields.fields_for(key, active_only=False)}
                for key, entity in custom_fields.entities().items()]
    return render_page(request, "settings/fields.html", {"entities": entities, "kinds": CustomField.Kind.choices})
