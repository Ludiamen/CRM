"""События ботам: триггеры, доставки, вебхук и повторы (срез 032, T-32011…T-32013; SPEC-032).

FR-1172…FR-1174, FR-1176, FR-1186; NFR-846…856. `on_message` зовётся `messages.send` после фиксации
сообщения сотрудника: активным ботам чата создаются `BotDelivery`. Личный чат доставляет любое
сообщение сотрудника (`private`); групповой и общий — упоминание `@[b<id>]` (`mention`) или
зарегистрированную команду (`command`, приоритет при совпадении); сообщения ботов и системные
записи не доставляются, выключенные и удалённые боты событий не получают.

Отправка — через `integrations.channel` вне транзакции записи сообщения: взятие под замком,
сеть и запись итога — три коротких шага, как у уведомлений (NFR-847). Перед каждой попыткой адрес
проверяется заново (`bots.check_webhook`, NFR-849), перенаправления не исполняются, таймаут —
10 секунд, тело ответа читается не более 64 КБ и не хранится (FR-1176). Повторы — «сразу, 1 мин,
5 мин, 15 мин, 1 ч», предел 24 часа (FR-1174); `tick` возвращает просроченные `waiting` и снимает
зависшие `sending`; `retention` чистит журнал доставок старше 30 дней (FR-1186). В журнале —
только время, номер попытки, код и класс ошибки: без текста сообщения, токена и адреса (NFR-848).
"""
import datetime
import json
import logging
import urllib.request

import django_rq
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.services import crypto
from apps.integrations import channel
from apps.messenger.models import Bot, BotChat, BotDelivery, Chat
from apps.messenger.services import bot_commands, bots as bot_service, mentions
from apps.messenger.services.errors import MessengerError

log = logging.getLogger(__name__)

SEND_QUEUE = "notify"                 # очередь отправки (план 032, «Вебхук» п. 1)
SEND_TIMEOUT = 120                    # `job_timeout` задания отправки, секунды
WEBHOOK_TIMEOUT = 10                  # таймаут одной попытки, секунды (FR-1176, NFR-846)
RESPONSE_BODY_LIMIT = 64 * 1024       # тело ответа читается не более 64 КБ (FR-1176)
RETRY_DELAYS = (60, 300, 900, 3600)   # секунды после 1…4 попытки (FR-1174)
MAX_ATTEMPTS = len(RETRY_DELAYS) + 1  # «сразу, 1 мин, 5 мин, 15 мин, 1 ч» — пять попыток
MAX_AGE = datetime.timedelta(hours=24)
LEASE_SECONDS = 120
REQUEUE_AFTER_SECONDS = 120
BATCH = 200
RETENTION_DAYS = 30


# --- T-32011: триггеры и создание доставок -----------------------------------------------------------------------

def on_message(message) -> None:
    """Поставить события ботам после фиксации сообщения сотрудника (FR-1172…FR-1174).

    Вызывается из `messages.send` в `transaction.on_commit`, поэтому сеть и очередь не задерживают
    ответ пользователю (NFR-846); сбой постановки не роняет его — предупреждение службы.
    """
    try:
        _fan_out(message)
    except Exception:  # noqa: BLE001 — событие ботам не должно ронять действие сотрудника
        log.warning("События ботам сообщения %s не поставлены", message.pk)


def _fan_out(message) -> None:
    """Активным ботам чата — по одной доставке на пару «бот, сообщение» (NFR-852, NFR-856)."""
    if message.is_system or message.bot_id is not None or message.author_id is None:
        return
    chat = Chat.objects.filter(pk=message.chat_id).first()
    if chat is None:
        return
    bots = list(Bot.objects.filter(chats__chat_id=chat.pk, deleted_at__isnull=True,
                                   state=Bot.State.ACTIVE))
    if not bots:
        return
    now = timezone.now()
    delivery_ids: list[int] = []
    for bot, trigger, command in _plan(chat, message, bots):
        row, created = BotDelivery.objects.get_or_create(
            bot=bot, message=message,
            defaults={"chat": chat, "trigger": trigger, "command": command,
                      "state": BotDelivery.State.WAITING, "due_at": now,
                      "attempts": 0, "log": [], "reason": "", "created_at": now})
        if created:
            delivery_ids.append(row.pk)
    _enqueue(delivery_ids)


def _plan(chat, message, bots) -> list[tuple]:
    """Кому и с каким видом уходит событие: пары (бот, вид, имя команды) (FR-1172)."""
    personal = chat.kind == Chat.Kind.PERSONAL
    command = "" if personal else bot_commands.command_name(message.text)
    registered = bot_commands.registered_bot_ids(bots, command) if command else set()
    _people, _chats, mentioned = mentions.extract(message.text)
    plan: list[tuple] = []
    for bot in bots:
        if personal:
            plan.append((bot, BotDelivery.Trigger.PRIVATE, ""))
        elif command and bot.pk in registered:
            plan.append((bot, BotDelivery.Trigger.COMMAND, command))
        elif bot.pk in mentioned:
            plan.append((bot, BotDelivery.Trigger.MENTION, ""))
    return plan


