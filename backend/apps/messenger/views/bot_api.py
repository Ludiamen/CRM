"""API бота: сообщение и команды (срез 032, T-32014/T-32015; SPEC-032, FR-1177, FR-1178; NFR-850, NFR-855).

PLAN-032 «API бота». Авторизация — заголовок `Authorization: Bearer <токен>` со сверкой SHA-256
(NFR-848), CSRF для этих адресов отключён. Ответы — JSON: `{"id": …}` / `{"name": …}` или
`{"error": "код"}`; ошибки 400/401/403/404/429 не раскрывают чужие чаты (NFR-850): несуществующий
и чужой чат отвечают одинаково. Предел — 60 сообщений в минуту на бота через общий кэш
(`cache.incr`, ключ живёт ~70 с); 429 несёт `Retry-After`. Отправка — `messages.send_as_bot`:
живой кадр сотрудникам идёт существующим механизмом очереди `notify` (NFR-855). Файлы, правка и
удаление не принимаются (FR-1177); команды — имя `[a-z0-9_]{1,32}`, регистрация идемпотентна.
"""
import json

from django.core.cache import cache
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST, require_http_methods

from apps.core.services import crypto
from apps.messenger.models import Bot, Chat
from apps.messenger.services import bot_commands, messages
from apps.messenger.services.errors import MessengerError

RATE_LIMIT = 60                          # сообщений в минуту на бота (FR-1177, NFR-850)
RATE_WINDOW = 70                         # TTL ключа счётчика, чуть больше минуты
RETRY_AFTER = str(RATE_WINDOW)           # заголовок 429: верхняя граница до сброса счётчика
MESSAGE_FIELDS = frozenset({"chat_id", "text", "quote"})
COMMAND_FIELDS = frozenset({"name"})


def _refusal(status: int, code: str) -> JsonResponse:
    """JSON-отказ `{"error": код}` без подробностей (NFR-850)."""
    return JsonResponse({"error": code}, status=status)


def _bot(request):
    """Бот по заголовку `Authorization: Bearer <токен>`: сверка по хэшу SHA-256 (NFR-848);
    удалённый бот и неизвестный токен неотличимы — `None`."""
    header = request.headers.get("Authorization") or ""
    scheme, _, value = header.partition(" ")
    token = value.strip()
    if scheme.strip().lower() != "bearer" or not token:
        return None
    return Bot.objects.filter(deleted_at__isnull=True,
                              token_hash=crypto.link_token_hash(token)).first()


def _body(request) -> dict | None:
    """Тело запроса — объект JSON; битое тело и не-объект — `None`."""
    try:
        data = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _whole(value) -> bool:
    """Целое положительное число, не булево."""
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _message_fields_ok(data: dict) -> bool:
    """Тело сообщения — только `chat_id`, `text` и необязательная `quote`; файлов нет (FR-1177)."""
    if not MESSAGE_FIELDS.issuperset(data):
        return False
    if not _whole(data.get("chat_id")) or not isinstance(data.get("text"), str):
        return False
    quote = data.get("quote")
    return quote is None or _whole(quote)


def _allowed(bot) -> bool:
    """Предел 60 сообщений в минуту на бота (NFR-850): общий кэш, счётчик `incr`, ключ живёт ~70 с."""
    key = f"messenger:bot_rate:{bot.pk}"
    try:
        hits = cache.incr(key)
    except ValueError:
        cache.add(key, 1, RATE_WINDOW)
        hits = 1
    return hits <= RATE_LIMIT


@csrf_exempt
@require_POST
def send_message(request):
    """`POST /api/bots/messages/` — сообщение бота в чат, где он состоит (FR-1177, NFR-850, NFR-855)."""
    bot = _bot(request)
    if bot is None:
        return _refusal(401, "unauthorized")
    if bot.state != Bot.State.ACTIVE:
        return _refusal(403, "forbidden")
    data = _body(request)
    if data is None or not _message_fields_ok(data):
        return _refusal(400, "bad_request")
    chat = Chat.objects.filter(pk=data["chat_id"], bots__bot=bot).first()
    if chat is None:
        return _refusal(404, "not_found")
    if not _allowed(bot):
        response = _refusal(429, "rate_limited")
        response["Retry-After"] = RETRY_AFTER
        return response
    try:
        message = messages.send_as_bot(chat, bot, data["text"], quote=data.get("quote"))
    except MessengerError:
        return _refusal(400, "bad_request")
    return JsonResponse({"id": message.pk})


@csrf_exempt
@require_POST
def register_command(request):
    """`POST /api/bots/commands/` — зарегистрировать имя команды у активного бота (FR-1178)."""
    bot = _bot(request)
    if bot is None:
        return _refusal(401, "unauthorized")
    if bot.state != Bot.State.ACTIVE:
        return _refusal(403, "forbidden")
    data = _body(request)
    if data is None or set(data) != COMMAND_FIELDS:
        return _refusal(400, "bad_request")
    try:
        name = bot_commands.register(bot, data["name"])
    except MessengerError:
        return _refusal(400, "bad_request")
    return JsonResponse({"name": name})


@csrf_exempt
@require_http_methods(["DELETE"])
def remove_command(request, name: str):
    """`DELETE /api/bots/commands/<name>/` — снять регистрацию своей команды (FR-1178)."""
    bot = _bot(request)
    if bot is None:
        return _refusal(401, "unauthorized")
    if bot.state != Bot.State.ACTIVE:
        return _refusal(403, "forbidden")
    try:
        removed = bot_commands.unregister(bot, name)
    except MessengerError:
        return _refusal(400, "bad_request")
    if not removed:
        return _refusal(404, "not_found")
    return JsonResponse({"name": name})
