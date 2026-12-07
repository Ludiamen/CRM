"""T-32014/T-32015: API бота — отправка сообщений и регистрация команд (SPEC-032, FR-1177, FR-1178; NFR-850, NFR-855).

План 032: «API бота» → `views/bot_api.py` и `services/bot_commands.py`. `POST /api/bots/messages/`
с заголовком `Authorization: Bearer <токен>` пишет в чат, где стоит `BotChat` бота, и только пока бот
активен; текст до 4 000 знаков, необязательная цитата этого чата, файлов нет; предел — 60 сообщений
в минуту на бота с ответом 429 и `Retry-After`. Команды: `POST /api/bots/commands/` и
`DELETE /api/bots/commands/<name>/`, имя `[a-z0-9_]{1,32}`, регистрация идемпотентна; маршрут `/имя`
замыкается на регистрацию — после снятия команда никому не уходит.

Ошибки 400/401/403/404/429 — JSON `{"error": "код"}` без раскрытия чужих чатов: несуществующий и
чужой чат отвечают одинаково. Токены создаются службой ботов с подменой разрешения имени
(`socket.getaddrinfo`), сеть не зовётся; сообщений и живых кадров хватает без внешних вызовов.
Живой кадр проверяется шпионом слоя после `run_jobs` (существующий механизм `messages.send_as_bot`).
Код среза на уровне модуля не импортируется: модели — `support.model`, службы — внутри функций.
"""
import json
import socket

import pytest
from django.utils import timezone

from tests import support
from tests import support_messenger as messenger

pytestmark = pytest.mark.django_db

PUBLIC = "93.184.216.34"
HOOK = "https://bots.example.com/hook"
MESSAGES_URL = "/api/bots/messages/"
COMMANDS_URL = "/api/bots/commands/"
RATE_LIMIT = 60
_names = iter(f"Робот API {number}" for number in range(1, 1000))


# --- помощники только этого файла (общие помощники среза не правятся) --------------------------------------------

def _resolve(monkeypatch, addresses=(PUBLIC,)):
    """Подмена разрешения имени вебхука (как test_bots_access.py); сеть не зовётся.

    Подменяется только имя вебхука: служебные имена (Valkey кэша и очередей) по-прежнему
    разрешаются по-настоящему, иначе глобальная подмена `socket.getaddrinfo` закроет тесту
    доступ к кэшу предела и живому кадру.
    """
    from apps.messenger.services import bots as bot_service

    real = socket.getaddrinfo

    def fake(host, port, *args, **kwargs):
        if host != "bots.example.com":
            return real(host, port, *args, **kwargs)
        if isinstance(addresses, Exception):
            raise addresses
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (addr, port))
                for addr in addresses]

    monkeypatch.setattr(bot_service.socket, "getaddrinfo", fake)


def _bot(monkeypatch, *, state="active", name=None):
    """Бот службой `bots.create` с подменённым публичным именем; возвращает (бот, токен).

    Состояние меняется прямой записью: служба при выключении стирает токен (FR-1179), а для проверки
    403 нужен бот с действующим токеном и выключенным состоянием.
    """
    from apps.messenger.services import bots as bot_service

    _resolve(monkeypatch)
    bot, token = bot_service.create(name or next(_names), HOOK, support.make_employee(), confirmed=True)
    if state != "active":
        support.model("messenger.Bot").objects.filter(pk=bot.pk).update(state=state)
    return bot, token


def _bearer(token) -> dict:
    return {"HTTP_AUTHORIZATION": f"Bearer {token}"}


def _client(**extra):
    return support.make_client(**extra)


def _post(url, payload, token=None, *, client=None, raw=None, **extra):
    """POST JSON в API бота; `raw` — тело как есть (для битого JSON)."""
    caller = client or _client()
    body = raw if raw is not None else json.dumps(payload)
    headers = _bearer(token) if token is not None else {}
    return caller.post(url, data=body, content_type="application/json", **headers, **extra)


def _delete(url, token=None, *, client=None, **extra):
    """DELETE в API бота."""
    caller = client or _client()
    headers = _bearer(token) if token is not None else {}
    return caller.delete(url, **headers, **extra)


def _add(chat, bot, *, actor=None):
    """Строка `BotChat`: бот в чате, добавивший — создатель чата или переданный сотрудник."""
    if actor is None:
        actor = chat.created_by or support.make_employee()
    return support.model("messenger.BotChat").objects.create(
        bot=bot, chat=chat, added_by=actor, added_at=timezone.now())


