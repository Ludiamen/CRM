"""Регистрации групп в точках расширения ядра (срез 021).

`stand_reset` регистрируется после задач: общий сброс вызывает точки
в обратном порядке, поэтому группы стираются первыми.
"""


def menu_items() -> list[dict]:
    return [
        {"permissions": ("groups.use",), "url": "/groups/", "title": "Группы",
         "icon": "icons/people.html", "order": 4},
    ]


def register_all() -> None:
    from apps.core import extensions
    from apps.groups import audit_labels, notify_kinds, stand

    extensions.register("menu_items", menu_items)
    extensions.register("notification_kinds", notify_kinds.notification_kinds)
    extensions.register("audit_labels", audit_labels.audit_labels)
    extensions.register("stand_reset", stand.stand_reset)
