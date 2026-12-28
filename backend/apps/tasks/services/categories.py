"""Справочник категорий задач (срез 009, T-9208; FR-683; CONTRACT-009, 6.2).

Ведёт администратор под `settings.portal`; удаление снимает категорию у задач (`SET_NULL`), задачи остаются.
Новая задача без выбора — «Без категории».
"""
from django.db import transaction
from django.db.models import Max, Q

from apps.tasks.models import TaskCategory
from apps.tasks.services.errors import TasksError

TITLE_MAX = 100
FIXED_KEYS = tuple(TaskCategory.Key.values)


def fixed_categories() -> list[TaskCategory]:
    """Фиксированные категории в установленном порядке ключей (один запрос)."""
    rows = {category.key: category for category in TaskCategory.objects.filter(key__in=FIXED_KEYS)}
    return [rows[key] for key in FIXED_KEYS if key in rows]


def ordered_categories() -> list[TaskCategory]:
    """Фиксированные категории первыми в своём порядке, затем пользовательские по порядку (один запрос)."""
    rows = list(TaskCategory.objects.order_by("position", "pk"))
    fixed = sorted((row for row in rows if row.key in FIXED_KEYS),
                   key=lambda row: FIXED_KEYS.index(row.key))
    custom = [row for row in rows if not row.key]
    return fixed + custom


def all() -> list[TaskCategory]:
    """Все категории: фиксированные в установленном порядке, затем пользовательские."""
    return ordered_categories()


def resolve(value) -> TaskCategory | None:
    """Найти категорию по стабильному ключу (или унаследованному числовому id)."""
    text = str(value or "").strip()
    if text in ("", "none"):
        return None
    category = TaskCategory.objects.filter(key=text).first()
    if category is not None:
        return category
    if text.isdigit():
        return TaskCategory.objects.filter(pk=int(text)).first()
    return None


def value_of(category: TaskCategory | None) -> str:
    if category is None:
        return ""
    return category.key or str(category.pk)


def _clean_title(value) -> str:
    title = (value or "").strip()
    if not 1 <= len(title) <= TITLE_MAX:
        raise TasksError("category_title_range", "title")
    return title


@transaction.atomic
def add(actor, title) -> TaskCategory:
    """Добавить категорию в конец справочника."""
    title = _clean_title(title)
    if TaskCategory.objects.filter(title=title).exists():
        raise TasksError("category_title_taken", "title")
    position = (TaskCategory.objects.aggregate(top=Max("position"))["top"] or 0) + 1
    return TaskCategory.objects.create(title=title, position=position)


@transaction.atomic
def rename(actor, category, title, position=None) -> TaskCategory:
    """Переименовать пользовательскую категорию; системная категория защищена."""
    if category.key:
        raise TasksError("category_fixed", "title")
    title = _clean_title(title)
    if TaskCategory.objects.filter(title=title).exclude(pk=category.pk).exists():
        raise TasksError("category_title_taken", "title")
    category.title = title
    fields = ["title"]
    if position is not None:
        try:
            category.position = max(0, int(position))
            fields.append("position")
        except (TypeError, ValueError):
            pass
    category.save(update_fields=fields)
    return category


@transaction.atomic
def delete(actor, category) -> None:
    """Удалить пользовательскую категорию; системная категория защищена."""
    if category.key:
        raise TasksError("category_fixed", "title")
    category.delete()


@transaction.atomic
def set_for_task(actor, task, category) -> None:
    """Сменить категорию задачи (права полей проверяет служба задач)."""
    from apps.tasks.services import tasks as service

    service.update(actor, task, category=category)