def _stage(monkeypatch, *, name=None):
    """Групповой чат с ботом: (автор, чат, бот, токен)."""
    author = messenger.make_user(full_name="Автор API")
    chat = messenger.group(author, [], title="Группа API")
    bot, token = _bot(monkeypatch, name=name)
    _add(chat, bot)
    return author, chat, bot, token


def _captured():
    """on_commit исполняется сразу — как фикстура `django_capture_on_commit_callbacks(execute=True)`."""
    from django.db import DEFAULT_DB_ALIAS
    from django.test import TestCase

    return TestCase.captureOnCommitCallbacks(using=DEFAULT_DB_ALIAS, execute=True)


def _deliveries():
    return list(support.model("messenger.BotDelivery").objects.order_by("id"))


def _error(response) -> dict:
    return json.loads(response.content)


# --- T-32014: токен, чат, тело (FR-1177, NFR-850) ------------------------------------------------------------------

@pytest.mark.parametrize("header", ["", "Token abc", "Bearer", "Basic dXNlcg=="])
def test_message_rejects_malformed_authorization(monkeypatch, header):
    """NFR-850: без заголовка и с неверной схемой — 401 `unauthorized`, сообщение не создаётся."""
    _bot(monkeypatch)
    response = _client().post(MESSAGES_URL, data="{}", content_type="application/json",
                              HTTP_AUTHORIZATION=header)
    assert response.status_code == 401
    assert _error(response) == {"error": "unauthorized"}
    assert support.model("messenger.Message").objects.count() == 0


def test_message_rejects_unknown_token(monkeypatch):
    """NFR-850: несуществующий токен — 401; чужие чаты при этом не раскрываются."""
    _bot(monkeypatch)
    from apps.core.services import crypto

    response = _post(MESSAGES_URL, {"chat_id": 1, "text": "Ответ"}, crypto.new_link_code())
    assert response.status_code == 401
    assert _error(response) == {"error": "unauthorized"}


def test_message_disabled_bot_is_forbidden(monkeypatch):
    """FR-1177: выключенный бот с ещё действующим токеном — 403 `forbidden`, сообщения нет."""
    bot, token = _bot(monkeypatch, state="disabled", name="Выключенный API")
    response = _post(MESSAGES_URL, {"chat_id": bot.pk, "text": "Ответ"}, token)
    assert response.status_code == 403
    assert _error(response) == {"error": "forbidden"}
    assert support.model("messenger.Message").objects.count() == 0


def test_message_requires_own_chat_membership(monkeypatch):
    """FR-1177, NFR-850: писать можно только в чат со своей строкой `BotChat`; чужой и
    несуществующий чат отвечают одинаковым 404 `not_found`."""
    author, chat, bot, token = _stage(monkeypatch)
    foreign = messenger.group(author, [], title="Чужая группа")

    own = _post(MESSAGES_URL, {"chat_id": chat.pk, "text": "Ответ"}, token)
    denied = _post(MESSAGES_URL, {"chat_id": foreign.pk, "text": "Ответ"}, token)
    missing = _post(MESSAGES_URL, {"chat_id": 999999999, "text": "Ответ"}, token)

    assert own.status_code == 200
    assert denied.status_code == missing.status_code == 404
    assert _error(denied) == _error(missing) == {"error": "not_found"}


def test_message_rejects_bad_payload(monkeypatch):
    """FR-1177: неверное тело — 400 `bad_request`, сообщение не создаётся; файлы не принимаются."""
    author, chat, bot, token = _stage(monkeypatch)
    bad_bodies = [
        {"chat_id": "12", "text": "Ответ"},                       # номер чата строкой
        {"text": "Ответ"},                                        # нет чата
        {"chat_id": chat.pk},                                     # нет текста
        {"chat_id": chat.pk, "text": 7},                          # текст не строка
        {"chat_id": chat.pk, "text": "Ответ", "quote": "9"},      # цитата строкой
        {"chat_id": chat.pk, "text": "Ответ", "files": [1]},      # файлы (FR-1177)
        {"chat_id": chat.pk, "text": "Ответ", "extra": 1},        # неизвестное поле
        [1, 2],                                                   # тело не объект
    ]
    for payload in bad_bodies:
        response = _post(MESSAGES_URL, payload, token)
        assert response.status_code == 400, f"тело {payload!r} не отклонено"
        assert _error(response) == {"error": "bad_request"}
    broken = _post(MESSAGES_URL, None, token, raw="не json")
    assert broken.status_code == 400
    assert _error(broken) == {"error": "bad_request"}
    assert support.model("messenger.Message").objects.filter(chat=chat).count() == 0


