"""Пункт левого меню «Опросы» (SPEC-029, FR-1133)."""


def menu_items() -> list[dict]:
    return [{"permissions": (), "url": "/polls/", "title": "Опросы", "icon": "icons/polls.html",
             "order": 9, "visible": lambda user: True}]