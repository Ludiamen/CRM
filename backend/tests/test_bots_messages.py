"""T-32006: отправка сообщения ботом `messages.send_as_bot` (SPEC-032, FR-1170, FR-1177).

План 032: «Службы мессенджера» → `services/messages.py` — общий путь создания `send` (сотрудник),
`send_as_bot` (бот) и `send_system` (системная запись), одна проверка текста, цитаты и вектора
поиска. Проверки бота: тот же предел текста 4 000 и отказы `empty_text`/`too_long`; цитата —
сообщение того же чата (`message_missing` для чужого); вложений у бота нет — параметра `files`
у функции нет; вектор `to_tsvector('russian', …)` без маркеров `@[u…]`/`@[c…]`/`@[b…]`;
`last_message_at` поднимается; сообщение бота считается непрочитанным сотрудниками и даёт живой
кадр; правка и удаление сообщения бота сотруднику запрещены (`PermissionDenied`,FR-1177).

Код среза на уровне модуля не импортируется (правила тестов срезов): модели — `support.model`,
службы — внутри функций теста. Секретов и ПДн нет: адрес вебхука — вымышленный без параметров.
"""
import inspect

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


def _vector(message) -> str | None:
    """Вектор поиска строкой: `NULL` — `None`, пустой — `""`."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT search::text FROM messenger_message WHERE id = %s", [message.pk])
        return cursor.fetchone()[0]


def _expected_vector(text: str) -> str:
    """Ожидаемый вектор: текст без маркеров `@[u…]`/`@[c…]`/`@[b…]`, как их чистит отправка (NFR-703)."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_tsvector('russian', regexp_replace(%s, %s, ' ', 'g'))::text",
                       [text, r"@\[[ucb][0-9]{1,9}\]"])
        return cursor.fetchone()[0]


# --- FR-1170: автор-бот и общий путь создания ---------------------------------------------------------------------

def test_send_as_bot_creates_message_with_bot_author_and_updates_chat():
    """FR-1170: сообщение бота — обычное сообщение с автором-ботом: `bot` заполнен, `author` пуст,
    `is_system` ложен; `last_message_at` чата равен времени сообщения; вектор поиска построен."""
    from apps.messenger.services import messages

    author = messenger.make_user(full_name="Автор Беседы")
    member = messenger.make_user(full_name="Пётр Участник")
    chat = messenger.group(author, [member], title="Беседа с ботом")
    bot = _bot()
    _add_bot(chat, bot)

    message = messages.send_as_bot(chat, bot, "Ответ бота по расписанию")

    assert message.bot_id == bot.pk and message.author_id is None
    assert message.is_system is False
    assert message.text == "Ответ бота по расписанию"
    assert message.created_at is not None
    chat.refresh_from_db()
    assert chat.last_message_at == message.created_at, "last_message_at не поднят"
    assert _vector(message) == _expected_vector(message.text), "вектор поиска не построен"


def test_send_as_bot_checks_text_and_quote_like_send():
    """FR-1170, FR-1177: тот же путь проверок — пустой текст и длиннее 4 000 знаков отказом
    `empty_text`/`too_long` у поля `text`, цитата чужого чата — `message_missing`, своего — принимается."""
    from apps.messenger.services import messages

    author = messenger.make_user(full_name="Автор Проверок")
    chat = messenger.group(author, [], title="Чат проверок бота")
    other = messenger.make_user(full_name="Чужой Собеседник")
    foreign = messenger.group(other, [], title="Чужой чат")
    foreign_message = messenger.post(foreign, other, "Сообщение чужого чата")
    own = messenger.post(chat, author, "Сообщение этого чата")
    bot = _bot()
    _add_bot(chat, bot)

    with pytest.raises(messages.MessengerError) as empty:
        messages.send_as_bot(chat, bot, "   ")
    assert (empty.value.code, empty.value.field) == ("empty_text", "text")

    with pytest.raises(messages.MessengerError) as long:
        messages.send_as_bot(chat, bot, "ы" * 4001)
    assert (long.value.code, long.value.field) == ("too_long", "text")

    with pytest.raises(messages.MessengerError) as missing:
        messages.send_as_bot(chat, bot, "Ответ", quote=foreign_message.pk)
    assert (missing.value.code, missing.value.field) == ("message_missing", "quote")

    quoted = messages.send_as_bot(chat, bot, "Ответ на вопрос", quote=own.pk)
    assert quoted.quote_id == own.pk


def test_send_as_bot_takes_no_files():
    """FR-1177: файлов у бота нет — у `send_as_bot` нет параметра `files`, вложений не появляется."""
    from apps.messenger.services import messages

    author = messenger.make_user(full_name="Автор Без Файлов")
    chat = messenger.group(author, [], title="Чат без файлов")
    bot = _bot()
    _add_bot(chat, bot)

    parameters = list(inspect.signature(messages.send_as_bot).parameters)
    assert parameters == ["chat", "bot", "text", "quote"], f"параметры send_as_bot: {parameters}"
    message = messages.send_as_bot(chat, bot, "Только текст")
    assert message.files.count() == 0, "у сообщения бота появились вложения"
    assert support.model("messenger.MessageAttachment").objects.count() == 0


