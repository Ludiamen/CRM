"""T-32003: служба ботов — создание, правка, токен, состояние, адрес (SPEC-032, FR-1168, FR-1176, FR-1179, FR-1184; NFR-848, NFR-849).

План 032: «Службы мессенджера» → `services/bots.py`. Разрешение имени подменяется
(`socket.getaddrinfo`), сеть в тестах не зовётся: публичность проверяется на заданных адресах.
Токены не пишутся литералами: они приходят из службы и проверяются через `crypto`; значения не
попадают в сообщения об ошибках. Код среза импортируется внутри тестов, модели — `support.model`.
"""
import json
import socket

import pytest

from tests import support
from tests import support_messenger as sm

pytestmark = pytest.mark.django_db

PUBLIC = "93.184.216.34"          # публичный адрес подмены
PUBLIC_SECOND = "140.82.121.4"    # второй публичный адрес
HOOK = "https://bots.example.com/hook"
SECOND_HOOK = "https://new.example.com/hook"


def _events(action: str | None = None) -> list:
    """Записи журнала `messenger.bot_*` по порядку; `action` сужает до одного кода."""
    Event = support.model("core.AuditEvent")
    found = Event.objects.filter(action__startswith="messenger.bot")
    if action is not None:
        found = found.filter(action=action)
    return list(found.order_by("id"))


def _dump(events) -> str:
    return json.dumps([[event.action, event.object_type, event.object_id, event.before, event.after]
                       for event in events], ensure_ascii=False)


def _resolve(monkeypatch, addresses):
    """Подмена разрешения имени в службе ботов: `addresses` — список адресов или исключение `gaierror`."""
    from apps.messenger.services import bots as bot_service

    def fake(host, port, *args, **kwargs):
        if isinstance(addresses, Exception):
            raise addresses
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (addr, port))
                for addr in addresses]

    monkeypatch.setattr(bot_service.socket, "getaddrinfo", fake)


def _service():
    from apps.messenger.services import bots as bot_service

    return bot_service


def _create(monkeypatch, name="Приём заявок", url=HOOK, *, confirmed=True, actor=None, addresses=None):
    """Создание бота службой с подменённым публичным адресом; возвращает (бот, токен)."""
    service = _service()
    _resolve(monkeypatch, [PUBLIC] if addresses is None else addresses)
    return service.create(name, url, actor or support.make_employee(), confirmed=confirmed)


# --- FR-1168, FR-1179: создание и токен --------------------------------------------------------------------------

def test_create_stores_hash_and_encrypted_copy(monkeypatch):
    """FR-1168, FR-1179, NFR-848: создание с отметкой предупреждения возвращает бота и открытый
    токен; в базе — SHA-256 токена и Fernet-копия, открытого вида нет; состояние — `active`, автор
    и даты заполнены; журнал — одна запись `messenger.bot_created` без токена."""
    from apps.core.services import crypto

    actor = support.make_employee()
    bot, token = _create(monkeypatch, actor=actor)

    assert (bot.name, bot.webhook_url, bot.state) == ("Приём заявок", HOOK, "active")
    assert bot.created_by == actor
    assert bot.created_at is not None and bot.updated_at is not None
    assert bot.token_hash == crypto.link_token_hash(token)
    assert crypto.decrypt(bot.token_encrypted).decode() == token
    assert bot.token_hash != token, "в базе лежит хэш, а не токен"
    assert token not in bot.token_encrypted, "шифрованная копия не содержит открытого вида"
    assert len(token) >= 43, "токен — не менее 32 случайных байт в URL-безопасном виде"

    events = _events()
    assert [event.action for event in events] == ["messenger.bot_created"]
    event = events[0]
    assert (event.object_type, event.object_id, event.actor_id) == ("messenger.bot", str(bot.pk), actor.pk)
    assert token not in _dump(events), "токен попал в журнал"


def test_create_without_confirmation_rejected(monkeypatch):
    """FR-1168, FR-1180 (SPEC-032, сценарий 1.4): без отметки предупреждения бот не создаётся —
    отказ `bot_confirm`, строки и записи журнала нет."""
    service = _service()
    with pytest.raises(service.MessengerError) as error:
        _create(monkeypatch, confirmed=False)
    assert error.value.code == "bot_confirm"
    assert support.model("messenger.Bot").objects.count() == 0
    assert _events() == []


# --- FR-1176, NFR-849: проверка адреса ---------------------------------------------------------------------------

