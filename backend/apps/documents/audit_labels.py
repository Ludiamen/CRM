"""Подписи журнала генератора документов (SPEC-031)."""


def audit_labels() -> dict:
    return {
        "actions": {
            "documents.template_saved": "Шаблон документа сохранён",
            "documents.generated": "Документ создан по шаблону",
        },
        "fields": {
            "type": "тип шаблона",
            "active": "активен",
            "deleted": "удалён",
            "template": "шаблон",
            "employee": "сотрудник",
        },
        "object_types": {
            "documents.template": "Шаблон документа",
            "documents.document": "Созданный документ",
        },
    }