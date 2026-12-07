"""T-32010: уведомления о сообщении бота и склейка (SPEC-032, FR-1182; ADR-0032, п. 15).

План 032: «Службы мессенджера» → `notify_rules`. Сообщение бота — обычное новое сообщение:
получатели-сотрудники получают «Бот <имя>: новое сообщение в чате «<название>»», при маркере
`@[u<id>]` упомянутый — «Бот <имя> упомянул вас в чате «<название>»»; боту уведомления не
строятся (он не сотрудник и в получателях не появляется); новые виды не добавляются —
`messenger.message` и `messenger.mention`. Склейка считает сообщения ботов: у вида
`messenger.message` текст «Новых сообщений: N …» включает сообщения с автором-ботом
(`is_system=false`, не свои), системные записи не считает.

Код среза на уровне модуля не импортируется (правила тестов срезов): модели — `support.model`,
службы — внутри функций теста. Секретов и ПДн нет: адрес вебхука — вымышленный без параметров.
"""
from datetime import timedelta

import pytest
from django.utils import timezone

from tests import support
from tests import support_messenger as messenger

pytestmark = pytest.mark.django_db

MESSAGE_KIND, MENTION_KIND = "messenger.message", "messenger.mention"
HOOK = "https://bots.example.com/hook"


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


def _notes(user=None, kind: str | None = None):
    rows = support.model("notify.Notification").objects.filter(kind__startswith="messenger.")
    if user is not None:
        rows = rows.filter(user=getattr(user, "user", user))
    if kind is not None:
        rows = rows.filter(kind=kind)
    return rows


def _kinds_of(user) -> list[str]:
    return list(_notes(user=user).order_by("pk").values_list("kind", flat=True))


def _send(chat, author, text: str):
    from apps.messenger.services import messages

    return messages.send(chat, author.user, text)


def _send_bot(chat, bot, text: str):
    from apps.messenger.services import messages

    return messages.send_as_bot(chat, bot, text)


# --- FR-1182: уведомления сотрудникам -----------------------------------------------------------------------------

def test_bot_message_notifies_members_with_bot_prefix():
    """FR-1182: участники чата получают обычный вид `messenger.message` с текстом
    «Бот <имя>: новое сообщение в чате «<название>»»; уведомлений ровно по числу сотрудников,
    боту уведомлений нет; новых видов не появляется."""
    author = messenger.make_user(full_name="Автор Уведомлений")
    member = messenger.make_user(full_name="Пётр Получатель")
    outsider = messenger.make_user(full_name="Посторонний Сотрудник")
    chat = messenger.group(author, [member], title="Беседа уведомлений")
    bot = _bot("Робот Извещатель")
    _add_bot(chat, bot)

    _send_bot(chat, bot, "Ответ по заявке готов")

    assert _kinds_of(member.user) == [MESSAGE_KIND], "участнику не ушло одно уведомление о сообщении"
    note = _notes(member.user, MESSAGE_KIND).get()
    assert note.text == "Бот Робот Извещатель: новое сообщение в чате «Беседа уведомлений»", (
        f"текст уведомления: {note.text!r}")
    assert _kinds_of(author.user) == [MESSAGE_KIND], "автору-сотруднику не ушло уведомление о сообщении бота"
    assert not _notes(user=outsider.user).exists(), "постороннему ушло уведомление"
    assert _notes().count() == 2, f"уведомлений не по числу сотрудников: {_notes().count()}"
    kinds = {row.kind for row in _notes()}
    assert kinds == {MESSAGE_KIND}, "появился новый вид уведомлений"


def test_bot_message_mention_gives_mention_kind():
    """FR-1182: маркер `@[u<id>]` в сообщении бота даёт упомянутому вид `messenger.mention` с
    текстом «Бот <имя> упомянул вас в чате «<название>»»; остальные участники — обычный вид."""
    author = messenger.make_user(full_name="Автор Упоминания")
    mentioned = messenger.make_user(full_name="Алиса Упомянутая")
    other = messenger.make_user(full_name="Борис Молчащий")
    chat = messenger.group(author, [mentioned, other], title="Беседа упоминаний бота")
    bot = _bot("Робот Упоминатель")
    _add_bot(chat, bot)

    _send_bot(chat, bot, f"@[u{mentioned.user.pk}] проверьте наряд")

    assert _kinds_of(mentioned.user) == [MENTION_KIND], "упомянутому не ушло одно «упомянул»"
    note = _notes(mentioned.user, MENTION_KIND).get()
    assert note.text == "Бот Робот Упоминатель упомянул вас в чате «Беседа упоминаний бота»", (
        f"текст уведомления об упоминании: {note.text!r}")
    assert _kinds_of(other.user) == [MESSAGE_KIND], "обычному участнику не ушло уведомление о сообщении"
    assert _kinds_of(author.user) == [MESSAGE_KIND], "создателю не ушло уведомление о сообщении бота"
    assert _notes(kind=MENTION_KIND).count() == 1, "вид «упоминание» создан не только упомянутому"


