"""T-32011…T-32013: доставка событий ботам — триггеры, вебхук, повторы (SPEC-032, FR-1172…FR-1174, FR-1176, FR-1186; NFR-846…856).

План 032: «Службы мессенджера» → `services/bot_messages.py` (триггеры, полезная нагрузка, отправка,
состояния и повтор) и «Вебхук» (очередь с арендой). Триггеры: личный чат — любое сообщение сотрудника;
групповой и общий — упоминание `@[b<id>]` или зарегистрированная команда; при совпадении вид — `command`;
сообщения ботов и системные записи не доставляются; одна доставка на пару «бот, сообщение».

Отправка идёт через `integrations.channel` без перенаправлений: перед каждой попыткой адрес
проверяется заново (`bots.check_webhook`), таймаут 10 с, тело ответа не более 64 КБ и не хранится.
Повторы — «сразу, 1 мин, 5 мин, 15 мин, 1 ч», предел 24 часа; `bots_tick` возвращает просроченные
`waiting` и снимает зависшие `sending`; `bots_retention` удаляет доставки старше 30 дней.

HTTP-вызовы — подменой точки `transport` модуля службы и подменой разрешения имени вебхука
(`socket.getaddrinfo`): сеть не зовётся. Токены ботов создаются `crypto.new_link_code()`, литералов
нет; текст сообщений, токен и адрес в журнал доставок не попадают. Код среза на уровне модуля не
импортируется (правила тестов срезов): модели — `support.model`, службы — внутри функций.
"""
import datetime
import json
import socket
import urllib.request
from datetime import timedelta

import pytest
from django.utils import timezone

from tests import support
from tests import support_messenger as messenger

pytestmark = pytest.mark.django_db

PUBLIC = "93.184.216.34"
HOOK = "https://bots.example.com/hook"
ATTEMPT_DELAYS = (60, 300, 900, 3600)   # FR-1174: повтор через 1 мин, 5 мин, 15 мин и 1 ч
LOG_KEYS = {"at", "attempt", "code", "reason"}   # запись журнала доставки: только время, номер, код и класс
_names = iter(f"Робот Дежурный {number}" for number in range(1, 1000))


# --- помощники только этого файла (общие помощники среза не правятся) --------------------------------------------