def _enqueue(delivery_ids) -> None:
    """Поставить `tasks.bots_send` по номерам: первая попытка — сразу (план 032, «Вебхук» п. 1)."""
    from apps.messenger import tasks

    ids = list(dict.fromkeys(delivery_ids))
    if not ids:
        return
    queue = django_rq.get_queue(SEND_QUEUE, commit_mode="auto")
    BotDelivery.objects.filter(pk__in=ids).update(enqueued_at=timezone.now())
    for delivery_id in ids:
        queue.enqueue(tasks.bots_send, delivery_id, job_timeout=SEND_TIMEOUT)


# --- T-32012/T-32013: отправка попытки, состояния, повторы --------------------------------------------------------

def transport(request: urllib.request.Request, timeout: float):
    """Настоящая отправка вебхука: `integrations.channel` без перенаправлений, тело ответа —
    не более 64 КБ (FR-1176). Точка подмены в тестах, как у адаптеров уведомлений."""
    return channel.send(request, timeout, limit=RESPONSE_BODY_LIMIT)


def send(delivery_id) -> str:
    """Отправка одной доставки (FR-1174); итог — `noop` или состояние строки после вызова.

    Три коротких шага с арендой (NFR-847): взятие под замком, сеть вне транзакции, запись итога.
    """
    row = _take(delivery_id)
    if row is None:
        return "noop"
    row = (BotDelivery.objects.select_related("bot", "chat", "message", "message__author")
           .get(pk=row.pk))
    skip = _skip_reason(row)
    if skip is not None:
        return _skip(row, skip)
    token = _open_token(row.bot)
    if token is None:
        return _finish(row.pk, _entry(None, "no_token"), state=BotDelivery.State.FAILED,
                       reason="no_token")
    try:
        bot_service.check_webhook(row.bot)
    except MessengerError:
        return _retry_or_fail(row, _entry(None, "bad_address"), timezone.now())
    body = json.dumps(_payload(row), ensure_ascii=False).encode("utf-8")
    try:
        answer = _post(row, token, body)
    except channel.RetryLater as error:
        return _retry_or_fail(row, _entry(error.code, error.reason or "unavailable"), timezone.now())
    status = answer.status
    if 200 <= status < 300:
        return _finish(row.pk, _entry(status, ""), state=BotDelivery.State.SENT)
    if status == 429 or status >= 500:
        return _retry_or_fail(row, _entry(status, _retry_class(status)), timezone.now())
    reason = "redirect" if 300 <= status < 400 else "bad_status"
    return _finish(row.pk, _entry(status, reason), state=BotDelivery.State.FAILED, reason=reason)


def _take(delivery_id):
    """Короткая транзакция: берёт доставку `waiting` со сроком под замком, `sending` и аренда."""
    now = timezone.now()
    with transaction.atomic():
        row = (BotDelivery.objects.select_for_update(skip_locked=True)
               .filter(pk=delivery_id, state=BotDelivery.State.WAITING, due_at__lte=now).first())
        if row is None:
            return None
        row.state = BotDelivery.State.SENDING
        row.lease_until = now + datetime.timedelta(seconds=LEASE_SECONDS)
        row.save(update_fields=["state", "lease_until"])
        return row


def _skip_reason(row) -> str | None:
    """Причина пропуска без сети (FR-1174, NFR-852): сообщение удалено, бот исчез или вышел из чата."""
    if row.message.deleted_at is not None:
        return "message_deleted"
    if row.bot.deleted_at is not None:
        return "bot_deleted"
    if row.bot.state != Bot.State.ACTIVE:
        return "bot_disabled"
    if not BotChat.objects.filter(bot_id=row.bot_id, chat_id=row.chat_id).exists():
        return "bot_left"
    return None


def _open_token(bot) -> str | None:
    """Открытый токен из шифрованной копии (FR-1179); пусто и нерасшифровываемое — `None`."""
    if not bot.token_encrypted:
        return None
    try:
        return crypto.decrypt(bot.token_encrypted).decode("utf-8")
    except Exception:  # noqa: BLE001 — копия не читается: токена нет, попытки с ним не будет
        return None


def _post(row, token: str, body: bytes):
    """POST JSON на вебхук бота с заголовками `Content-Type`, `X-Bot-Token`, `X-Bot-Delivery` (FR-1175).

    Идёт через `channel.call`: таймаут и сбой сети — `RetryLater` с классом ошибки, без адреса
    и заголовков запроса.
    """
    request = urllib.request.Request(
        row.bot.webhook_url, data=body, method="POST",
        headers={"Content-Type": "application/json",
                 "X-Bot-Token": token,
                 "X-Bot-Delivery": str(row.pk)})
    return channel.call("webhook", transport, request, WEBHOOK_TIMEOUT)


