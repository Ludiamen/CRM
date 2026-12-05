"""Кнопка «В избранное» в верхней панели (PLAN-027, FR-1081)."""
from apps.core import extensions
from apps.core.services import favorites


def _context(request) -> dict:
    return {"favorite_path": request.path,
            "favorite_title": favorites.page_title(request.user, request.path)}


def top_bar_items() -> list:
    return [extensions.TopBarItem(key="favorites", order=4, template="core/_favorites_bar.html",
                                  context=_context)]