def test_personal_bot_dialog_notifies_the_employee():
    """FR-1182, FR-1171 (сценарий 2.3): в личном диалоге ответ бота даёт сотруднику обычное
    уведомление с названием диалога — именем бота; число непрочитанного растёт."""
    from apps.messenger.services import chats, messages, unread

    viewer = messenger.make_user(full_name="Собеседник Диалога")
    bot = _bot("Робот Личный")
    chat = chats.personal_bot(viewer.user, bot)
    messages.send(chat, viewer.user, "Вопрос")

    messages.send_as_bot(chat, bot, "Ответ")

    note = _notes(viewer.user, MESSAGE_KIND).latest("pk")
    assert note.text == "Бот Робот Личный: новое сообщение в чате «Робот Личный»", (
        f"текст уведомления личного диалога: {note.text!r}")
    assert note.object_ref == f"messenger.chat:{chat.pk}"
    assert unread.counts(viewer.user).get(chat.pk, 0) == 1, "непрочитанное личного диалога не выросло"
    assert _notes().count() == 1, "уведомления созданы не только сотруднику"


# --- FR-1182: склейка ---------------------------------------------------------------------------------------------

def test_coalesce_counts_bot_messages():
    """FR-1182: склейка `messenger.message` считает сообщения ботов: сообщение сотрудника и ответ
    бота дают одно непрочитанное «Новых сообщений: 2 …»; свои сообщения и системные записи
    получателя не считаются."""
    author = messenger.make_user(full_name="Автор Склейки")
    member = messenger.make_user(full_name="Пётр Читатель")
    chat = messenger.group(author, [member], title="Беседа склейки ботов")
    bot = _bot("Робот Склейщик")
    _add_bot(chat, bot)

    _send(chat, author, "Первое")
    assert _notes(member.user, MESSAGE_KIND).count() == 1

    _send_bot(chat, bot, "Второе — от бота")

    note = _notes(member.user, MESSAGE_KIND).get()
    assert note.text == "Новых сообщений: 2 в чате «Беседа склейки ботов»", (
        f"текст склейки: {note.text!r}")

    from apps.messenger.services import messages as message_service
    from apps.messenger.services import notify_rules

    _send(chat, member, "Своё не считается")
    message_service.send_system(chat, "Системная запись не считается")
    ref = f"messenger.chat:{chat.pk}"
    since = note.created_at - timedelta(hours=1)
    text = notify_rules.message_coalesce_text(member.user.pk, ref, since)
    assert text == "Новых сообщений: 3 в чате «Беседа склейки ботов»", (
        f"склейка не считает сообщение бота или считает своё/системное: {text!r}")


def test_coalesce_texts_batch_counts_bot_messages():
    """FR-1182: пакетная склейка (`message_coalesce_texts`) считает сообщения ботов тем же
    правилом — одним запросом на всех получателей чата."""
    from apps.messenger.services import notify_rules

    author = messenger.make_user(full_name="Автор Пакета")
    first = messenger.make_user(full_name="Пётр Первый")
    second = messenger.make_user(full_name="Анна Вторая")
    chat = messenger.group(author, [first, second], title="Беседа пакета")
    bot = _bot("Робот Пакетный")
    _add_bot(chat, bot)

    since = timezone.now() - timedelta(minutes=5)
    _send_bot(chat, bot, "Сообщение бота")
    _send(chat, author, "Сообщение сотрудника")

    items = [(first.user.pk, f"messenger.chat:{chat.pk}", since),
             (second.user.pk, f"messenger.chat:{chat.pk}", since)]
    texts = notify_rules.message_coalesce_texts(items)
    assert texts == ["Новых сообщений: 3 в чате «Беседа пакета»",
                     "Новых сообщений: 3 в чате «Беседа пакета»"], f"тексты пакета: {texts!r}"
