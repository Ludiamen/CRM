"""Личные напоминания о сообщениях (SPEC-030, FR-1137…FR-1144).

Напоминание ставит участник чата; одно ожидающее на пару «сообщение, сотрудник».
Минутный обход `run` выбирает созревшие строки с ``FOR UPDATE SKIP LOCKED`` и
отправляет каждое в своей транзакции; удалённое сообщение и потеря доступа
отменяют напоминание без уведомления. Текст сообщения в журнал и внешние каналы
не попадает.
"""
import logging
import re
from datetime import timedelta
from typing import NamedTuple
from zoneinfo import ZoneInfo

from django.core.exceptions import PermissionDenied
from django.db import connection, transaction
from django.utils import timezone

from apps.core.extensions import Draft
from apps.core.services import audit
from apps.messenger.models import MessageReminder
from apps.messenger.services import members, page, text
from apps.messenger.services.errors import MessengerError

logger = logging.getLogger("apps.messenger.tasks")

MOSCOW = ZoneInfo("Europe/Moscow")
MIN_AHEAD = timedelta(minutes=1)
MAX_AHEAD = timedelta(days=365)
RUN_LIMIT = 200
SNIPPET_LIMIT = 100
REMINDER_REF = re.compile(r"^messenger\.reminder:([1-9]\d{0,18})$")

# ключ пресета -> (подпись, минут вперёд)
PRESETS = {
    "20m": ("Через 20 минут", 20),
    "1h": ("Через час", 60),
    "3h": ("Через 3 часа", 180),
    "tomorrow": ("Завтра в это же время", 24 * 60),
}

SELECT_DUE_SQL = """
    SELECT id FROM messenger_messagereminder
    WHERE state = 'pending' AND remind_at <= %s
      AND id <> ALL(%s)
    ORDER BY remind_at
    LIMIT 1
    FOR UPDATE SKIP LOCKED
"""


class RunResult(NamedTuple):
    """Итог обхода: число отправленных напоминаний и номера сбойных строк."""

    reminded: int
    failed: list[int]


def preset_moment(key: str, now=None):
    """Момент пресета от ``now``; неизвестный ключ — ``MessengerError``."""
    preset = PRESETS.get(key)
    if preset is None:
        raise MessengerError("reminder_time", "remind_at")
    if now is None:
        now = timezone.now()
    return now + timedelta(minutes=preset[1])


def validate_moment(moment, now=None):
    """Проверить своё время: не раньше минуты и не позже года; наивное — по Москве."""
    if now is None:
        now = timezone.now()
    if moment is None:
        raise MessengerError("reminder_time", "remind_at")
    if timezone.is_naive(moment):
        moment = timezone.make_aware(moment, MOSCOW)
    if moment < now + MIN_AHEAD:
        raise MessengerError("reminder_past", "remind_at")
    if moment > now + MAX_AHEAD:
        raise MessengerError("reminder_far", "remind_at")
    return moment


def set_reminder(message, user, moment):
    """Поставить или заменить ожидающее напоминание; возвращает строку."""
    if not members.is_member(user, message.chat):
        raise PermissionDenied
    if message.is_system or message.deleted_at is not None:
        raise MessengerError("message_missing")
    moment = validate_moment(moment)
    now = timezone.now()
    with transaction.atomic():
        row = (MessageReminder.objects.select_for_update()
               .filter(message=message, user=user, state=MessageReminder.State.PENDING)
               .first())
        if row is None:
            row = MessageReminder.objects.create(
                message=message, user=user, remind_at=moment, state=MessageReminder.State.PENDING,
                created_at=now)
        else:
            row.remind_at = moment
            row.save(update_fields=["remind_at"])
        audit.record(
            "messenger.reminder_created", actor=user, object_type="messenger.message", object_id=message.pk,
            after={"chat_id": message.chat_id, "remind_at": moment.isoformat()})
    return row


def cancel_reminder(message, user) -> bool:
    """Отменить своё ожидающее напоминание; возвращает ``True``, если строка была."""
    if not members.is_member(user, message.chat):
        raise PermissionDenied
    with transaction.atomic():
        row = (MessageReminder.objects.select_for_update()
               .filter(message=message, user=user, state=MessageReminder.State.PENDING)
               .first())
        if row is None:
            return False
        row.state = MessageReminder.State.CANCELLED
        row.save(update_fields=["state"])
    return True


