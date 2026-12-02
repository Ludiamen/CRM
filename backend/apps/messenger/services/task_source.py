"""Провайдер источника «мессенджер» для точек задач (SPEC-024, FR-1028…FR-1035).

Доступ проверяется канонической `members.get_chat`; модуль не импортирует `apps.tasks`.
Отметка о задаче — системная запись чата через `messages.send_system` после фиксации задачи.
"""
import logging

from django.conf import settings
from django.http import Http404

from apps.core.models import User
from apps.messenger.models import Message
from apps.messenger.services import members, messages

logger = logging.getLogger(__name__)

MESSAGE_LABEL = "Сообщение чата"


def _message(source_id: int):
    return Message.objects.select_related("chat").filter(pk=source_id).first()


def _first_line(text: str) -> str:
    for line in str(text or "").splitlines():
        line = " ".join(line.split())
        if line:
            return line
    return ""


def _path(chat_id: int, message_id: int) -> str:
    return f"/messenger/chats/{chat_id}/#m{message_id}"


def seed(actor, source_type: str, source_id: int):
    if source_type != "im.message":
        return None
    message = _message(source_id)
    if message is None or message.deleted_at is not None:
        return None
    try:
        members.get_chat(actor, message.chat_id)
    except Http404:
        return None
    return {"type": source_type, "id": message.pk, "title": _first_line(message.text),
            "text": message.text, "path": _path(message.chat_id, message.pk)}


def brief(viewer, task):
    if task.source_type != "im.message":
        return None
    message = _message(task.source_id)
    if message is None or message.deleted_at is not None:
        return None
    try:
        members.get_chat(viewer, message.chat_id)
    except Http404:
        return None
    return {"label": MESSAGE_LABEL, "path": _path(message.chat_id, message.pk)}


def mark(*, source_type, source_id, task_id, author_id, **extra) -> None:
    """Системная запись «Создана задача №N» в чате (FR-1034); ошибка не откатывает задачу."""
    try:
        if source_type != "im.message":
            return
        message = _message(source_id)
        if message is None or message.deleted_at is not None:
            return
        author = User.objects.filter(pk=author_id).first()
        if author is None:
            return
        try:
            members.get_chat(author, message.chat_id)
        except Http404:
            return
        chat = message.chat
        url = f"{settings.PORTAL_URL.rstrip('/')}/tasks/{task_id}/"
        messages.send_system(chat, f"Создана задача №{task_id} — {url}")
    except Exception:  # noqa: BLE001 — отметка не должна ломать создание задачи
        logger.exception("Отметка о задаче из чата не создана (задача %s)", task_id)


def register() -> None:
    from apps.core import extensions

    extensions.register("task_source_seed", seed)
    extensions.register("task_source_brief", brief)