@pytest.mark.parametrize("url, addresses, code", [
    ("http://bots.example.com/hook", [PUBLIC], "bot_webhook"),
    ("https://bots.example.com:8443/hook", [PUBLIC], "bot_webhook"),
    ("https://bots.example.com:4443/hook", [PUBLIC], "bot_webhook"),
    ("https://" + "user:pass" + "@bots.example.com/hook", [PUBLIC], "bot_webhook"),
    ("https://bots.example.com/hook", [PUBLIC, "10.0.0.5"], "bot_webhook_host"),
    ("https://bots.example.com/hook", ["192.168.1.5"], "bot_webhook_host"),
    ("https://bots.example.com/hook", ["127.0.0.1"], "bot_webhook_host"),
    ("https://bots.example.com/hook", ["169.254.9.9"], "bot_webhook_host"),
    ("https://bots.example.com/hook", ["240.0.0.1"], "bot_webhook_host"),
    ("https://bots.example.com/hook", ["224.0.0.9"], "bot_webhook_host"),
    ("https://bots.example.com/hook", ["0.0.0.0"], "bot_webhook_host"),
    ("https://bots.example.com/hook", ["::1"], "bot_webhook_host"),
    ("https://bots.example.com/hook", socket.gaierror("нет имени"), "bot_webhook_host"),
    ("", [PUBLIC], "bot_webhook"),
    ("не адрес", [PUBLIC], "bot_webhook"),
])
def test_create_rejects_incorrect_addresses(monkeypatch, url, addresses, code):
    """FR-1176, NFR-849 (SPEC-032, сценарий 1.2): не `https`, порт не 443, учётные данные в адресе,
    битая строка и пусто — отказ у поля адреса; имя не разрешается, адрес петлевой, частный,
    link-local, служебный, групповой, неопределённый или приватный среди нескольких — отказ
    `bot_webhook_host`; бот не создаётся."""
    service = _service()
    with pytest.raises(service.MessengerError) as error:
        _create(monkeypatch, url=url, addresses=addresses)
    assert error.value.code == code
    assert error.value.field == "webhook_url"
    assert support.model("messenger.Bot").objects.count() == 0


def test_create_accepts_https_443_and_keeps_query(monkeypatch):
    """FR-1176 (план 032): порт 443 явно и по умолчанию допустимы; параметры запроса — часть
    адреса, они хранятся в строке бота (в журнал адрес уходит без них, см. журнал)."""
    bot, _ = _create(monkeypatch, url="https://bots.example.com:443/hook")
    assert bot.webhook_url == "https://bots.example.com:443/hook"
    with_query, _ = _create(monkeypatch, "Второй", "https://bots.example.com/hook?key=1")
    assert with_query.webhook_url == "https://bots.example.com/hook?key=1"


def test_check_webhook_revalidates_before_send(monkeypatch):
    """FR-1176, NFR-849 (план 032, «Вебхук» п. 3): отдельная проверка перед отправкой разрешает
    имя заново: сохранённый адрес, чей хост стал приватным, отклоняется, вернувшийся публичным —
    проходит."""
    bot, _ = _create(monkeypatch)
    service = _service()

    _resolve(monkeypatch, [PUBLIC, "10.0.0.5"])
    with pytest.raises(service.MessengerError) as error:
        service.check_webhook(bot)
    assert error.value.code == "bot_webhook_host"

    _resolve(monkeypatch, [PUBLIC_SECOND])
    assert service.check_webhook(bot) == HOOK


# --- FR-1168: имя -----------------------------------------------------------------------------------------------

def test_name_rules_and_uniqueness(monkeypatch):
    """FR-1168 (план 032, «Bot»): имя 1…100 после среза пробелов; повтор без учёта регистра среди
    неудалённых — отказ `bot_name_taken`; имя удалённого бота свободно."""
    service = _service()
    actor = support.make_employee()

    for bad in ("", "   ", "x" * 101):
        with pytest.raises(service.MessengerError) as error:
            service.create(bad, HOOK, actor, confirmed=True)
        assert error.value.code == "bot_name_range"

    bot, _ = _create(monkeypatch, name="Приём заявок")
    _resolve(monkeypatch, [PUBLIC])
    with pytest.raises(service.MessengerError) as error:
        service.create("ПРИЁМ ЗАЯВОК", HOOK, actor, confirmed=True)
    assert error.value.code == "bot_name_taken"

    service.delete(bot, actor)
    reused, _ = _create(monkeypatch, name="приём заявок")
    assert reused.pk != bot.pk, "имя удалённого бота можно занять снова"


# --- FR-1168, FR-1185: правка ------------------------------------------------------------------------------------

def test_update_renames_changes_url_and_audits(monkeypatch):
    """FR-1168, FR-1185: правка меняет имя и адрес, поднимает `updated_at` и пишет
    `messenger.bot_updated` «было / стало»: имя целиком, адрес — без параметров запроса."""
    bot, _ = _create(monkeypatch, name="Старое имя", url="https://old.example.com/hook")
    service = _service()
    actor = support.make_employee()
    before_at = bot.updated_at

    updated = service.update(bot, actor, name="Новое имя", webhook_url=f"{SECOND_HOOK}?key=1")
    assert (updated.name, updated.webhook_url) == ("Новое имя", f"{SECOND_HOOK}?key=1")
    assert updated.updated_at is not None and updated.updated_at != before_at

    events = _events("messenger.bot_updated")
    assert [event.action for event in events] == ["messenger.bot_updated"]
    event = events[0]
    assert (event.object_type, event.object_id, event.actor_id) == ("messenger.bot", str(bot.pk), actor.pk)
    assert event.before == {"bot_name": "Старое имя", "webhook_url": "https://old.example.com/hook"}
    assert event.after == {"bot_name": "Новое имя", "webhook_url": SECOND_HOOK}, \
        "адрес в журнале без параметров"
    assert "key=1" not in _dump(events)