def cancel_for_message(message) -> int:
    """Отменить ожидающие напоминания сообщения (вызывается из ``messages.delete``)."""
    return (MessageReminder.objects
            .filter(message=message, state=MessageReminder.State.PENDING)
            .update(state=MessageReminder.State.CANCELLED))


def pending_for(user, message_ids) -> dict[int, MessageReminder]:
    """Ожидающие напоминания сотрудника по номерам сообщений: один запрос."""
    ids = list(message_ids)
    if not ids:
        return {}
    rows = (MessageReminder.objects
            .filter(user=user, message_id__in=ids, state=MessageReminder.State.PENDING)
            .order_by("remind_at"))
    return {row.message_id: row for row in rows}


def text_for(reminder) -> str:
    """Текст портала: название чата и отрывок сообщения до 100 знаков."""
    title = page.chat_title(reminder.message.chat, reminder.user)
    snippet = text.snippet(reminder.message.text, SNIPPET_LIMIT).strip()
    if snippet:
        return f"Вы просили напомнить о сообщении в чате «{title}»: {snippet}"
    return f"Вы просили напомнить о сообщении в чате «{title}»"


def message_url(reminder) -> str:
    """Действующий адрес сообщения: якорь ``#m<id>`` на странице чата."""
    return f"/messenger/chats/{reminder.message.chat_id}/#m{reminder.message_id}"


def still_relevant(user_id: int, object_ref: str) -> bool:
    """Письмо и сводка идут, пока напоминание отправлено, сообщение живо и чат виден."""
    match = REMINDER_REF.fullmatch(object_ref or "")
    if match is None:
        return False
    row = (MessageReminder.objects
           .filter(pk=int(match.group(1)), user_id=user_id, state=MessageReminder.State.SENT)
           .select_related("message__chat", "user")
           .first())
    if row is None or row.message.deleted_at is not None:
        return False
    return members.is_member(row.user, row.message.chat)


def select_due(now, exclude) -> int | None:
    """Номер одного созревшего напоминания с блокировкой строки (литерал плана)."""
    with connection.cursor() as cursor:
        cursor.execute(SELECT_DUE_SQL, [now, list(exclude)])
        row = cursor.fetchone()
    return row[0] if row else None


def remind_one(reminder_id: int, now) -> bool:
    """Отправить одно напоминание в транзакции выборки; удалённое или недоступное — отменить."""
    row = (MessageReminder.objects
           .select_related("message__chat", "user")
           .filter(pk=reminder_id).first())
    if row is None or row.state != MessageReminder.State.PENDING:
        return False
    if row.message.deleted_at is not None or not members.is_member(row.user, row.message.chat):
        row.state = MessageReminder.State.CANCELLED
        row.save(update_fields=["state"])
        return False

    from apps.notify.services import dispatch

    dispatch.create("messenger.reminder", [Draft(
        user_id=row.user_id,
        text=text_for(row),
        url=message_url(row),
        object_ref=f"messenger.reminder:{row.pk}",
    )])
    row.state = MessageReminder.State.SENT
    row.sent_at = now
    row.save(update_fields=["state", "sent_at"])
    return True


def run(now=None) -> RunResult:
    """Обойти созревшие напоминания: не больше 200 за запуск, сбой не валит задание."""
    if now is None:
        now = timezone.now()

    reminded = 0
    failed: list[int] = []
    exclude: list[int] = []
    handled = 0

    while handled < RUN_LIMIT:
        reminder_id = None
        try:
            with transaction.atomic():
                reminder_id = select_due(now, exclude)
                if reminder_id is None:
                    break
                if remind_one(reminder_id, now):
                    reminded += 1
        except Exception as error:  # noqa: BLE001 — сбой одного напоминания не останавливает обход
            if reminder_id is None:
                logger.error("reminder selection failed: %s", type(error).__name__)
            else:
                logger.error("messenger.reminder failed for reminder %s", reminder_id)
                failed.append(reminder_id)
                exclude.append(reminder_id)
        handled += 1

    return RunResult(reminded, failed)