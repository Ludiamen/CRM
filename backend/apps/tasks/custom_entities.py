"""Сущность пользовательских полей «задача» (PLAN-027, FR-1094/FR-1096)."""
from apps.core import extensions
from apps.core.services import custom_fields


def _exists(object_id: int) -> bool:
    from apps.tasks.models import Task

    return Task.objects.filter(pk=object_id).exists()


def _context(object_id: int) -> dict:
    return {"values": custom_fields.values_for("task", object_id)}


def custom_field_entities() -> list:
    return [extensions.CustomFieldEntity(key="task", title="Задача", exists=_exists,
                                         card_template="core/_custom_fields_display.html", context=_context)]
