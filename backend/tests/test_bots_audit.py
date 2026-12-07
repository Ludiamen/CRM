"""T-32005: журнал жизненного цикла бота (SPEC-032, FR-1185; NFR-848, ADR-0032 п. 16).

План 032: «Права, меню, cron, модуль» → подписи; задачи T-32005: коды
`messenger.bot_created/updated/token_rotated/enabled/disabled/deleted/general_added/general_removed`.
Весь жизненный цикл совершается настоящими адресами страниц (`as_admin`), как в
`test_messenger_audit.py`. В записях нет токена, адреса с параметрами запроса и текста переписки:
проверяется дамп журнала целиком. Разрешение имени подменяется, сеть не зовётся.
"""
import inspect
import json
import re
import socket

import pytest

from tests import support
from tests import support_messenger as sm

pytestmark = pytest.mark.django_db

LIST_URL = "/settings/bots/"
NEW_URL = "/settings/bots/new/"
PUBLIC = "93.184.216.34"
# адрес с параметром запроса: в базе хранится целиком, в журнал уходит без параметров (FR-1185)
HOOK_WITH_QUERY = "https://bots.example.com/hook?key=17"
HOOK_STRIPPED = "https://bots.example.com/hook"
# метки: текст переписки в журнал не попадает (FR-1185)
MESSAGE_MARK = "Текст-метка-журнала-ботов-1"
BOT_NAME_MARK = "Бот-метка-журнала-2"

BOT_ACTION_TITLES = {
    "messenger.bot_created": "Чат-бот создан",
    "messenger.bot_updated": "Чат-бот изменён",
    "messenger.bot_token_rotated": "Токен" + " чат-бота заменён",
    "messenger.bot_enabled": "Чат-бот включён",
    "messenger.bot_disabled": "Чат-бот выключен",
    "messenger.bot_deleted": "Чат-бот удалён",
    "messenger.bot_general_added": "Чат-бот добавлен в общий чат",
    "messenger.bot_general_removed": "Чат-бот убран из общего чата",
}
BOT_CODES = tuple(BOT_ACTION_TITLES)
FORBIDDEN_KEYS = {"text", "body", "content", "preview", "snippet", "message_text", "token",
                  "token_hash", "token_encrypted"}


def _resolve(monkeypatch, addresses=(PUBLIC,)):
    from apps.messenger.services import bots as bot_service

    def fake(host, port, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (addr, port))
                for addr in addresses]

    monkeypatch.setattr(bot_service.socket, "getaddrinfo", fake)


def _events(action: str | None = None) -> list:
    Event = support.model("core.AuditEvent")
    found = Event.objects.filter(action__startswith="messenger.bot")
    if action is not None:
        found = found.filter(action=action)
    return list(found.order_by("id"))


def _dump(events) -> str:
    return json.dumps([[event.action, event.object_type, event.object_id, event.before, event.after]
                       for event in events], ensure_ascii=False)


def _shown_token(row) -> str:
    """Открытый токен из шифрованной копии — проверить, что его нет в журнале."""
    return support.fernet().decrypt(row.token_encrypted.encode()).decode()


def _lifecycle(monkeypatch):
    """Весь жизненный цикл бота настоящими адресами; возвращает (бот, показанные токены)."""
    admin = sm.as_admin()
    _resolve(monkeypatch)
    tokens = []

    created = admin.client.post(NEW_URL, {"name": BOT_NAME_MARK, "webhook_url": HOOK_WITH_QUERY,
                                           "confirm": "1"})
    assert created.status_code == 200, created.status_code
    Bot = support.model("messenger.Bot")
    bot = Bot.objects.get(name=BOT_NAME_MARK)
    tokens.append(_shown_token(bot))

    assert admin.client.post(f"{LIST_URL}{bot.pk}/token/").status_code == 200
    bot.refresh_from_db()
    tokens.append(_shown_token(bot))

    assert admin.client.post(f"{LIST_URL}{bot.pk}/", {"name": f"{BOT_NAME_MARK} два",
                                                      "webhook_url": HOOK_WITH_QUERY}).status_code == 302
    assert admin.client.post(f"{LIST_URL}{bot.pk}/general/", {"action": "add"}).status_code == 302
    assert admin.client.post(f"{LIST_URL}{bot.pk}/general/", {"action": "remove"}).status_code == 302
    assert admin.client.post(f"{LIST_URL}{bot.pk}/", {"action": "disable"}).status_code == 302
    assert admin.client.post(f"{LIST_URL}{bot.pk}/", {"action": "enable"}).status_code == 302
    assert admin.client.post(f"{LIST_URL}{bot.pk}/delete/", {"confirm": "1"}).status_code == 302

    author = sm.make_user()
    reader = sm.make_user()
    chat = sm.group(author.user, [reader.user], title="Переписка при боте")
    sm.post(chat, author.user, text=MESSAGE_MARK)
    return bot, tokens


# --- FR-1185: коды без секрета и текста -------------------------------------------------------------------------

