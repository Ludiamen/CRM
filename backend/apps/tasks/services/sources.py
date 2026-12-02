"""Источник задачи: предзаполнение, копия текста и аудит (SPEC-024, FR-1029…FR-1032, FR-1036).

Модуль задач не импортирует ленту и мессенджер: провайдеры точек `task_source_seed` и `task_source_brief`
регистрируют сами подсистемы. Каждый провайдер обслуживает свои типы и возвращает `None` для чужих и невидимых
источников; вызов идёт по всем провайдерам до первого непустого результата. Копия текста и адреса становится
обычным содержимым задачи (решение владельца, SPEC-024 п. 8).
"""
from django.conf import settings
from django.db import transaction

from apps.core import extensions
from apps.core.services import audit, pdn_patterns
from apps.tasks.models import TASK_SOURCE_TYPES
from apps.tasks.services import tasks as task_service

TITLE_LIMIT = 300
DESCRIPTION_LIMIT = 10_000
DEFAULT_TITLES = {
    "feed.post": "Задача из записи ленты",
    "feed.comment": "Задача из комментария",
    "im.message": "Задача из сообщения чата",
}
TYPE_TITLES = {
    "feed.post": "Запись ленты",
    "feed.comment": "Комментарий",
    "im.message": "Сообщение чата",
}


class SourceError(Exception):
    """Отказ источника: `code` — код поля, `message` — текст для сотрудника."""

    MESSAGES = {
        "source_type": "Неизвестный тип источника",
        "source_id": "Не указан номер источника",
        "source_unavailable": "Источник удалён или недоступен",
        "source_pdn": "В источнике есть адреса почты или телефоны: задачу из него не поставить",
        "source_too_long": "Адрес источника слишком длинный для описания задачи",
    }

    def __init__(self, code: str):
        self.code = code
        self.field = code if code in ("source_type", "source_id") else "source"
        self.message = self.MESSAGES[code]
        super().__init__(self.message)


def _providers(point: str) -> list:
    return extensions.registered(point)


def seed(actor, source_type: str, source_id):
    """Предзаполнение от подсистемы источника; `None`, если источник не виден или провайдера нет."""
    if source_type not in TASK_SOURCE_TYPES:
        return None
    try:
        source_id = int(source_id)
    except (TypeError, ValueError):
        return None
    if source_id <= 0:
        return None
    for provider in _providers("task_source_seed"):
        result = provider(actor, source_type, source_id)
        if result:
            return result
    return None


def brief(viewer, task):
    """Справка об источнике для карточки: `{"label", "path"}` или `None`, если источник недоступен."""
    if not task.source_type:
        return None
    for provider in _providers("task_source_brief"):
        result = provider(viewer, task)
        if result:
            return result
    return None


def source_label(source_type: str) -> str:
    return TYPE_TITLES.get(source_type, "Источник")


def absolute(path: str) -> str:
    """Абсолютный адрес портала: renderer ленты и чата распознаёт только `http(s)`."""
    if path.startswith(("http://", "https://")):
        return path
    return f"{settings.PORTAL_URL.rstrip('/')}/{path.lstrip('/')}"


def copy_fields(seed: dict) -> tuple[str, str]:
    """Название и описание из предзаполнения: первая строка до 300, адрес и текст до 10 000."""
    title = " ".join(str(seed.get("title") or "").split())
    if not title:
        title = DEFAULT_TITLES.get(seed.get("type", ""), "Задача из источника")
    if len(title) > TITLE_LIMIT:
        title = title[: TITLE_LIMIT - 1].rstrip() + "…"

    url = absolute(str(seed.get("path") or ""))
    if len(url) > DESCRIPTION_LIMIT - 4:
        raise SourceError("source_too_long")
    text = str(seed.get("text") or "").strip()
    description = f"{url}\n\n{text}" if text else url
    if len(description) > DESCRIPTION_LIMIT:
        keep = DESCRIPTION_LIMIT - len(url) - 3
        description = f"{url}\n\n{text[:keep].rstrip()}…"
    return title, description


def pdn_found(*texts) -> bool:
    """Открытые адреса почты или телефоны в копируемом материале (до обрезки)."""
    for text in texts:
        value = str(text or "")
        if pdn_patterns.EMAIL.search(value) or pdn_patterns.PHONE.search(value):
            return True
    return False


def create(actor, source_type: str, source_id, **fields):
    """Создать задачу из источника: одна транзакция, повторная проверка, ПДн, аудит и событие.

    `fields` — обычные поля формы задачи; название и описание по умолчанию берутся из копии источника.
    Отказ не оставляет ни задачи, ни записи аудита источника, ни отметки.
    """
    if source_type not in TASK_SOURCE_TYPES:
        raise SourceError("source_type")
    with transaction.atomic():
        found = seed(actor, source_type, source_id)
        if found is None:
            raise SourceError("source_unavailable")
        if pdn_found(found.get("title"), found.get("text")):
            raise SourceError("source_pdn")
        title, description = copy_fields(found)
        fields.setdefault("title", title)
        fields.setdefault("description", description)
        task = task_service.create(actor, source_type=source_type, source_id=int(source_id), **fields)
        audit.record(
            "tasks.source_created",
            actor=actor,
            object_type="tasks.task",
            object_id=task.pk,
            after={"source_type": source_type, "source_id": int(source_id)},
        )
        from apps.tasks.services import events as task_events

        task_events.source_created(task)
    return task
