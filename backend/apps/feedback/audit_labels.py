"""Подписи событий обратной связи для журнала."""


def audit_labels() -> dict:
    return {
        "actions": {
            "feedback.item_created": "Обращение создано",
            "feedback.item_updated": "Обращение изменено",
            "feedback.item_status_changed": "Статус обращения изменён",
            "feedback.item_moderated": "Обращение модерировано",
            "feedback.item_reordered": "Порядок обращения изменён",
        },
        "object_types": {"feedback.item": "обращение"},
        "fields": {"release_label": "метка релиза", "rank": "порядок", "status": "статус", "kind": "вид",
                   "direction": "направление"},
    }
