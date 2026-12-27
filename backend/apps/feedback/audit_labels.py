"""Подписи событий обратной связи для журнала."""


def audit_labels() -> dict:
    return {
        "actions": {
            "feedback.item_created": "Обращение создано",
            "feedback.item_updated": "Обращение изменено",
            "feedback.item_status_changed": "Статус обращения изменён",
            "feedback.item_moderated": "Обращение модерировано",
            "feedback.item_reordered": "Порядок обращения изменён",
            "feedback.comment_added": "Комментарий добавлен",
            "feedback.comment_edited": "Комментарий изменён",
            "feedback.comment_deleted": "Комментарий удалён",
        },
        "object_types": {"feedback.item": "обращение", "feedback.comment": "комментарий обращения"},
        "fields": {"release_label": "метка релиза", "rank": "порядок", "status": "статус", "kind": "вид",
                   "direction": "направление", "by_moderator": "удалено модератором", "item": "обращение"},
    }
