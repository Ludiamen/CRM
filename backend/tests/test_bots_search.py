"""T-32010: поиск мессенджера находит сообщения ботов (SPEC-032, FR-1183; сценарий 3.3).

План 032: «Службы мессенджера» → `search` — левое соединение `core_user` и `messenger_bot`, имя
автора `COALESCE(u.full_name, 'Бот ' || b.name)`. Сквозной поиск и поиск по беседе находят
сообщение бота и показывают имя бота; счётчик работает по прежнему правилу (потолок 300);
маркеры упоминаний, включая `@[b<id>]`, в вектор не попадают.

Код среза на уровне модуля не импортируется (правила тестов срезов): модели — `support.model`,
службы и поставщик — внутри функций теста. Секретов и ПДн нет: адрес вебхука — вымышленный.
"""
import pytest
from django.utils import timezone

from tests import support
from tests import support_messenger as messenger

pytestmark = pytest.mark.django_db

HOOK = "https://bots.example.com/hook"
MESSENGER = "Мессенджер"


# --- помощники только этого файла (общие помощники среза не правятся) --------------------------------------------

def _bot(name="Робот Дежурный"):
    """Строка бота прямой записью: сеть не зовётся, токен не создаётся (T-32001 уже принят)."""
    Bot = support.model("messenger.Bot")
    now = timezone.now()
    return Bot.objects.create(name=name, webhook_url=HOOK, state="active",
                              created_by=support.make_employee(), created_at=now, updated_at=now)


def _add_bot(chat, bot, *, actor=None):
    """Строка `BotChat`: бот в чате, добавивший — создатель чата."""
    BotChat = support.model("messenger.BotChat")
    return BotChat.objects.create(bot=bot, chat=chat,
                                  added_by=actor or chat.created_by, added_at=timezone.now())


def _parsed(query: str):
    from apps.search.parse import parse

    return parse(query)


def _provider():
    from apps.messenger.services import search

    found = search.search_providers()
    assert len(found) == 1, f"поставщиков мессенджера: {len(found)}"
    return found[0]


def _rows(user, query: str, limit: int = 50, offset: int = 0) -> list:
    fresh = support.model("core.User").objects.get(pk=getattr(user, "user", user).pk)
    return _provider().search(fresh, _parsed(query), limit, offset)


def _count(user, query: str) -> tuple:
    fresh = support.model("core.User").objects.get(pk=getattr(user, "user", user).pk)
    return _provider().count(fresh, _parsed(query))


# --- FR-1183: сквозной поиск --------------------------------------------------------------------------------------

def test_search_finds_bot_message_and_shows_bot_name():
    """FR-1183 (сценарий 3.3): слово из сообщения бота даёт строку выдачи «<чат>, Бот <имя>,
    <дата> — <отрывок>» со ссылкой на сообщение; постороннему сообщений бота не видно."""
    from apps.messenger.services import messages

    author = messenger.make_user(full_name="Сидорова Анна")
    reader = messenger.make_user(full_name="Петров Пётр")
    stranger = messenger.make_user(full_name="Иванов Иван")
    chat = messenger.group(author, [reader], title="Проект Бета")
    bot = _bot("Робот Поисковый")
    _add_bot(chat, bot)

    message = messages.send_as_bot(chat, bot, "Коммутатор четвёртого этажа не отвечает")

    rows = _rows(reader, "коммутатор")
    assert len(rows) == 1, f"строк выдачи: {len(rows)}"
    row = rows[0]
    assert row.url == f"/messenger/chats/{chat.pk}/#m{message.pk}", f"адрес строки: {row.url}"
    assert "Проект Бета" in row.title, f"строка без названия чата: {row.title!r}"
    assert "Бот Робот Поисковый" in row.title, f"строка без имени бота: {row.title!r}"
    assert "Коммутатор" in row.title, f"строка без отрывка: {row.title!r}"
    assert row.subtitle == MESSENGER

    assert _rows(stranger, "коммутатор") == [], "постороннему видны сообщения бота"


def test_count_counts_bot_messages_with_usual_ceiling():
    """FR-1183: счётчик считает сообщения ботов по прежнему правилу — потолок 300 не меняется."""
    from apps.messenger.services import messages

    author = messenger.make_user(full_name="Автор Счётчика")
    reader = messenger.make_user(full_name="Пётр Считающий")
    chat = messenger.group(author, [reader], title="Счётчик ботов")
    bot = _bot("Робот Считающий")
    _add_bot(chat, bot)

    assert _count(reader, "маршрутизатор") == (0, False)
    messages.send_as_bot(chat, bot, "Маршрутизатор заменён")
    messages.send(chat, author.user, "Маршрутизатор проверен")

    assert _count(reader, "маршрутизатор") == (2, False), "счётчик не считает оба сообщения"


# --- FR-1183: поиск по беседе -------------------------------------------------------------------------------------

def test_chat_search_finds_bot_message_with_bot_author():
    """FR-1183: поиск по беседе находит сообщение бота, автор — «Бот <имя>», подсветка и якорь
    `#m<id>` прежние; сообщение бота с маркером `@[b<id>]` ищется по словам без маркера."""
    from apps.messenger.services import messages

    author = messenger.make_user(full_name="Автор По Беседе")
    reader = messenger.make_user(full_name="Пётр Беседный")
    chat = messenger.group(author, [reader], title="Беседа поиска ботов")
    bot = _bot("Робот Беседный")
    _add_bot(chat, bot)

    message = messages.send_as_bot(chat, bot, f"Смена @[b{bot.pk}] окончена, конвертер готов")

    from apps.messenger.services import search

    rows = search.chat_search(reader.user, chat, _parsed("конвертер"))
    assert len(rows) == 1, f"строк поиска по беседе: {len(rows)}"
    row = rows[0]
    assert row["id"] == message.pk
    assert row["author"] == "Бот Робот Беседный", f"автор строки: {row['author']!r}"
    assert "<b>конвертер</b>" in row["headline"], f"подсветка: {row['headline']!r}"

    response = reader.client.get(f"/messenger/chats/{chat.pk}/search/", {"q": "конвертер"})
    assert response.status_code == 200
    body = response.content.decode("utf-8")
    assert f"/messenger/chats/{chat.pk}/#m{message.pk}" in body, "страница поиска по беседе без якоря сообщения"
    assert "конвертер" in body, "страница поиска по беседе без подсветки слова"


def test_search_query_count_does_not_grow_with_bot_messages():
    """NFR-851: выдача поиска не делает запрос на каждое сообщение бота — число SQL одинаково
    при одном и десяти найденных сообщениях (поиск и названия чатов читаются пакетно)."""
    from apps.messenger.services import messages

    author = messenger.make_user(full_name="Автор Запросов Поиска")
    reader = messenger.make_user(full_name="Пётр Запросный")
    chat = messenger.group(author, [reader], title="Запросы поиска ботов")
    bot = _bot("Робот Запросный")
    _add_bot(chat, bot)

    messages.send_as_bot(chat, bot, "маркер-запрос один")
    with messenger.capture_sql() as one:
        assert len(_rows(reader, "маркер-запрос")) == 1

    for index in range(2, 11):
        messages.send_as_bot(chat, bot, f"маркер-запрос {index}")
    with messenger.capture_sql() as many:
        assert len(_rows(reader, "маркер-запрос")) == 10

    assert len(many) == len(one), (
        f"число запросов поиска растёт с сообщениями: {len(one)} → {len(many)}")