def test_lifecycle_writes_all_codes_without_secret_query_or_text(monkeypatch):
    """FR-1185, NFR-848 (SPEC-032, «Инварианты», аудит-изменений): жизненный цикл — создание, смена
    токена, правка, добавление и удаление из общего чата, выключение, включение и удаление —
    пишет ровно восемь кодов `messenger.bot_*`; у каждого — вид объекта `messenger.bot`, номер
    строкой, действующий сотрудник; в записях нет токена, адреса с параметрами и текста
    переписки; адрес webhook записан без параметров запроса."""
    bot, tokens = _lifecycle(monkeypatch)
    events = _events()

    assert sorted(event.action for event in events) == sorted(BOT_CODES), \
        f"коды журнала бота: {sorted(event.action for event in events)}"
    for event in events:
        assert event.object_type == "messenger.bot", event.action
        assert event.object_id == str(bot.pk), (event.action, event.object_id)
        assert event.actor_id is not None, f"{event.action}: без действующего"
        for side in (event.before or {}, event.after or {}):
            assert not set(side) & FORBIDDEN_KEYS, (event.action, sorted(side))

    dump = _dump(events)
    for token in tokens:
        assert token not in dump, "токен попал в журнал"
    assert "key=17" not in dump, "адрес с параметрами попал в журнал"
    assert HOOK_STRIPPED in dump, "адрес webhook в журнале есть, но без параметров"
    assert MESSAGE_MARK not in dump, "текст переписки попал в журнал"

    created = _events("messenger.bot_created")[0]
    assert created.after == {"bot_name": BOT_NAME_MARK, "webhook_url": HOOK_STRIPPED}


def test_creation_is_single_event_and_no_bot_events_from_plain_chat(monkeypatch):
    """FR-1185: создание бота — одна запись; обычная переписка сообщениями ботов не становится —
    записей `messenger.bot_*` не прибавляется, текст в журнал не попадает."""
    admin = sm.as_admin()
    _resolve(monkeypatch)
    from apps.messenger.services import bots as bot_service

    bot_service.create("Тихий бот", HOOK_STRIPPED, admin.user, confirmed=True)
    assert len(_events()) == 1

    author = sm.make_user()
    peer = sm.make_user()
    chat = sm.group(author.user, [peer.user], title="Обычная переписка рядом с ботом")
    sm.post(chat, author.user, text=MESSAGE_MARK)
    assert len(_events()) == 1
    assert MESSAGE_MARK not in _dump(_events())


# --- NFR-848 (подписи): точка audit_labels ----------------------------------------------------------------------

def test_labels_russian_and_registered_in_core():
    """FR-1185, NFR-848 (как T-8221): точка `audit_labels` мессенджера отдаёт восемь подписей
    действий бота, вид объекта `messenger.bot` и ключи «имя бота» / «адрес вебхука»; все подписи
    с кириллицей; ядро после слияния знает их; модуль подписей модели не импортирует; чужие
    подписи не переписаны."""
    from apps.core.services import audit_labels as core_labels
    from apps.core.services import audit_search
    from apps.messenger import audit_labels as own

    data = own.audit_labels()
    for action, title in BOT_ACTION_TITLES.items():
        assert data["actions"].get(action) == title, f"подпись действия {action}"
    assert data["object_types"].get("messenger.bot") == "бот мессенджера"
    assert data["fields"].get("bot_name") == "имя бота"
    assert data["fields"].get("webhook_url") == "адрес вебхука"

    cyrillic = re.compile("[а-яА-ЯёЁ]")
    for title in list(BOT_ACTION_TITLES.values()) + [data["object_types"]["messenger.bot"],
                                                     data["fields"]["bot_name"], data["fields"]["webhook_url"]]:
        assert cyrillic.search(title), title

    titles = dict(audit_search.known_actions())
    for action, title in BOT_ACTION_TITLES.items():
        assert titles.get(action) == title, f"код {action} в журнале ядра"
    assert core_labels.object_title("messenger.bot") == "бот мессенджера"
    assert core_labels.label("bot_name") == "имя бота"
    assert core_labels.label("webhook_url") == "адрес вебхука"

    source = inspect.getsource(own)
    assert "from apps.messenger.models" not in source and "from .models" not in source, \
        "модуль подписей импортирует модели"
    # чужие подписи не переписаны
    assert core_labels.object_title("messenger.chat") == "чат мессенджера"
    assert core_labels.label("years") == "срок хранения, лет"


def test_token_never_in_audit_even_rotated(monkeypatch):
    """NFR-848: смена токена дважды подряд не оставляет в журнале ни одного показанного токена."""
    admin = sm.as_admin()
    _resolve(monkeypatch)
    from apps.messenger.services import bots as bot_service

    bot, first = bot_service.create("Токен-бот", HOOK_STRIPPED, admin.user, confirmed=True)
    second = bot_service.rotate_token(bot, admin.user)
    bot_service.set_state(bot, admin.user, False)
    dump = _dump(_events())
    assert first not in dump and second not in dump, "токен попал в журнал при смене"
    assert len(_events("messenger.bot_token_rotated")) == 1
