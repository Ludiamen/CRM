"""T-32008: маркер `@[b<id>]` — разбор, подсказка «@», предел и вывод (SPEC-032, FR-1172, FR-1183).

План 032: «Службы мессенджера» → `mentions`/`text`. Третий маркер `@[b<id>]`: `extract` отдаёт
людей, чаты и ботов; предел 20 разных считается по людям и ботам вместе (чаты, как и раньше, не
входят); подсказка «@» включает активных ботов чата строкой «бот», в личном диалоге пуста и
бот-собеседник не предлагается; вывод — «Имя (бот)» пометкой `data-mention="b<id>"` без ссылки
на карточку сотрудника, только для бота-участника чата; вектор поиска чистит и `b`-маркеры.

Код среза на уровне модуля не импортируется (правила тестов срезов): модели — `support.model`,
службы — внутри функций теста. Секретов и ПДн нет: адрес вебхука — вымышленный без параметров.
"""
import re

import pytest
from django.db import connection

from tests import support
from tests import support_messenger as messenger

pytestmark = pytest.mark.django_db

HOOK = "https://bots.example.com/hook"


# --- помощники только этого файла (общие помощники среза не правятся) --------------------------------------------

def _bot(name="Робот Дежурный", *, state="active", deleted=False):
    """Строка бота прямой записью: сеть не зовётся, токен не создаётся (T-32001 уже принят)."""
    from django.utils import timezone

    Bot = support.model("messenger.Bot")
    now = timezone.now()
    return Bot.objects.create(name=name, webhook_url=HOOK, state=state,
                              created_by=support.make_employee(), created_at=now, updated_at=now,
                              deleted_at=now if deleted else None)


def _add_bot(chat, bot, *, actor=None):
    """Строка `BotChat`: бот в чате, добавивший — создатель чата."""
    from django.utils import timezone

    BotChat = support.model("messenger.BotChat")
    return BotChat.objects.create(bot=bot, chat=chat,
                                  added_by=actor or chat.created_by, added_at=timezone.now())


def _suggest(session, chat_id: int, q: str):
    """`GET /messenger/mentions/?chat=<id>&q=<q>` (CONTRACT-008, 10.2)."""
    return session.client.get("/messenger/mentions/", {"chat": chat_id, "q": q})


def _tokens(response) -> set[str]:
    """Значения `data-mention-value` из тела ответа подсказки."""
    body = response.content.decode("utf-8")
    return set(re.findall(r'data-mention-value="([^"]+)"', body))


# --- разбор маркера (FR-1172) -------------------------------------------------------------------------------------

def test_extract_returns_people_chats_and_bots():
    """FR-1172: `extract` отдаёт три набора — людей `@[u]`, чаты `@[c]` и ботов `@[b]`; повтор не
    добавляет элемент, маркер вне формы `@[b][1-9]…` ботом не считается."""
    from apps.messenger.services import mentions

    people, chats, bots = mentions.extract("Привет @[u12] и @[u34], снова @[u12]; чат @[c7]; бот @[b5] и @[b9]")
    assert people == frozenset({12, 34}), f"люди: {people!r}"
    assert chats == frozenset({7}), f"чаты: {chats!r}"
    assert bots == frozenset({5, 9}), f"боты: {bots!r}"

    broken_people, broken_chats, broken_bots = mentions.extract("@[b] @[babc] @[x5] @[b0] @[b01] просто @Бот")
    assert broken_people == frozenset() and broken_chats == frozenset()
    assert broken_bots == frozenset(), f"неверный маркер бота учтён: {broken_bots!r}"


def test_limit_twenty_counts_people_and_bots_together():
    """FR-1172: предел 20 разных упоминаний считается по людям и ботам вместе; чаты в предел не
    входят; 21 человек и бот вместе — отказ `mentions_limit` без записи сообщения."""
    from apps.messenger.services import mentions, messages

    author = messenger.make_user(full_name="Автор Предела")
    chat = messenger.group(author, [], title="Чат предела ботов")
    bot = _bot()
    _add_bot(chat, bot)

    assert mentions.over_limit(frozenset(range(1, 21))) is False, "20 людей уже за пределом"
    assert mentions.over_limit(frozenset(range(1, 21)), frozenset({bot.pk})) is True, "20 и бот не за пределом"
    assert mentions.over_limit(frozenset(range(1, 11)), frozenset(range(11, 20))) is False, "19 вместе за пределом"

    mixed_21 = " ".join([f"@[u{number}]" for number in range(101, 116)] + [f"@[b{number}]" for number in range(201, 207)])
    with pytest.raises(messages.MessengerError) as refused:
        messages.send(chat, author.user, mixed_21)
    assert (refused.value.code, refused.value.field) == ("mentions_limit", "text")
    assert support.model("messenger.Message").objects.filter(chat=chat).count() == 0

    chats_40 = " ".join(f"@[c{number}]" for number in range(301, 341))
    messages.send(chat, author.user, f"Чаты не в предел {chats_40}")
    assert support.model("messenger.Message").objects.filter(chat=chat).count() == 1


# --- подсказка «@» (FR-1172) --------------------------------------------------------------------------------------

