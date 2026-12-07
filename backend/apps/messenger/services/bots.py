"""Служба чат-ботов: жизненный цикл, токен, проверка адреса (срез 032, T-32003; SPEC-032).

PLAN-032 «Службы мессенджера» → `services/bots.py`. Создание, правка, смена токена, включение,
выключение и мягкое удаление; участие в «Общем чате». Токен — 32 случайных байта
(`crypto.new_link_code`), в базе лежат SHA-256 (`crypto.link_token_hash`) и Fernet-копия
(`crypto.encrypt`), как у одноразовых ссылок ядра. Адрес вебхука проверяется от SSRF при
сохранении и перед каждой отправкой: только `https`, порт 443, без учётных данных, имя
разрешается `socket.getaddrinfo` и все адреса должны быть публичными (NFR-849). Журнал —
`messenger.bot_*` (FR-1185): имя бота и адрес без параметров запроса, без токена и текста.
"""
import ipaddress
import socket
from urllib.parse import urlsplit

from django.db import transaction
from django.utils import timezone

from apps.core.services import audit, crypto
from apps.messenger.models import Bot, BotChat, Chat
from apps.messenger.services.errors import MessengerError

NAME_MAX = 100
OBJECT_TYPE = "messenger.bot"
ENABLED_WORD = "включён"
DISABLED_WORD = "выключен"


def normalize_name(raw) -> str:
    """Имя бота: 1…100 знаков после среза пробелов (FR-1168)."""
    name = (raw or "").strip()
    if not 1 <= len(name) <= NAME_MAX:
        raise MessengerError("bot_name_range", field="name")
    return name


def parse_webhook(url: str):
    """Разбор адреса вебхука без сети (FR-1176): `https`, порт 443 (явный или по умолчанию),
    без учётных данных в имени хоста; битая строка — отказ."""
    raw = (url or "").strip()
    if not raw:
        raise MessengerError("bot_webhook", field="webhook_url")
    try:
        parts = urlsplit(raw)
        port = parts.port
    except ValueError as error:
        raise MessengerError("bot_webhook", field="webhook_url") from error
    if parts.scheme != "https" or not parts.hostname:
        raise MessengerError("bot_webhook", field="webhook_url")
    if parts.username or parts.password:
        raise MessengerError("bot_webhook", field="webhook_url")
    if port not in (None, 443):
        raise MessengerError("bot_webhook", field="webhook_url")
    return parts


def _all_public(host: str) -> bool:
    """Все адреса хоста публичные (NFR-849): имя разрешается заново при каждом вызове; петля,
    частные, link-local, служебные, групповые и неопределённые адресы отклоняются."""
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except (socket.gaierror, OSError):
        return False
    for info in infos:
        try:
            address = ipaddress.ip_address(info[4][0])
        except ValueError:
            return False
        if (address.is_loopback or address.is_private or address.is_link_local
                or address.is_reserved or address.is_multicast or address.is_unspecified):
            return False
    return bool(infos)


def validate_webhook_url(url: str) -> str:
    """Полная проверка адреса при сохранении (FR-1176, NFR-849): разбор плюс публичность всех
    адресов имени; возвращает адрес как есть — параметры запроса остаются его частью."""
    parts = parse_webhook(url)
    if not _all_public(parts.hostname):
        raise MessengerError("bot_webhook_host", field="webhook_url")
    return (url or "").strip()


def check_webhook(bot) -> str:
    """Проверка адреса перед каждой отправкой (план 032, «Вебхук» п. 3): разрешение имени
    свежее, сохранённый адрес проверяется заново."""
    return validate_webhook_url(bot.webhook_url)


def journal_url(url: str) -> str:
    """Адрес для журнала (FR-1185): без параметров запроса и фрагмента."""
    parts = parse_webhook(url)
    return parts._replace(query="", fragment="").geturl()


def _ensure_name_free(name: str, *, exclude_pk=None) -> None:
    """Имя не занято другим неудалённым ботом без учёта регистра (FR-1168)."""
    queryset = Bot.objects.filter(deleted_at__isnull=True, name__iexact=name)
    if exclude_pk is not None:
        queryset = queryset.exclude(pk=exclude_pk)
    if queryset.exists():
        raise MessengerError("bot_name_taken", field="name")


def create(name, webhook_url, actor, *, confirmed: bool = False) -> tuple[Bot, str]:
    """Создать бота (FR-1168): предупреждение о передаче текста должно быть отмечено, имя и
    адрес проверяются, токен выдаётся и показывается один раз; журнал `messenger.bot_created`."""
    clean_name = normalize_name(name)
    if not confirmed:
        raise MessengerError("bot_confirm", field="confirm")
    url = validate_webhook_url(webhook_url)
    _ensure_name_free(clean_name)
    token = crypto.new_link_code()
    now = timezone.now()
    with transaction.atomic():
        bot = Bot.objects.create(
            name=clean_name, webhook_url=url, state=Bot.State.ACTIVE,
            token_hash=crypto.link_token_hash(token), token_encrypted=crypto.encrypt(token),
            created_by=actor, created_at=now, updated_at=now)
        audit.record("messenger.bot_created", actor=actor, object_type=OBJECT_TYPE, object_id=bot.pk,
                     after={"bot_name": clean_name, "webhook_url": journal_url(url)})
    return bot, token


