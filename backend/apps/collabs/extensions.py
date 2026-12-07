"""Регистрации коллаб в точках расширения ядра (SPEC-033, FR-1200).

Новых точек расширения срез не вводит: пункт левого меню и подписи журнала
идут в существующие точки `menu_items` и `audit_labels`.
"""


def menu_items() -> list[dict]:
    return [
        {"permissions": ("collabs.use",), "url": "/collab/", "title": "Коллабы",
         "icon": "icons/people.html", "order": 5},
    ]


def register_all() -> None:
    from apps.core import extensions

    extensions.register("menu_items", menu_items)