def test_suggest_includes_active_bots_of_chat():
    """FR-1172: подсказка «@» включает активных ботов чата строкой «бот» — значение `b<id>`;
    выключенный, удалённый и не состоящий в чате бот не предлагается."""
    from apps.messenger.services import mentions

    author = messenger.make_user(full_name="Автор Подсказки")
    member = messenger.make_user(full_name="Анна Участница")
    chat = messenger.group(author, [member], title="Беседа с ботами")
    active = _bot("Робот Дежурный")
    sleeping = _bot("Робот Выключенный", state="disabled")
    gone = _bot("Робот Удалённый", deleted=True)
    stranger = _bot("Робот Посторонний")
    for bot in (active, sleeping, gone):
        _add_bot(chat, bot)

    rows = mentions.suggest(author.user, chat, "Робот")

    values = {row["value"] for row in rows}
    assert f"b{active.pk}" in values, "активный бот чата не предложен"
    for bot in (sleeping, gone, stranger):
        assert f"b{bot.pk}" not in values, f"предложен бот {bot.name!r}"
    active_row = next(row for row in rows if row["value"] == f"b{active.pk}")
    assert active_row["label"] == "Робот Дежурный"
    assert "бот" in active_row["unit"], f"строка бота без пометки «бот»: {active_row!r}"

    response = _suggest(author, chat.pk, "Робот")
    assert response.status_code == 200
    assert f'b{active.pk}' in _tokens(response), "эндпоинт подсказки не отдал строку бота"


def test_personal_dialog_with_bot_keeps_suggestion_empty():
    """FR-1172: в личном диалоге подсказка пуста — и людей, и бота-собеседника не предлагается."""
    from apps.messenger.services import chats, mentions

    author = messenger.make_user(full_name="Автор Личного Бота")
    bot = _bot("Робот Собеседник")
    chat = chats.personal_bot(author.user, bot)

    rows = mentions.suggest(author.user, chat, "Робот")

    assert rows == [], f"в личном диалоге с ботом подсказка не пуста: {rows!r}"
    response = _suggest(author, chat.pk, "Робот")
    assert response.status_code == 200
    assert _tokens(response) == set(), "эндпоинт отдал строки в личном диалоге с ботом"


# --- вывод маркера (FR-1172, FR-1183) -----------------------------------------------------------------------------

def test_render_bot_marker_name_with_mark_and_no_staff_link():
    """FR-1172: маркер `@[b<id>]` выводится именем с пометкой «(бот)» и `data-mention="b<id>"`
    без ссылки на карточку; бот вне чата и неизвестный номер остаются текстом."""
    from apps.messenger.services import text as text_service

    author = messenger.make_user(full_name="Автор Вывода")
    member = messenger.make_user(full_name="Пётр Выводной")
    chat = messenger.group(author, [member], title="Чат вывода ботов")
    bot = _bot("Робот Дежурный")
    _add_bot(chat, bot)
    stranger = _bot("Робот Не Тут")

    html = str(text_service.render_plain(f"Привет @[b{bot.pk}], смотри @[b{stranger.pk}] и @[b999999999]",
                                         link_staff=True, chat=chat, viewer=author.user))

    assert f'<span data-mention="b{bot.pk}">Робот Дежурный (бот)</span>' in html, f"вывод маркера бота: {html!r}"
    assert "/staff/" not in html, "маркер бота стал ссылкой на карточку"
    assert 'href="/messenger/' not in html, "маркер бота стал ссылкой на беседу"
    assert f"@[b{stranger.pk}]" in html, "бот вне чата раскрыт"
    assert "@[b999999999]" in html, "неизвестный номер бота раскрыт"

    plain = str(text_service.render_plain(f"@[b{bot.pk}] без чата", link_staff=False))
    assert "Робот Дежурный" in plain, "общая обёртка не раскрыла известного бота"


# --- вектор поиска (FR-1183) --------------------------------------------------------------------------------------

def test_vector_of_bot_message_excludes_b_markers():
    """FR-1183: вектор поиска не содержит маркеров упоминаний, включая `@[b<id>]` — слова
    сообщения бота ищутся, номера маркеров не ищутся."""
    from apps.messenger.services import messages

    author = messenger.make_user(full_name="Автор Вектора")
    member = messenger.make_user(full_name="Пётр Векторный")
    chat = messenger.group(author, [member], title="Чат вектора ботов")
    bot = _bot("Робот Векторный")
    _add_bot(chat, bot)
    text = f"Смена принята @[b{bot.pk}] @[u{member.user.pk}] окончена"

    message = messages.send_as_bot(chat, bot, text)

    with connection.cursor() as cursor:
        cursor.execute("SELECT to_tsvector('russian', regexp_replace(%s, %s, ' ', 'g'))::text",
                       [text, r"@\[[ucb][0-9]{1,9}\]"])
        expected = cursor.fetchone()[0]
        cursor.execute("SELECT search::text FROM messenger_message WHERE id = %s", [message.pk])
        actual = cursor.fetchone()[0]
    assert actual == expected, "вектор сообщения бота содержит маркеры"