def update(bot, actor, name=None, webhook_url=None) -> Bot:
    """Переименовать или сменить адрес (FR-1168, FR-1185): меняется только изменившееся, имя
    проверяется на уникальность и адрес — на публичность; журнал `messenger.bot_updated`
    «было / стало», адрес — без параметров запроса."""
    changes: dict = {}
    before: dict = {}
    after: dict = {}
    if name is not None:
        clean_name = normalize_name(name)
        if clean_name != bot.name:
            _ensure_name_free(clean_name, exclude_pk=bot.pk)
            changes["name"] = clean_name
            before["bot_name"] = bot.name
            after["bot_name"] = clean_name
    if webhook_url not in (None, ""):
        url = validate_webhook_url(webhook_url)
        if url != bot.webhook_url:
            changes["webhook_url"] = url
            before["webhook_url"] = journal_url(bot.webhook_url)
            after["webhook_url"] = journal_url(url)
    if not changes:
        return bot
    with transaction.atomic():
        Bot.objects.filter(pk=bot.pk).update(updated_at=timezone.now(), **changes)
        audit.record("messenger.bot_updated", actor=actor, object_type=OBJECT_TYPE, object_id=bot.pk,
                     before=before, after=after)
    bot.refresh_from_db()
    return bot


def rotate_token(bot, actor) -> str:
    """Выпустить новый токен (FR-1179): прежний перестаёт сверкаться — хэш и копия заменяются;
    журнал `messenger.bot_token_rotated` без токена. Возвращает открытый токен (показ один раз)."""
    token = crypto.new_link_code()
    with transaction.atomic():
        Bot.objects.filter(pk=bot.pk).update(
            token_hash=crypto.link_token_hash(token), token_encrypted=crypto.encrypt(token),
            updated_at=timezone.now())
        audit.record("messenger.bot_token_rotated", actor=actor, object_type=OBJECT_TYPE, object_id=bot.pk)
    bot.refresh_from_db()
    return token


def set_state(bot, actor, active: bool) -> Bot:
    """Включить или выключить бота (FR-1184): выключение стирает токен, включение его не
    восстанавливает — выдаётся сменой; повторное состояние записи журнала не даёт."""
    active = bool(active)
    if active and bot.deleted_at is not None:
        raise MessengerError("bot_deleted", field="")
    wanted = Bot.State.ACTIVE if active else Bot.State.DISABLED
    if bot.state == wanted:
        return bot
    updates = {"state": wanted, "updated_at": timezone.now()}
    if not active:
        updates["token_hash"] = None
        updates["token_encrypted"] = ""
    with transaction.atomic():
        Bot.objects.filter(pk=bot.pk).update(**updates)
        audit.record("messenger.bot_enabled" if active else "messenger.bot_disabled",
                     actor=actor, object_type=OBJECT_TYPE, object_id=bot.pk,
                     before={"state": DISABLED_WORD if active else ENABLED_WORD},
                     after={"state": ENABLED_WORD if active else DISABLED_WORD})
    bot.refresh_from_db()
    return bot


def delete(bot, actor) -> Bot:
    """Мягкое удаление (FR-1184): `deleted_at` заполняется, имя остаётся в истории, токен
    стирается, состояние — «выключен»; журнал `messenger.bot_deleted` с именем бота."""
    if bot.deleted_at is not None:
        return bot
    now = timezone.now()
    with transaction.atomic():
        Bot.objects.filter(pk=bot.pk).update(deleted_at=now, state=Bot.State.DISABLED,
                                             token_hash=None, token_encrypted="", updated_at=now)
        audit.record("messenger.bot_deleted", actor=actor, object_type=OBJECT_TYPE, object_id=bot.pk,
                     after={"bot_name": bot.name})
    bot.refresh_from_db()
    return bot


def _general_chat() -> Chat:
    """Единственная строка «Общего чата»; создаётся при отсутствии, как в миграции данных 0002."""
    chat, _ = Chat.objects.get_or_create(kind=Chat.Kind.GENERAL,
                                         defaults={"title": "Общий чат", "created_at": timezone.now()})
    return chat


def add_to_general(bot, actor) -> None:
    """Добавить бота в «Общий чат» (FR-1181): строка `BotChat` и запись `messenger.bot_general_added`;
    повторное добавление идемпотентно."""
    chat = _general_chat()
    _, created = BotChat.objects.get_or_create(
        bot=bot, chat=chat, defaults={"added_by": actor, "added_at": timezone.now()})
    if created:
        audit.record("messenger.bot_general_added", actor=actor, object_type=OBJECT_TYPE,
                     object_id=bot.pk, after={"chat_id": chat.pk})


def remove_from_general(bot, actor) -> None:
    """Убрать бота из «Общего чата» (FR-1181): строка снимается, доставка прекращается, история
    остаётся; запись `messenger.bot_general_removed`."""
    chat = Chat.objects.filter(kind=Chat.Kind.GENERAL).first()
    if chat is None:
        return
    removed, _ = BotChat.objects.filter(bot=bot, chat=chat).delete()
    if removed:
        audit.record("messenger.bot_general_removed", actor=actor, object_type=OBJECT_TYPE,
                     object_id=bot.pk, after={"chat_id": chat.pk})
