"""Страница «Схема структуры»: только чтение (SPEC-026, FR-1054…FR-1058)."""
from django.views.decorators.http import require_GET

from apps.core.services.permissions import require_permission
from apps.core.views.common import render_page
from apps.org.services import schema, structure


@require_permission("staff.view")
@require_GET
def schema_page(request):
    data = schema.build()
    me_units = [ref.id for ref in structure.units_of(request.user)]
    return render_page(request, "org/schema.html", {
        "schema": data,
        "me_units": me_units,
    })