def _resolve(monkeypatch, addresses=(PUBLIC,)):
    """Подмена разрешения имени вебхука в службе ботов (как test_bots_access.py); сеть не зовётся.

    Подменяется только имя вебхука: служебные имена (Valkey очередей и кэша) по-прежнему
    разрешаются по-настоящему, иначе глобальная подмена `socket.getaddrinfo` закроет тесту
    доступ к очереди.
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


def _bot(name=None, *, state="active", deleted=False, hook=HOOK):
    """Строка бота с настоящим токеном: 32 байта `crypto.new_link_code`, в базе — SHA-256 и Fernet-копия.

    Возвращает (бот, токен); токен дальше уходит заголовком вебхука и в проверки отсутствия в журнале.
    """
    from django.utils import timezone

    from apps.core.services import crypto

    token = crypto.new_link_code()
    now = timezone.now()
    row = support.model("messenger.Bot").objects.create(
        name=name or next(_names), webhook_url=hook, state=state,
        token_hash=crypto.link_token_hash(token), token_encrypted=crypto.encrypt(token),
        created_by=support.make_employee(), created_at=now, updated_at=now,
        deleted_at=now if deleted else None)
    return row, token


def _add(chat, bot, *, actor=None):
    """Строка `BotChat`: бот в чате, добавивший — создатель чата или переданный сотрудник."""
    from django.utils import timezone

    if actor is None:
        actor = chat.created_by or support.make_employee()
    return support.model("messenger.BotChat").objects.create(
        bot=bot, chat=chat, added_by=actor, added_at=timezone.now())


def _command(bot, name="help"):
    """Строка `BotCommand` прямой записью: имя без слэша, нижний регистр (T-32015 ещё не обязан)."""
    return support.model("messenger.BotCommand").objects.create(bot=bot, name=name, created_at=timezone.now())


def _captured():
    """on_commit исполняется сразу — как фикстура `django_capture_on_commit_callbacks(execute=True)`."""
    from django.db import DEFAULT_DB_ALIAS
    from django.test import TestCase

    return TestCase.captureOnCommitCallbacks(using=DEFAULT_DB_ALIAS, execute=True)


def _send(chat, author, text):
    """`messages.send` с исполнением on_commit: доставки ботам создаются после фиксации (T-32011)."""
    from apps.messenger.services import messages

    with _captured():
        return messages.send(chat, getattr(author, "user", author), text)


def _run() -> int:
    """Очередь `notify` синхронно; кадры перехватывает шпион слоя, внешней сети нет."""
    with messenger.layer_spy():
        return messenger.run_jobs("notify")


def _rows(*, message=None, bot=None):
    """Доставки среза по порядку; фильтры — сообщение и бот."""
    query = support.model("messenger.BotDelivery").objects.all()
    if message is not None:
        query = query.filter(message=message)
    if bot is not None:
        query = query.filter(bot=bot)
    return list(query.order_by("id"))


def _queued(name: str) -> list:
    """Задания очереди `notify` с `func_name == "apps.messenger.tasks.<name>"`."""
    import django_rq

    return [job for job in django_rq.get_queue("notify").jobs
            if job.func_name == f"apps.messenger.tasks.{name}"]


class _Hook:
    """Подмена транспорта вебхука: помнит запросы, отвечает `answer` или поднимает `raises`."""

    def __init__(self, answer=None, raises=None):
        self.calls: list[tuple] = []
        self._answer = answer
        self._raises = raises

    def __call__(self, request, timeout):
        self.calls.append((request, timeout))
        if self._raises is not None:
            raise self._raises
        return self._answer


def _hook(monkeypatch, status=200, *, raises=None):
    """Транспорт вебхука подменён: ответ `status` или сбой `raises`; возвращает объект с вызовами."""
    from apps.integrations import channel

    from apps.messenger.services import bot_messages

    fake = _Hook(channel.Response(status, {}, b""), raises)
    monkeypatch.setattr(bot_messages, "transport", fake)
    return fake


def _spy_check(monkeypatch) -> list:
    """Счёт вызовов `bots.check_webhook` (проверка адреса перед каждой попыткой, NFR-849)."""
    from apps.messenger.services import bots as bot_service

    calls: list[int] = []
    real = bot_service.check_webhook

    def wrapped(bot):
        calls.append(bot.pk)
        return real(bot)

    monkeypatch.setattr(bot_service, "check_webhook", wrapped)
    return calls


def _stage(monkeypatch, *, addresses=(PUBLIC,)):
    """Групповой чат с активным ботом и подмены сети: (автор, чат, бот, токен)."""
    _resolve(monkeypatch, addresses)
    author = messenger.make_user(full_name="Автор Сцены")
    chat = messenger.group(author, [], title="Группа Сцены")
    bot, token = _bot()
    _add(chat, bot)
    return author, chat, bot, token


def _tick() -> dict:
    from apps.messenger import tasks

    return tasks.bots_tick()


def _retention(now=None) -> int:
    from apps.messenger import tasks

    return tasks.bots_retention(now)


def _row(bot, chat, message, *, state="waiting", due_at=None, enqueued_at=None, lease_until=None,
         attempts=0, created_at=None):
    """Строка `BotDelivery` прямой записью — для проверок очереди без пути отправки."""
    return support.model("messenger.BotDelivery").objects.create(
        bot=bot, chat=chat, message=message, trigger="mention", command="", state=state,
        due_at=due_at, enqueued_at=enqueued_at, lease_until=lease_until, attempts=attempts,
        log=[], reason="", created_at=created_at or timezone.now())


# --- T-32011: триггеры (FR-1172) ---------------------------------------------------------------------------------

def test_personal_message_creates_private_delivery_and_immediate_job():
    """FR-1172: личное сообщение сотрудника боту — доставка вида `private`; первая попытка ставится
    сразу: строка `waiting` со сроком «сейчас» и задание `bots_send` в очереди `notify`."""
    author = messenger.make_user(full_name="Автор Личного")
    bot, _ = _bot()
    from apps.messenger.services import chats as chat_service

    chat = chat_service.personal_bot(author.user, bot)

    message = _send(chat, author, "Привет, робот")

    rows = _rows()
    assert len(rows) == 1, "личное сообщение не создало доставку"
    row = rows[0]
    assert (row.bot_id, row.chat_id, row.message_id) == (bot.pk, chat.pk, message.pk)
    assert (row.trigger, row.command) == ("private", "")
    assert (row.state, row.attempts, row.log) == ("waiting", 0, [])
    assert row.due_at is not None, "первая попытка не запланирована на сейчас"
    assert row.enqueued_at is not None, "задание не отмечено поставленным"
    jobs = _queued("bots_send")
    assert len(jobs) == 1, "задание bots_send не встало в очередь notify"
    assert jobs[0].timeout == 120, "job_timeout задания отправки — 120 секунд"


def test_group_mention_delivers_only_to_mentioned_bot():
    """FR-1172 (сценарий 3.1, 3.2): упоминание `@[b<id>]` в групповом чате — одна доставка упомянутому
    боту, второму боту чата — ничего; сообщение без маркера доставок не создаёт."""
    author = messenger.make_user(full_name="Автор Упоминания")
    chat = messenger.group(author, [], title="Группа с ботами")
    first, _ = _bot()
    second, _ = _bot()
    _add(chat, first)
    _add(chat, second)

    marked = _send(chat, author, f"Справку, пожалуйста @[b{first.pk}]")
    plain = _send(chat, author, "Сообщение без маркера")

    assert [row.bot_id for row in _rows()] == [first.pk], "доставка ушла не только упомянутому боту"
    assert _rows(message=marked)[0].trigger == "mention"
    assert _rows(message=plain) == [], "сообщение без маркера создало доставку"


def test_general_chat_mention_creates_delivery():
    """FR-1172 (сценарий 5.2): в «Общем чате» упоминание бота создаёт доставку."""
    author = messenger.make_user(full_name="Автор Общего")
    chat = messenger.general()
    bot, _ = _bot()
    _add(chat, bot)

    message = _send(chat, author, f"@[b{bot.pk}] вопрос общего чата")

    assert [(row.bot_id, row.trigger) for row in _rows(message=message)] == [(bot.pk, "mention")]


def test_command_routes_only_to_registered_bot():
    """FR-1173 (сценарий 4.1, 4.2): `/help` уходит ботам чата, зарегистрировавшим имя, с видом
    `command` и именем команды; незарегистрированное имя не уходит никому."""
    author = messenger.make_user(full_name="Автор Команды")
    chat = messenger.group(author, [], title="Группа команд")
    first, _ = _bot()
    second, _ = _bot()
    _add(chat, first)
    _add(chat, second)
    _command(first, "help")

    message = _send(chat, author, "/help аргументы")
    unknown = _send(chat, author, "/unknown команда")

    assert [(row.bot_id, row.trigger, row.command) for row in _rows(message=message)] == \
        [(first.pk, "command", "help")]
    assert _rows(message=unknown) == [], "незарегистрированная команда ушла боту"


def test_command_wins_over_mention_one_delivery():
    """FR-1172 (сценарий 4.4): сообщение и упоминает бота, и начинается с его команды — одна
    доставка вида `command`."""
    author = messenger.make_user(full_name="Автор Приоритета")
    chat = messenger.group(author, [], title="Группа приоритета")
    bot, _ = _bot()
    _add(chat, bot)
    _command(bot, "help")

    message = _send(chat, author, f"/help @[b{bot.pk}]")

    rows = _rows(message=message)
    assert len(rows) == 1, "упоминание и команда создали две доставки"
    assert (rows[0].trigger, rows[0].command) == ("command", "help")


def test_bot_and_system_messages_create_no_deliveries():
    """FR-1172: сообщения ботов и системные записи событиями ботам не становятся — даже в чате с ботом."""
    author = messenger.make_user(full_name="Автор Тишины")
    chat = messenger.group(author, [], title="Группа тишины")
    bot, _ = _bot()
    _add(chat, bot)

    from apps.messenger.services import messages

    with _captured():
        messages.send_as_bot(chat, bot, "Ответ бота")
        messages.send_system(chat, "Служебная запись")

    assert _rows() == [], "сообщение бота или системная запись создали доставку"


def test_disabled_and_deleted_bots_get_no_deliveries():
    """FR-1172, FR-1184: выключенный и удалённый боты событий не получают, даже упомянутые."""
    author = messenger.make_user(full_name="Автор Выключенных")
    chat = messenger.group(author, [], title="Группа выключенных")
    off, _ = _bot(state="disabled")
    gone, _ = _bot(deleted=True)
    _add(chat, off)
    _add(chat, gone)

    _send(chat, author, f"@[b{off.pk}] @[b{gone.pk}] вопрос")

    assert _rows() == [], "выключенный или удалённый бот получил доставку"


def test_on_message_repeated_keeps_single_delivery():
    """FR-1172: уникальность (бот, сообщение) — повторный вызов `on_message` не создаёт вторую строку
    и не поднимает отказ (NFR-852, NFR-856)."""
    author = messenger.make_user(full_name="Автор Повтора")
    chat = messenger.group(author, [], title="Группа повтора")
    bot, _ = _bot()
    _add(chat, bot)

    message = _send(chat, author, f"@[b{bot.pk}] вопрос")
    from apps.messenger.services import bot_messages

    bot_messages.on_message(message)

    assert len(_rows()) == 1


# --- T-32012: полезная нагрузка, заголовки, успех (FR-1175, FR-1176, NFR-846, NFR-853) ---------------------------

def test_webhook_payload_headers_and_success(monkeypatch):
    """FR-1175, FR-1176: POST JSON на адрес бота с заголовками `Content-Type`, `X-Bot-Token`
    (расшифрованная копия) и `X-Bot-Delivery`; таймаут 10 с; полезная нагрузка — ровно поля
    FR-1175 без вложений, цитаты и списка участников; 2xx — `sent`."""
    author, chat, bot, token = _stage(monkeypatch)
    fake = _hook(monkeypatch, 200)

    message = _send(chat, author, f"Вопрос @[b{bot.pk}] по графику")
    _run()

    row = _rows()[0]
    assert (row.state, row.attempts, row.reason) == ("sent", 1, "")
    assert [entry["code"] for entry in row.log] == [200], "в журнале нет записи об успехе"
    assert len(fake.calls) == 1, "попытка отправки не одна"
    request, timeout = fake.calls[0]
    assert request.full_url == HOOK
    assert timeout == 10, "таймаут одной попытки — 10 секунд (NFR-846)"
    headers = {name.lower(): value for name, value in request.header_items()}
    assert headers.get("content-type") == "application/json"
    assert headers.get("x-bot-token") == token, "заголовок токена — открытый токен бота"
    assert headers.get("x-bot-delivery") == str(row.pk)
    assert json.loads(request.data.decode("utf-8")) == {
        "delivery_id": row.pk,
        "event": "mention",
        "command": "",
        "bot": {"id": bot.pk, "name": bot.name},
        "chat": {"id": chat.pk, "kind": "group", "title": "Группа Сцены"},
        "message": {"id": message.pk, "text": message.text,
                    "created_at": message.created_at.isoformat(),
                    "author": {"id": author.user.pk, "name": author.user.full_name}},
    }, "полезная нагрузка отличается от FR-1175"


def test_private_event_payload_shape(monkeypatch):
    """FR-1175: у личного события вид `private`, пустая команда, вид чата `personal` и пустое
    название; имя автора — отображаемое имя сотрудника."""
    _resolve(monkeypatch)
    author = messenger.make_user(full_name="Пётр Личный")
    bot, _ = _bot()
    from apps.messenger.services import chats as chat_service

    chat = chat_service.personal_bot(author.user, bot)
    fake = _hook(monkeypatch, 200)

    message = _send(chat, author, "Личный вопрос")
    _run()

    assert len(fake.calls) == 1
    payload = json.loads(fake.calls[0][0].data.decode("utf-8"))
    assert (payload["event"], payload["command"]) == ("private", "")
    assert payload["chat"] == {"id": chat.pk, "kind": "personal", "title": ""}
    assert payload["message"]["author"] == {"id": author.user.pk, "name": "Пётр Личный"}
    assert payload["message"]["text"] == message.text


@pytest.mark.parametrize("status, state", [
    (200, "sent"), (204, "sent"),
    (400, "failed"), (401, "failed"), (403, "failed"), (404, "failed"), (410, "failed"),
    (302, "failed"),
    (429, "waiting"), (500, "waiting"), (503, "waiting"),
])
def test_response_status_decides_outcome(monkeypatch, status, state):
    """FR-1174: 2xx — `sent`; 4xx кроме 429 — `failed`; 429, 5xx — повтор (`waiting` со сроком);
    перенаправление не исполняется и отказывает окончательно (FR-1176)."""
    author, chat, bot, _ = _stage(monkeypatch)
    _hook(monkeypatch, status)

    _send(chat, author, f"@[b{bot.pk}] вопрос")
    _run()

    row = _rows()[0]
    assert (row.state, row.attempts) == (state, 1)
    if state == "waiting":
        assert row.due_at is not None and row.due_at > timezone.now(), "повтор не запланирован"
    else:
        assert row.reason in ("bad_status", "redirect", "")


@pytest.mark.parametrize("raises, reason", [
    (TimeoutError("нет ответа"), "timeout"),
    (OSError("сеть недоступна"), "network"),
])
def test_timeout_and_network_retry_later(monkeypatch, raises, reason):
    """FR-1174: таймаут и сбой сети — повтор, класс ошибки в журнале без текста и адреса."""
    author, chat, bot, _ = _stage(monkeypatch)
    _hook(monkeypatch, raises=raises)

    _send(chat, author, f"@[b{bot.pk}] вопрос")
    _run()

    row = _rows()[0]
    assert (row.state, row.attempts) == ("waiting", 1)
    assert row.log[0]["reason"] == reason
    assert row.log[0]["code"] is None


def test_ssrf_check_precedes_every_send(monkeypatch):
    """FR-1176, NFR-849: перед отправкой адрес проверяется заново; хост, ставший частным,
    отправки не получает — попытка расходуется и повторяется, а не уходит в сеть."""
    author, chat, bot, _ = _stage(monkeypatch, addresses=["10.0.0.5"])
    fake = _hook(monkeypatch, 200)

    _send(chat, author, f"@[b{bot.pk}] вопрос")
    _run()

    row = _rows()[0]
    assert fake.calls == [], "отправка прошла без проверки адреса"
    assert (row.state, row.attempts) == ("waiting", 1)
    assert row.log[0]["reason"] == "bad_address"


def test_channel_send_limit_reads_body_once(monkeypatch):
    """T-32012: `channel.send(limit=…)` читает не больше `limit` байт тела ответа; вызов без
    параметра читает всё, как прежде (обратная совместимость транспорта)."""
    from apps.integrations import channel

    read_args: list = []

    class _Answer:
        status = 200
        headers: dict = {}

        def read(self, amount=None):
            read_args.append(amount)
            return b"x" * (amount or 0)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    class _Opener:
        def __init__(self, *handlers):
            pass

        def open(self, request, timeout):
            return _Answer()

    monkeypatch.setattr(urllib.request, "build_opener", _Opener)
    request = urllib.request.Request(HOOK, data=b"{}", method="POST")

    first = channel.send(request, 10, limit=64 * 1024)
    assert read_args == [64 * 1024], "предел чтения не передан в read"
    assert first.body == b"x" * (64 * 1024)

    second = channel.send(request, 10)
    assert read_args[-1] is None, "вызов без limit должен читать всё тело"
    assert second.body == b""


# --- T-32013: состояния, аренда, повторы, очистка (FR-1174, FR-1186, NFR-847, NFR-852, NFR-856) -------------------

@pytest.mark.parametrize("gone, reason", [
    ("message", "message_deleted"),
    ("bot_disabled", "bot_disabled"),
    ("bot_deleted", "bot_deleted"),
    ("membership", "bot_left"),
])
def test_disappeared_objects_are_skipped_not_sent(monkeypatch, gone, reason):
    """FR-1174, NFR-852: удалённое до отправки сообщение, выключенный или удалённый бот и выход
    бота из чата — `skipped` без попытки отправки; строка одна, попыток нет."""
    author, chat, bot, _ = _stage(monkeypatch)
    fake = _hook(monkeypatch, 200)

    message = _send(chat, author, f"@[b{bot.pk}] вопрос")
    if gone == "message":
        from apps.messenger.services import messages

        messages.delete(message, author.user)
    elif gone == "bot_disabled":
        support.model("messenger.Bot").objects.filter(pk=bot.pk).update(state="disabled")
    elif gone == "bot_deleted":
        support.model("messenger.Bot").objects.filter(pk=bot.pk).update(deleted_at=timezone.now())
    else:
        support.model("messenger.BotChat").objects.filter(bot=bot, chat=chat).delete()
    _run()

    row = _rows()[0]
    assert fake.calls == [], "пропущенная доставка всё равно отправлена"
    assert (row.state, row.reason, row.attempts, row.log) == ("skipped", reason, 0, [])


def test_active_bot_without_token_fails_without_send(monkeypatch):
    """FR-1179: у активного бота без токена (после включения без смены) отправка невозможна —
    окончательный отказ `no_token`, сети нет."""
    author, chat, bot, _ = _stage(monkeypatch)
    support.model("messenger.Bot").objects.filter(pk=bot.pk).update(token_hash=None, token_encrypted="")
    fake = _hook(monkeypatch, 200)

    _send(chat, author, f"@[b{bot.pk}] вопрос")
    _run()

    row = _rows()[0]
    assert fake.calls == []
    assert row.state == "failed" and row.reason == "no_token"


def test_retry_ladder_five_attempts_then_failed(monkeypatch, clock):
    """FR-1174: лестница «сразу, 1 мин, 5 мин, 15 мин, 1 ч» — пять попыток, затем `failed`;
    `bots_tick` возвращает просроченные `waiting`; проверка адреса идёт перед каждой попыткой."""
    author, chat, bot, _ = _stage(monkeypatch)
    fake = _hook(monkeypatch, 500)
    checks = _spy_check(monkeypatch)

    _send(chat, author, f"@[b{bot.pk}] вопрос")
    row = _rows()[0]
    created = row.created_at

    _run()   # попытка 1 — сразу после фиксации сообщения
    row.refresh_from_db()
    assert (row.state, row.attempts) == ("waiting", 1)
    assert row.due_at == created + timedelta(seconds=ATTEMPT_DELAYS[0]), \
        "первый повтор запланирован не через минуту"

    moment = 0   # время попытки относительно создания: попытка 1 — в момент создания
    for number in range(2, 6):
        moment += ATTEMPT_DELAYS[number - 2]   # интервал после попытки number-1
        clock.advance(seconds=ATTEMPT_DELAYS[number - 2])
        assert _tick()["requeued"] >= 1, "tick не вернул просроченную строку в очередь"
        _run()
        row.refresh_from_db()
        assert row.attempts == number, f"число попыток не {number}"
        if number < 5:
            assert row.state == "waiting"
            assert row.due_at == created + timedelta(seconds=moment + ATTEMPT_DELAYS[number - 1]), \
                "интервал повтора не по лестнице FR-1174"
        else:
            assert (row.state, row.reason) == ("failed", "attempts")

    assert row.attempts == 5 and len(row.log) == 5
    assert len(fake.calls) == 5, "попыток не пять"
    assert len(checks) == 5, "проверка адреса не перед каждой попыткой"


def test_retry_beyond_24_hours_fails_expired(monkeypatch, clock):
    """FR-1174: срок жизни доставки — 24 часа; повтор, выходящий за предел, — `failed` `expired`."""
    author, chat, bot, _ = _stage(monkeypatch)
    _hook(monkeypatch, 500)

    moment = timezone.now()
    clock.set(moment - timedelta(hours=25))
    _send(chat, author, f"@[b{bot.pk}] вопрос")
    clock.set(moment)
    _run()

    row = _rows()[0]
    assert (row.state, row.reason) == ("failed", "expired")
    assert row.attempts == 1


def test_tick_requeues_due_releases_stale_keeps_others():
    """FR-1174, NFR-847, NFR-856: `bots_tick` ставит задание просроченной `waiting` без метки
    постановки, не трогает несрочную и взятую; зависшая `sending` с истёкшей арендой возвращается
    в `waiting`, с живой арендой — остаётся."""
    author = messenger.make_user(full_name="Автор Обхода")
    chat = messenger.group(author, [], title="Группа обхода")
    bot, _ = _bot()
    _add(chat, bot)
    first = messenger.post(chat, author, "Первое")
    second = messenger.post(chat, author, "Второе")
    third = messenger.post(chat, author, "Третье")
    fourth = messenger.post(chat, author, "Четвёртое")
    now = timezone.now()
    due = _row(bot, chat, first, due_at=now - timedelta(seconds=5))
    later = _row(bot, chat, second, due_at=now + timedelta(minutes=5))
    stuck = _row(bot, chat, third, state="sending", due_at=now, lease_until=now - timedelta(seconds=1))
    held = _row(bot, chat, fourth, state="sending", due_at=now, lease_until=now + timedelta(minutes=5))

    result = _tick()

    assert result["requeued"] == 1 and result["released"] == 1
    assert len(_queued("bots_send")) == 1, "tick поставил не одно задание"
    due.refresh_from_db(), stuck.refresh_from_db(), held.refresh_from_db(), later.refresh_from_db()
    assert due.enqueued_at is not None, "поставленная строка не отмечена"
    assert (stuck.state, stuck.lease_until, stuck.enqueued_at) == ("waiting", None, None)
    assert held.state == "sending"
    assert later.state == "waiting" and later.enqueued_at is None


def test_second_send_while_leased_is_noop(monkeypatch):
    """NFR-847: доставка под арендой `sending` повторным заданием не берётся и не отправляется."""
    author, chat, bot, _ = _stage(monkeypatch)
    fake = _hook(monkeypatch, 200)

    message = _send(chat, author, f"@[b{bot.pk}] вопрос")
    row = support.model("messenger.BotDelivery").objects.get(message=message)
    support.model("messenger.BotDelivery").objects.filter(pk=row.pk).update(
        state="sending", lease_until=timezone.now() + timedelta(minutes=5))

    from apps.messenger.services import bot_messages

    assert bot_messages.send(row.pk) == "noop"
    assert fake.calls == []


def test_retention_removes_only_old_deliveries():
    """FR-1186: ночная очистка удаляет доставки старше 30 дней; свежие доставки и сами сообщения
    остаются."""
    author = messenger.make_user(full_name="Автор Очистки")
    chat = messenger.group(author, [], title="Группа очистки")
    bot, _ = _bot()
    _add(chat, bot)
    fresh = _send(chat, author, f"@[b{bot.pk}] свежий вопрос")
    old_message = messenger.post(chat, author, "Старый вопрос")
    old = _row(bot, chat, old_message, created_at=timezone.now() - timedelta(days=31))

    removed = _retention()

    assert removed == 1
    assert not support.model("messenger.BotDelivery").objects.filter(pk=old.pk).exists()
    assert support.model("messenger.BotDelivery").objects.filter(message=fresh).exists()
    assert support.model("messenger.Message").objects.filter(pk=old_message.pk).exists(), \
        "очистка удалала сообщение, а не только доставку"


# --- NFR-848: журнал без текста и секрета -------------------------------------------------------------------------

def test_log_holds_no_text_token_or_address(monkeypatch):
    """NFR-848, FR-1174: запись журнала — только время, номер попытки, код и класс ошибки; текст
    сообщения, токен бота, адрес вебхука и имя бота в журнал не попадают."""
    from apps.core.services import crypto

    author, chat, bot, token = _stage(monkeypatch)
    _hook(monkeypatch, 503)
    phrase_mark = "секретная фраза " + crypto.new_link_code()

    _send(chat, author, f"@[b{bot.pk}] {phrase_mark}")
    _run()

    row = _rows()[0]
    dump = json.dumps(row.log, ensure_ascii=False)
    assert phrase_mark not in dump, "текст сообщения попал в журнал"
    assert token not in dump, "токен попал в журнал"
    assert HOOK not in dump, "адрес вебхука попал в журнал"
    assert bot.name not in dump, "имя бота попало в журнал"
    for entry in row.log:
        assert set(entry) == LOG_KEYS, "в записи журнала лишние поля"
        assert entry["attempt"] == 1
        assert entry["code"] == 503 and entry["reason"] == "server_error"
        assert datetime.datetime.fromisoformat(entry["at"]), "время записи не читается"