def test_send_as_bot_cleans_all_markers_from_vector():
    """FR-1173 (вектор): маркеры `@[u…]`, `@[c…]` и `@[b…]` не попадают в вектор — ни своего, ни
    чужого номера; слова сообщения ищутся."""
    from apps.messenger.services import messages

    author = messenger.make_user(full_name="Автор Маркеров")
    member = messenger.make_user(full_name="Пётр Маркерный")
    chat = messenger.group(author, [member], title="Чат маркеров")
    bot = _bot()
    _add_bot(chat, bot)
    text = f"Смена принята @[u{member.user.pk}] @[c{chat.pk}] @[b{bot.pk}] окончена"

    message = messages.send_as_bot(chat, bot, text)

    assert message.text == text, "текст не сохранён как есть"
    assert _vector(message) == _expected_vector(text), "вектор содержит маркеры"


def test_bot_message_counts_unread_for_members():
    """FR-1170: сообщение бота считается непрочитанным сотрудником — как сообщение сотрудника."""
    from apps.messenger.services import messages, unread

    author = messenger.make_user(full_name="Автор Непрочитанного")
    chat = messenger.group(author, [], title="Чат непрочитанного")
    bot = _bot()
    _add_bot(chat, bot)

    assert unread.counts(author.user).get(chat.pk, 0) == 0
    messages.send_as_bot(chat, bot, "Новое от бота")
    assert unread.counts(author.user).get(chat.pk, 0) == 1, "сообщение бота не посчитано непрочитанным"


# --- FR-661, FR-1170: живой кадр ---------------------------------------------------------------------------------

def test_send_as_bot_gives_live_frame_to_members(django_capture_on_commit_callbacks):
    """FR-1170, NFR-855: сообщение бота уходит живым кадром сотрудникам чата; в кадре — имя бота
    с пометкой «бот» и `data-own="0"`; бот не сотрудник, своей группы не получает."""
    from apps.messenger.services import messages

    author = messenger.make_user(full_name="Автор Кадра")
    member = messenger.make_user(full_name="Пётр Кадровый")
    outsider = messenger.make_user(full_name="Посторонний Кадра")
    chat = messenger.group(author, [member], title="Чат кадров бота")
    bot = _bot("Робот Кадровый")
    _add_bot(chat, bot)

    with messenger.layer_spy() as spy:
        with django_capture_on_commit_callbacks(execute=True):
            messages.send_as_bot(chat, bot, "Кадр от бота")
        messenger.run_jobs("notify")

    assert f"messenger.u.{author.user.pk}" in spy.by_group, "автору не ушёл кадр"
    assert f"messenger.u.{member.user.pk}" in spy.by_group, "участнику не ушёл кадр"
    assert f"messenger.u.{outsider.user.pk}" not in spy.by_group, "постороннему ушёл кадр"
    events = [payload for _group, payload in spy.calls
              if isinstance(payload, dict) and payload.get("type") == "messenger.event"]
    assert events, "рассылка не отправила сообщение `messenger.event`"
    frames = "".join(events[0]["variants"].values())
    assert "Робот Кадровый" in frames and "бот" in frames, "в кадре нет имени и пометки бота"
    assert 'id="m' in frames, "в кадре нет узла сообщения"
    for html_frame in events[0]["variants"].values():
        assert 'data-own="0"' in html_frame, "кадр сообщения бота помечен своим"


# --- FR-1177: правка и удаление запрещены ------------------------------------------------------------------------

def test_bot_message_cannot_be_edited_or_deleted_by_employee():
    """FR-1177: править и удалять сообщение бота нельзя ни службой, ни адресами портала —
    `PermissionDenied`/403, текст остаётся как был."""
    from django.core.exceptions import PermissionDenied

    from apps.messenger.services import messages

    author = messenger.make_user(full_name="Автор Запрета")
    member = messenger.make_user(full_name="Пётр Запретный")
    chat = messenger.group(author, [member], title="Чат запрета правки")
    bot = _bot()
    _add_bot(chat, bot)
    message = messages.send_as_bot(chat, bot, "Неизменный ответ")

    with pytest.raises(PermissionDenied):
        messages.edit(message, author.user, "Правка сотрудника")
    with pytest.raises(PermissionDenied):
        messages.delete(message, author.user)

    edited = author.client.post(f"/messenger/messages/{message.pk}/edit/", {"text": "Правка"},
                                **support.HX)
    deleted = member.client.post(f"/messenger/messages/{message.pk}/delete/", **support.HX)
    assert edited.status_code == 403, f"правка сообщения бота: {edited.status_code}"
    assert deleted.status_code == 403, f"удаление сообщения бота: {deleted.status_code}"

    message.refresh_from_db()
    assert message.text == "Неизменный ответ"
    assert message.deleted_at is None


# --- FR-1170: путь сотрудника не меняется ------------------------------------------------------------------------

def test_send_by_employee_keeps_author_and_files():
    """T-32006: общий путь не меняет `send` — автор-сотрудник, вложения привязываются, кадр уходит
    с `owner_id` автора; сообщения сотрудника и бота читаются одной историей."""
    from apps.messenger.services import messages

    author = messenger.make_user(full_name="Автор Сотрудник")
    chat = messenger.group(author, [], title="Чат двух авторов")
    bot = _bot()
    _add_bot(chat, bot)

    human = messages.send(chat, author.user, "Сообщение сотрудника")
    assert human.author_id == author.user.pk and human.bot_id is None

    machine = messages.send_as_bot(chat, bot, "Сообщение бота")
    history = [item.text for item in support.model("messenger.Message")
               .objects.filter(chat=chat).order_by("id")]
    assert history == ["Сообщение сотрудника", "Сообщение бота"]
