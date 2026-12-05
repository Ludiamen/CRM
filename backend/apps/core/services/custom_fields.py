"""Пользовательские поля сущностей (PLAN-027, FR-1094…FR-1097).

Определения и значения — данные ядра; сущности приходят точкой
`custom_field_entities` (`employee`, `task`). Изменение значения журналируется
в составе изменения сущности: у задачи — с прежним и новым значением, у
сотрудника — без значения («изменено»/«очищено»), как дата рождения.
"""
import math
import re
from decimal import Decimal

from django.db import transaction

from apps.core import extensions
from apps.core.models import CustomField, CustomFieldValue

from . import audit

CODE_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
LIMIT = 20
TEXT_LIMIT = 2000
AUDIT_ACTIONS = {"employee": "user.custom_changed", "task": "tasks.custom_changed"}
MASKED_ENTITIES = frozenset({"employee"})


class CustomFieldError(ValueError):
    """Определение или значение не принято; `field` — код поля для формы."""

    def __init__(self, message: str, field: str = ""):
        super().__init__(message)
        self.field = field


def entities() -> dict:
    """Зарегистрированные сущности пользовательских полей по ключу."""
    found = {}
    for func in extensions.registered("custom_field_entities"):
        for entity in func():
            found[entity.key] = entity
    return found


def _entity(key: str):
    entity = entities().get(key)
    if entity is None:
        raise CustomFieldError("Такой сущности нет.")
    return entity


def fields_for(entity: str, *, active_only: bool = True) -> list[CustomField]:
    rows = CustomField.objects.filter(entity=entity)
    if active_only:
        rows = rows.filter(active=True)
    return list(rows.order_by("order", "code"))


def _clean_title(value: str) -> str:
    title = (value or "").strip()
    if not title:
        raise CustomFieldError("Введите название поля.")
    if len(title) > 120:
        raise CustomFieldError("Название не длиннее 120 знаков.")
    return title


def _clean_choices(kind: str, choices) -> list[str]:
    if kind != CustomField.Kind.CHOICE:
        return []
    values = []
    for value in choices or []:
        text = str(value).strip()
        if text and text not in values:
            values.append(text)
    if not values:
        raise CustomFieldError("Для выбора нужен хотя бы один вариант.")
    if len(values) > 50:
        raise CustomFieldError("Вариантов выбора не больше 50.")
    if any(len(value) > 120 for value in values):
        raise CustomFieldError("Вариант выбора не длиннее 120 знаков.")
    return values


def _assert_limit(entity: str, *, exclude_pk=None) -> None:
    active = CustomField.objects.filter(entity=entity, active=True)
    if exclude_pk is not None:
        active = active.exclude(pk=exclude_pk)
    if active.count() >= LIMIT:
        raise CustomFieldError(f"У сущности уже {LIMIT} активных полей.")


def create_field(*, entity: str, code: str, title: str, kind: str, choices=None, required: bool = False,
                 order: int = 100, active: bool = True, actor, ip=None) -> CustomField:
    _entity(entity)
    code = (code or "").strip()
    if not CODE_RE.match(code):
        raise CustomFieldError("Код: латиница в нижнем регистре, цифры и подчёркивание, начинается с буквы.",
                               "code")
    if kind not in CustomField.Kind.values:
        raise CustomFieldError("Неизвестный тип поля.", "kind")
    cleaned_choices = _clean_choices(kind, choices)
    if CustomField.objects.filter(entity=entity, code=code).exists():
        raise CustomFieldError("Поле с таким кодом уже есть.", "code")
    with transaction.atomic():
        if active:
            _assert_limit(entity)
        field = CustomField.objects.create(entity=entity, code=code, title=_clean_title(title), kind=kind,
                                           choices=cleaned_choices, required=bool(required),
                                           order=max(int(order or 0), 0), active=bool(active),
                                           created_by=actor)
        audit.record("custom_field.created", actor=actor, object_type="custom_field", object_id=field.pk,
                     after={"entity": entity, "field_code": code, "title": field.title, "kind": kind,
                            "required": field.required, "order": field.order, "active": field.active}, ip=ip)
    return field


def update_field(field: CustomField, *, title: str, kind: str, choices=None, required: bool = False,
                 order: int = 100, active: bool = True, actor, ip=None) -> CustomField:
    if kind not in CustomField.Kind.values:
        raise CustomFieldError("Неизвестный тип поля.", "kind")
    cleaned_choices = _clean_choices(kind, choices)
    with transaction.atomic():
        if active and not field.active:
            _assert_limit(field.entity, exclude_pk=field.pk)
        before = {"title": field.title, "kind": field.kind, "choices": list(field.choices or []),
                  "required": field.required, "order": field.order, "active": field.active}
        field.title = _clean_title(title)
        field.kind = kind
        field.choices = cleaned_choices
        field.required = bool(required)
        field.order = max(int(order or 0), 0)
        field.active = bool(active)
        field.save()
        after = {"title": field.title, "kind": field.kind, "choices": list(field.choices or []),
                 "required": field.required, "order": field.order, "active": field.active}
        if before != after:
            audit.record("custom_field.updated", actor=actor, object_type="custom_field", object_id=field.pk,
                         before=before, after=after, ip=ip)
    return field