@pytest.mark.parametrize("text, code_note", [
    ("", "пустой текст"),
    ("   ", "пробельный текст"),
    ("ы" * 4001, "длиннее 4 000 знаков"),
])
def test_message_rejects_wrong_text(monkeypatch, text, code_note):
    """FR-1177: пределы текста — 1…4 000 знаков после среза пробелов; отказ 400."""
    author, chat, bot, token = _stage(monkeypatch)
    response = _post(MESSAGES_URL, {"chat_id": chat.pk, "text": text}, token)
    assert response.status_code == 400, code_note
    assert _error(response) == {"error": "bad_request"}


def test_message_quote_of_own_chat_only(monkeypatch):
    """FR-1177: цитата — необязательное сообщение этого же чата; чужая — 400 без записи."""
    author, chat, bot, token = _stage(monkeypatch)
    other = messenger.group(author, [], title="Чужой чат цитаты")
    quoted = messenger.post(chat, author, "Вопрос сотрудника")
    foreign = messenger.post(other, author, "Чужое сообщение")

    accepted = _post(MESSAGES_URL, {"chat_id": chat.pk, "text": "Ответ", "quote": quoted.pk}, token)
    refused = _post(MESSAGES_URL, {"chat_id": chat.pk, "text": "Ответ", "quote": foreign.pk}, token)

    assert accepted.status_code == 200
    message = support.model("messenger.Message").objects.get(pk=_error(accepted)["id"])
    assert message.quote_id == quoted.pk
    assert refused.status_code == 400
    assert _error(refused) == {"error": "bad_request"}


def test_message_creates_bot_message_and_live_frame(monkeypatch, django_capture_on_commit_callbacks):
    """FR-1177, NFR-855: ответ `{"id": …}`; сообщение с автором-ботом уходит живым кадром
    сотрудникам чата не позднее постановки в очередь `notify` (существующий механизм ≤ 2 с)."""
    author, chat, bot, token = _stage(monkeypatch, name="Робот Отвечающий")

    with messenger.layer_spy() as spy:
        with django_capture_on_commit_callbacks(execute=True):
            response = _post(MESSAGES_URL, {"chat_id": chat.pk, "text": "Ответ бота"}, token)
        messenger.run_jobs("notify")

    assert response.status_code == 200
    body = _error(response)
    message = support.model("messenger.Message").objects.get(pk=body["id"])
    assert (message.bot_id, message.author_id, message.text, message.quote_id) == \
        (bot.pk, None, "Ответ бота", None)
    assert f"messenger.u.{author.user.pk}" in spy.by_group, "живой кадр не ушёл сотруднику чата"
    events = [payload for _group, payload in spy.calls
              if isinstance(payload, dict) and payload.get("type") == "messenger.event"]
    assert events, "нет кадра messenger.event"
    frames = "".join(events[0]["variants"].values())
    assert "Робот Отвечающий" in frames and "бот" in frames, "в кадре нет имени и пометки бота"


def test_message_csrf_exempt_for_bot_api(monkeypatch):
    """FR-1177 (план 032, «API бота»): CSRF отключён для адресов API бота — запрос с проверкой CSRF
    и без токена формы проходит."""
    author, chat, bot, token = _stage(monkeypatch)
    strict = _client(enforce_csrf_checks=True)

    response = _post(MESSAGES_URL, {"chat_id": chat.pk, "text": "Без CSRF"}, token, client=strict)

    assert response.status_code == 200, "CSRF заблокировал запрос API бота"


def test_message_rate_limit_sixty_per_minute(monkeypatch):
    """FR-1177, NFR-850: предел — 60 сообщений в минуту на бота: первые 60 проходят, 61-й — 429
    `rate_limited` с заголовком `Retry-After`."""
    author, chat, bot, token = _stage(monkeypatch)

    for number in range(RATE_LIMIT):
        response = _post(MESSAGES_URL, {"chat_id": chat.pk, "text": f"Ответ {number}"}, token)
        assert response.status_code == 200, f"сообщение {number} не прошло"
    refused = _post(MESSAGES_URL, {"chat_id": chat.pk, "text": "Лишний"}, token)

    assert refused.status_code == 429
    assert _error(refused) == {"error": "rate_limited"}
    assert refused.get("Retry-After"), "нет заголовка Retry-After"
    assert int(refused["Retry-After"]) >= 60
    assert support.model("messenger.Message").objects.filter(chat=chat).count() == RATE_LIMIT


