"""Пункт меню «Обратная связь» (SPEC-045 FR-1301)."""


def menu_items() -> list[dict]:
    return [{"permissions": (), "url": "/feedback/", "title": "Обратная связь",
             "icon": "icons/feedback.html", "order": 9, "visible": lambda user: True}]