def deactivate_field(field: CustomField, *, actor, ip=None) -> None:
    if not field.active:
        return
    with transaction.atomic():
        field.active = False
        field.save(update_fields=["active"])
        audit.record("custom_field.deactivated", actor=actor, object_type="custom_field", object_id=field.pk,
                     before={"active": True}, after={"active": False}, ip=ip)


def delete_field(field: CustomField, *, actor, ip=None) -> None:
    """Удаляет поле без значений; поле с данными только деактивируется."""
    if CustomFieldValue.objects.filter(field=field).exists():
        raise CustomFieldError("У поля есть значения: его можно только выключить.")
    with transaction.atomic():
        audit.record("custom_field.deleted", actor=actor, object_type="custom_field", object_id=field.pk,
                     before={"entity": field.entity, "field_code": field.code}, ip=ip)
        field.delete()


def parse_value(field: CustomField, raw):
    """Проверенное значение поля; пусто — `None`; ошибка — `CustomFieldError` с кодом поля."""
    empty = raw is None or (isinstance(raw, str) and not raw.strip())
    if empty:
        if field.required:
            raise CustomFieldError("Заполните обязательное поле.", field.code)
        return None
    if field.kind in (CustomField.Kind.TEXT, CustomField.Kind.MULTILINE):
        value = str(raw).strip()
        if len(value) > TEXT_LIMIT:
            raise CustomFieldError(f"Текст не длиннее {TEXT_LIMIT} знаков.", field.code)
        return value
    if field.kind == CustomField.Kind.NUMBER:
        try:
            number = float(Decimal(str(raw)))
        except (ValueError, ArithmeticError):
            raise CustomFieldError("Введите число.", field.code) from None
        if not math.isfinite(number):
            raise CustomFieldError("Введите число.", field.code)
        return int(number) if number.is_integer() else number
    if field.kind == CustomField.Kind.DATE:
        from apps.core.widgets import parse_date

        parsed = parse_date(str(raw))
        if parsed is None:
            raise CustomFieldError("Введите дату.", field.code)
        return parsed.isoformat()
    if field.kind == CustomField.Kind.BOOL:
        if isinstance(raw, bool):
            return raw
        text = str(raw).strip().lower()
        if text in ("1", "true", "on", "да"):
            return True
        if text in ("0", "false", "off", "нет"):
            return False
        raise CustomFieldError("Выберите «да» или «нет».", field.code)
    if field.kind == CustomField.Kind.CHOICE:
        text = str(raw).strip()
        if text not in (field.choices or []):
            raise CustomFieldError("Выберите значение из списка.", field.code)
        return text
    raise CustomFieldError("Неизвестный тип поля.", field.code)


def values_for(entity: str, object_id: int) -> list[dict]:
    """Активные поля и их значения записи: `{field, value}` в порядке определения."""
    stored = {row.field_id: row.value for row in
              CustomFieldValue.objects.filter(object_type=entity, object_id=object_id)}
    return [{"field": field, "value": stored.get(field.pk)} for field in fields_for(entity)]


def save_values(entity: str, object_id: int, data: dict, *, actor, ip=None) -> dict:
    """Проверяет и сохраняет значения всех активных полей; ошибка — до записи.

    `data` — {код поля: сырое значение}. Возвращает {код: значение}.
    """
    handler = _entity(entity)
    fields = fields_for(entity)
    cleaned, errors = {}, {}
    for field in fields:
        try:
            cleaned[field.pk] = parse_value(field, data.get(field.code))
        except CustomFieldError as exc:
            errors[field.code] = exc
    if errors:
        first = next(iter(errors.values()))
        raise first
    changed_before, changed_after = {}, {}
    with transaction.atomic():
        if not handler.exists(object_id):
            raise CustomFieldError("Запись не найдена.")
        for field in fields:
            value = cleaned[field.pk]
            row = CustomFieldValue.objects.filter(field=field, object_type=entity, object_id=object_id).first()
            old = row.value if row is not None else None
            if value is None:
                if row is not None:
                    row.delete()
            else:
                CustomFieldValue.objects.update_or_create(
                    field=field, object_type=entity, object_id=object_id, defaults={"value": value})
            if old != value:
                key = f"field:{field.code}"
                if entity in MASKED_ENTITIES:
                    changed_after[key] = "изменено" if value is not None else "очищено"
                else:
                    changed_before[key] = old
                    changed_after[key] = value
        if changed_after or changed_before:
            audit.record(AUDIT_ACTIONS.get(entity, "custom_changed"), actor=actor,
                         object_type=f"{entity}:{object_id}", object_id=object_id,
                         before=changed_before or None, after=changed_after, ip=ip)
    return {field.code: cleaned[field.pk] for field in fields}