# --- T-32015: команды (FR-1173, FR-1178) --------------------------------------------------------------------------

def test_command_registration_is_idempotent(monkeypatch):
    """FR-1178: регистрация имени — ответ `{"name": …}`; повторная регистрация не создаёт второй
    строки и отвечает тем же."""
    bot, token = _bot(monkeypatch)

    first = _post(COMMANDS_URL, {"name": "help"}, token)
    again = _post(COMMANDS_URL, {"name": "help"}, token)

    assert first.status_code == again.status_code == 200
    assert _error(first) == _error(again) == {"name": "help"}
    assert support.model("messenger.BotCommand").objects.filter(bot=bot).count() == 1


@pytest.mark.parametrize("name", ["Help", "привет", "", "a" * 33, "a-b", "a b", "/help", 7, None])
def test_command_rejects_wrong_names(monkeypatch, name):
    """FR-1178: имя — строго `[a-z0-9_]{1,32}` в нижнем регистре; неверное — 400, строки нет."""
    bot, token = _bot(monkeypatch)

    response = _post(COMMANDS_URL, {"name": name}, token)

    assert response.status_code == 400
    assert _error(response) == {"error": "bad_request"}
    assert support.model("messenger.BotCommand").objects.filter(bot=bot).count() == 0


def test_command_delete_own_registration_only(monkeypatch):
    """FR-1178: удаление снимает только свою команду: чужой бот с тем же именем получает 404,
    свой — `{"name": …}`; повторное удаление — 404."""
    first, first_token = _bot(monkeypatch, name="Первый Командный")
    second, second_token = _bot(monkeypatch, name="Второй Командный")
    assert _post(COMMANDS_URL, {"name": "help"}, first_token).status_code == 200

    stranger = _delete(f"{COMMANDS_URL}help/", second_token)
    assert stranger.status_code == 404
    assert support.model("messenger.BotCommand").objects.filter(bot=first, name="help").count() == 1

    own = _delete(f"{COMMANDS_URL}help/", first_token)
    assert own.status_code == 200
    assert _error(own) == {"name": "help"}
    assert support.model("messenger.BotCommand").objects.filter(bot=first).count() == 0

    repeat = _delete(f"{COMMANDS_URL}help/", first_token)
    assert repeat.status_code == 404


def test_commands_endpoints_require_active_bot(monkeypatch):
    """NFR-850: команды без токена — 401, выключенному боту — 403."""
    bot, token = _bot(monkeypatch, name="Командный Без Токена")
    off, off_token = _bot(monkeypatch, state="disabled", name="Выключенный Командный")

    assert _post(COMMANDS_URL, {"name": "help"}).status_code == 401
    assert _delete(f"{COMMANDS_URL}help/").status_code == 401
    assert _post(COMMANDS_URL, {"name": "help"}, off_token).status_code == 403
    assert _delete(f"{COMMANDS_URL}help/", off_token).status_code == 403
    assert _post(COMMANDS_URL, {"name": "help"}, token).status_code == 200


def test_command_routes_message_through_on_message(monkeypatch):
    """FR-1173, FR-1178: сообщение `/help` уходит зарегистрировавшему боту доставкой вида
    `command`; после снятия регистрации та же команда никому не уходит (T-32011 вместе с API)."""
    author, chat, bot, token = _stage(monkeypatch, name="Робот Маршрутный")
    assert _post(COMMANDS_URL, {"name": "help"}, token).status_code == 200

    from apps.messenger.services import messages

    with _captured():
        messages.send(chat, author.user, "/help аргументы")

    rows = _deliveries()
    assert [(row.bot_id, row.trigger, row.command) for row in rows] == [(bot.pk, "command", "help")]

    assert _delete(f"{COMMANDS_URL}help/", token).status_code == 200
    with _captured():
        messages.send(chat, author.user, "/help ещё раз")

    assert _deliveries() == rows, "после снятия регистрации команда снова ушла"
