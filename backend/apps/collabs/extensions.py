"""Регистрации коллаб в точках расширения ядра (SPEC-033, FR-1200, T-33007).

Новых точек расширения срез не вводит: пункт левого меню и рендерер
письма-приглашения идут в существующие точки `menu_items` и `mail_renderers`.
"""


def menu_items() -> list[dict]:
    return [
        {"permissions": ("collabs.use",), "url": "/collab/", "title": "Коллабы",
         "icon": "icons/people.html", "order": 5},
    ]


def register_all() -> None:
    from apps.collabs import audit_labels, mail_renderers
    from apps.core import extensions

    extensions.register("menu_items", menu_items)
    extensions.register("mail_renderers", mail_renderers.renderers)
    extensions.register("audit_labels", audit_labels.audit_labels)