# --- FR-1179: смена токена --------------------------------------------------------------------------------------

def test_rotate_token_invalidates_previous(monkeypatch):
    """FR-1179, NFR-848: смена токена выдаёт новый; хэш и шифрованная копия заменяются, прежний
    токен больше не сверяется (`link_token_hash` прежнего не равен хранимому); журнал —
    `messenger.bot_token_rotated` без токенов."""
    from apps.core.services import crypto

    bot, first = _create(monkeypatch)
    service = _service()
    actor = support.make_employee()

    second = service.rotate_token(bot, actor)
    assert second != first
    bot.refresh_from_db()
    assert bot.token_hash == crypto.link_token_hash(second)
    assert bot.token_hash != crypto.link_token_hash(first), "старый токен не сверяется"
    assert crypto.decrypt(bot.token_encrypted).decode() == second

    events = _events("messenger.bot_token_rotated")
    assert len(events) == 1
    dump = _dump(events)
    assert first not in dump and second not in dump, "токен попал в журнал"


# --- FR-1184: выключение, включение, удаление -------------------------------------------------------------------

def test_disable_erases_token_and_enable_restores_activity(monkeypatch):
    """FR-1179, FR-1184: выключение стирает токен (хэш — NULL, копия — пусто) и пишет
    `messenger.bot_disabled` со словом «выключен»; включение возвращает `active` и пишет
    `messenger.bot_enabled` — токен выдаётся заново сменой; повторное состояние записи не даёт."""
    bot, token = _create(monkeypatch)
    service = _service()
    actor = support.make_employee()

    service.set_state(bot, actor, False)
    bot.refresh_from_db()
    assert bot.state == "disabled"
    assert bot.token_hash is None and bot.token_encrypted == "", "токен стёрт при выключении"

    service.set_state(bot, actor, True)
    bot.refresh_from_db()
    assert bot.state == "active"
    assert bot.token_hash is None, "после включения токен не восстановлен сам — только сменой"

    fresh = service.rotate_token(bot, actor)
    assert fresh and fresh != token

    service.set_state(bot, actor, True)
    actions = [event.action for event in _events()]
    assert actions.count("messenger.bot_enabled") == 1, "повторное включение записи не даёт"
    disabled = _events("messenger.bot_disabled")
    assert len(disabled) == 1
    assert "выключен" in json.dumps(disabled[0].after, ensure_ascii=False)


def test_delete_is_soft_erases_token_and_keeps_name(monkeypatch):
    """FR-1184, FR-1185: удаление мягкое — `deleted_at` заполнен, строка и имя остаются, токен
    стёрт, состояние — `disabled`; журнал — `messenger.bot_deleted` с именем, без токена."""
    bot, token = _create(monkeypatch)
    service = _service()
    actor = support.make_employee()

    service.delete(bot, actor)
    bot.refresh_from_db()
    assert bot.deleted_at is not None
    assert bot.name == "Приём заявок"
    assert (bot.state, bot.token_hash, bot.token_encrypted) == ("disabled", None, "")
    assert support.model("messenger.Bot").objects.filter(pk=bot.pk).exists(), "строка не удалена из базы"

    events = _events("messenger.bot_deleted")
    assert len(events) == 1
    event = events[0]
    assert (event.object_type, event.object_id, event.actor_id) == ("messenger.bot", str(bot.pk), actor.pk)
    assert event.after == {"bot_name": "Приём заявок"}
    dump = _dump(events)
    assert token not in dump, "токен попал в журнал"


# --- FR-1181: общий чат -----------------------------------------------------------------------------------------

def test_general_chat_membership_and_audit(monkeypatch):
    """FR-1181, FR-1185: добавление бота в «Общий чат» создаёт строку `BotChat` и запись
    `messenger.bot_general_added` с номером чата; повторное добавление идемпотентно; удаление
    убирает строку и пишет `messenger.bot_general_removed`."""
    bot, _ = _create(monkeypatch)
    service = _service()
    actor = support.make_employee()
    chat = sm.general()

    service.add_to_general(bot, actor)
    assert support.model("messenger.BotChat").objects.filter(bot=bot, chat=chat).count() == 1
    service.add_to_general(bot, actor)
    assert support.model("messenger.BotChat").objects.filter(bot=bot, chat=chat).count() == 1

    events = _events("messenger.bot_general_added")
    assert len(events) == 1
    assert events[0].after == {"chat_id": chat.pk}

    service.remove_from_general(bot, actor)
    assert support.model("messenger.BotChat").objects.filter(bot=bot, chat=chat).count() == 0
    service.remove_from_general(bot, actor)
    removed = _events("messenger.bot_general_removed")
    assert len(removed) == 1
    assert removed[0].after == {"chat_id": chat.pk}
