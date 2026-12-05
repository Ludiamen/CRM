"""Сущность пользовательских полей «сотрудник» (PLAN-027, FR-1094/FR-1096)."""
from apps.core import extensions
from apps.core.models import User
from apps.core.services import custom_fields


def _exists(object_id: int) -> bool:
    return User.objects.filter(pk=object_id).exists()


def _context(object_id: int) -> dict:
    return {"values": custom_fields.values_for("employee", object_id)}


def custom_field_entities() -> list:
    return [extensions.CustomFieldEntity(key="employee", title="Сотрудник", exists=_exists,
                                         card_template="", context=_context)]