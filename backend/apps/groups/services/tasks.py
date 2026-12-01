"""Задачи группы для карточки (срез 021; FR-990)."""
from apps.tasks.services import list as task_list


def visible_tasks(viewer, group):
    """Задачи группы, видимые смотрящему; один запрос с условием видимости."""
    return task_list._base(viewer).filter(group=group).order_by("-updated_at", "-pk")


def counts(viewer, group) -> dict:
    rows = visible_tasks(viewer, group)
    return {"total": rows.count()}