def _payload(row) -> dict:
    """Полезная нагрузка вебхука — ровно поля FR-1175 (NFR-853), из живых строк на момент попытки:
    изменённое сообщение уходит текущим текстом, удалённое до попытки не доходит сюда (план 032,
    «Вебхук» п. 5)."""
    message = row.message
    return {
        "delivery_id": row.pk,
        "event": row.trigger,
        "command": row.command,
        "bot": {"id": row.bot_id, "name": row.bot.name},
        "chat": {"id": row.chat_id, "kind": row.chat.kind, "title": row.chat.title or ""},
        "message": {
            "id": message.pk,
            "text": message.text,
            "created_at": message.created_at.isoformat(),
            "author": {"id": message.author_id, "name": message.author.full_name},
        },
    }


def _skip(row, reason: str) -> str:
    """Проверка не прошла: `skipped` с причиной, аренда снята, сеть не тронута (NFR-852)."""
    with transaction.atomic():
        BotDelivery.objects.filter(pk=row.pk).update(
            state=BotDelivery.State.SKIPPED, reason=reason, lease_until=None)
    return BotDelivery.State.SKIPPED


def _entry(code=None, reason: str = "") -> dict:
    """Заготовка записи журнала: время, код и класс ошибки; номер попытки добавляет `_finish`
    (NFR-848 — без текста сообщения, токена и адреса)."""
    return {"at": timezone.now().isoformat(), "code": code, "reason": reason}


def _finish(row_id, entry, *, state: str, reason: str = "", due_at=None) -> str:
    """Вторая короткая транзакция: запись попытки, `attempts + 1`, аренда снята, итог (NFR-847).

    Для повтора снимается и метка постановки `enqueued_at`, чтобы `bots_tick` вернул строку в
    очередь по сроку.
    """
    with transaction.atomic():
        row = BotDelivery.objects.select_for_update().get(pk=row_id)
        entries = list(row.log or [])
        if entry is not None:
            entries.append({**entry, "attempt": row.attempts + 1})
        row.log = entries
        row.attempts += 1
        row.lease_until = None
        row.state = state
        row.reason = reason
        if state == BotDelivery.State.WAITING:
            row.enqueued_at = None
            row.due_at = due_at
        row.save(update_fields=["log", "attempts", "lease_until", "state", "reason",
                                "due_at", "enqueued_at"])
        return state


def next_due(created_at, attempts: int, now):
    """Срок следующей попытки (FR-1174): лестница 1 мин / 5 мин / 15 мин / 1 ч после попытки;
    `None` — попыток больше нет или срок выйдет за 24 часа с создания строки."""
    attempts = max(int(attempts), 1)
    if attempts >= MAX_ATTEMPTS:
        return None
    due = now + datetime.timedelta(seconds=RETRY_DELAYS[attempts - 1])
    if due > created_at + MAX_AGE:
        return None
    return due


def _retry_or_fail(row, entry, now) -> str:
    """Повтор по лестнице; попыток больше нет или срок за 24 часами — `failed` (FR-1174)."""
    attempts = row.attempts + 1
    due = next_due(row.created_at, attempts, now)
    if due is None:
        reason = "attempts" if attempts >= MAX_ATTEMPTS else "expired"
        return _finish(row.pk, entry, state=BotDelivery.State.FAILED, reason=reason)
    return _finish(row.pk, entry, state=BotDelivery.State.WAITING, due_at=due)


def _retry_class(status: int) -> str:
    """Класс повторяемого ответа: 429 — предел скорости, 5xx — ошибка сервера (FR-1174)."""
    return "rate_limited" if status == 429 else "server_error"


def tick() -> dict:
    """Обход очереди доставок (FR-1174, NFR-856): просроченные `waiting` без живой постановки
    возвращаются в очередь; зависшие `sending` с истёкшей арендой снимаются и снова ждут.

    Возвращает словарь `{"requeued": …, "released": …}`.
    """
    now = timezone.now()
    stale = now - datetime.timedelta(seconds=REQUEUE_AFTER_SECONDS)
    requeued = 0
    while True:
        ids = list(BotDelivery.objects
                   .filter(state=BotDelivery.State.WAITING, due_at__lte=now)
                   .filter(Q(enqueued_at__isnull=True) | Q(enqueued_at__lt=stale))
                   .order_by("pk").values_list("pk", flat=True)[:BATCH])
        if not ids:
            break
        _enqueue(ids)
        requeued += len(ids)
        if len(ids) < BATCH:
            break
    released = 0
    while True:
        ids = list(BotDelivery.objects
                   .filter(state=BotDelivery.State.SENDING, lease_until__lt=now)
                   .order_by("pk").values_list("pk", flat=True)[:BATCH])
        if not ids:
            break
        released += BotDelivery.objects.filter(pk__in=ids, state=BotDelivery.State.SENDING).update(
            state=BotDelivery.State.WAITING, lease_until=None, enqueued_at=None)
        if len(ids) < BATCH:
            break
    return {"requeued": requeued, "released": released}


def retention(now=None) -> int:
    """Ночная очистка журнала доставок (FR-1186): строки старше 30 дней удаляются; сообщения ботов
    живут по общему сроку хранения мессенджера. Возвращает число удалённых строк."""
    moment = timezone.now() if now is None else now
    edge = moment - datetime.timedelta(days=RETENTION_DAYS)
    removed, _ = BotDelivery.objects.filter(created_at__lt=edge).delete()
    return removed
