"""Поля сотрудника для шаблонов генератора (SPEC-031, FR-1163)."""
from apps.org.services import structure

FIELDS = {
    "full_name": "Полное имя",
    "position": "Должность",
    "unit": "Подразделение",
    "phone": "Внутренний телефон",
    "email": "Почта",
    "hired_at": "Дата приёма",
    "manager": "Руководитель",
}
CODES = tuple(FIELDS)


def _date(value) -> str:
    return value.strftime("%d.%m.%Y") if value else ""


def value_for(user, code: str) -> str:
    if code == "full_name":
        return user.full_name or ""
    if code == "position":
        return user.position or ""
    if code == "unit":
        units = structure.units_of(user)
        return units[0].name if units else ""
    if code == "phone":
        return user.internal_phone or user.phone or ""
    if code == "email":
        return user.email or ""
    if code == "hired_at":
        return _date(user.activated_at)
    if code == "manager":
        managers = structure.managers_of(user)
        return managers[0].full_name if managers else ""
    return ""


def values_for(user) -> dict:
    return {code: value_for(user, code) for code in CODES}