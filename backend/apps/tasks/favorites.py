"""Цель личного избранного «задача» (PLAN-027, FR-1079)."""
from apps.core import extensions


def _resolve(user, task_id: int):
    from apps.tasks.models import Task
    from apps.tasks.services import access

    task = Task.objects.filter(pk=task_id).first()
    if task is None or not access.visible(user, task):
        return None
    return f"Задача №{task.pk} — {task.title}", f"/tasks/{task.pk}/"


def favorite_targets() -> list:
    return [extensions.FavoriteTarget(key="task", title="Задача", resolve=_resolve)]
