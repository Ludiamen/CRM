"""Пункт меню «Встречи» (PLAN-016, T-16001).

Адрес `/meetings/`, а не `/calendar/`: `/calendar/` и пункт «Календарь» принадлежат рабочему календарю
среза 002 (`backend/apps/org/urls.py:34`, `backend/apps/org/extensions.py:9`).
"""


def menu_items() -> list[dict]:
    return [{"permissions": (), "url": "/meetings/", "title": "Встречи", "icon": "icons/calendar.html",
             "order": 3, "visible": lambda user: True}]
