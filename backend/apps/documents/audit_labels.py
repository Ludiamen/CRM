"""Подписи журнала генератора документов (SPEC-031)."""


def audit_labels() -> dict:
    return {
        "actions": {
            "documents.template_saved": "Шаблон документа сохранён",
            "documents.generated": "Документ создан по шаблону",
        },
        "fields": {
            "template_type": "тип шаблона",
            "is_active": "активен",
            "is_deleted": "удалён",
            "template_id": "шаблон",
            "employee_id": "сотрудник",
        },
        "object_types": {
            "documents.template": "Шаблон документа",
            "documents.document": "Созданный документ",
        },
    }