"""Данные страниц коллаб с ограниченным числом запросов (SPEC-033, NFR-860).

Список и страница отдают участников без запроса на каждого: не более десяти
запросов к базе независимо от числа участников. Чат, задачи и диск
подключаются на следующих этапах.
"""
from apps.collabs.services import access


def list_context(user) -> dict:
    """Список своих коллаб с владельцами и участниками (2–3 запроса)."""
    collabs = list(access.list_for(user).select_related("owner").prefetch_related("members__user"))
    return {"collabs": collabs, "can_create": access.can_use_list(user)}


def page_context(user, collab) -> dict:
    """Обзор коллабы: сама коллаба, роль смотрящего и участники (3 запроса)."""
    access.require_member(user, collab)
    members = list(collab.members.select_related("user").order_by("created_at", "pk"))
    return {"collab": collab, "role": access.role_of(user, collab), "members": members}