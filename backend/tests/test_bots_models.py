"""T-32001: модели ботов и миграция `messenger 0006_chat_bots` (SPEC-032, FR-1168…FR-1170, FR-1174, FR-1179).

План 032: «Модель данных `messenger 0006_chat_bots`» — `Bot`, `BotChat`, `BotCommand`, `BotDelivery`,
`Message.bot` и ограничение `messenger_message_author_chk` вместо `messenger_message_system_chk`;
имена ограничений и индексов — как в плане и не длиннее 30 знаков. Как в `test_messenger_models.py`,
каждое ограничение проверяется дважды: по имени в `Meta.constraints`/`Meta.indexes` и поведением базы
(`IntegrityError` в `transaction.atomic()`). Службы среза не нужны: строки создаются прямыми записями
помощников. Модели берутся лениво (`support.model("messenger.Bot")`), миграция — `importlib`, поэтому
сбор проходит до появления кода. Секретов и ПДн нет.
"""
import importlib

import pytest
from django.db import IntegrityError, models, transaction
from django.db.models import (
    CharField,
    CheckConstraint,
    DateTimeField,
    Index,
    JSONField,
    PositiveSmallIntegerField,
    Q,
    TextField,
    UniqueConstraint,
)
from django.utils import timezone

from tests import support
from tests import support_messenger as sm

pytestmark = pytest.mark.django_db

# адреса без сети и без параметров: модель хранит строку, проверяет её служба (FR-1176)
HOOK = "https://bots.example.com/hook"


# --- разбор модели (помощники только этого файла, как в test_messenger_models.py) --------------------------------

def _field(model, name):
    return model._meta.get_field(name)


def _constraint(model, name):
    """Ограничение модели по имени; при отсутствии — имена того, что объявлено."""
    found = [item for item in model._meta.constraints if item.name == name]
    assert found, f"нет ограничения {name!r}: {sorted(item.name for item in model._meta.constraints)}"
    return found[0]


def _index(model, name):
    found = [item for item in model._meta.indexes if item.name == name]
    assert found, f"нет индекса {name!r}: {sorted(item.name for item in model._meta.indexes)}"
    index = found[0]
    assert isinstance(index, Index)
    return index


def _bot(name="Бот приёма", **extra):
    """Строка бота прямой записью: активен, без токена, автор и даты заполнены; сеть не зовётся."""
    Bot = support.model("messenger.Bot")
    now = timezone.now()
    return Bot.objects.create(name=name, webhook_url=HOOK, state="active",
                              created_by=support.make_employee(), created_at=now, updated_at=now, **extra)


# --- FR-1168, FR-1179: Bot --------------------------------------------------------------------------------------

def test_bot_fields_state_choices_and_partial_ci_name_unique():
    """FR-1168, FR-1179 (план 032, «Bot»): имя — 100 знаков, адрес — `URLField(500)`, состояние —
    `active`/`disabled`, токен — SHA-256 (64, `null`, уникален) и Fernet-копия `TextField`; автор
    создания — `PROTECT`, даты создания/изменения/мягкого удаления. Уникальность имени — частичная
    (`deleted_at IS NULL`) и без учёта регистра (`Lower`): «ПРИЁМ ЗАЯВОК» отвергается базой, имя
    удалённого бота освобождается; индексы `(state, deleted_at)` и `(created_by)`."""
    Bot = support.model("messenger.Bot")

    assert tuple(Bot.State.values) == ("active", "disabled")
    name = _field(Bot, "name")
    assert isinstance(name, CharField) and name.max_length == 100
    webhook = _field(Bot, "webhook_url")
    assert isinstance(webhook, models.URLField) and webhook.max_length == 500
    state = _field(Bot, "state")
    assert isinstance(state, CharField) and state.max_length == 16
    assert dict(state.choices) == {"active": "активен", "disabled": "выключен"}
    token_hash = _field(Bot, "token_hash")
    assert isinstance(token_hash, CharField) and token_hash.max_length == 64
    assert token_hash.null and token_hash.unique, "хэш токена уникален, у стёртого — NULL"
    assert isinstance(_field(Bot, "token_encrypted"), TextField)
    created_by = _field(Bot, "created_by")
    assert created_by.remote_field.model._meta.label == "core.User"
    assert created_by.remote_field.on_delete is models.PROTECT
    assert isinstance(_field(Bot, "created_at"), DateTimeField)
    assert isinstance(_field(Bot, "updated_at"), DateTimeField)
    deleted_at = _field(Bot, "deleted_at")
    assert isinstance(deleted_at, DateTimeField) and deleted_at.null and deleted_at.blank

    uniq = _constraint(Bot, "messenger_bot_name_uniq")
    assert isinstance(uniq, UniqueConstraint)
    assert uniq.condition == Q(deleted_at__isnull=True), "уникальность имени — только среди неудалённых"
    assert [type(expr).__name__ for expr in uniq.expressions] == ["Lower"], "имя сворачивается в Lower"
    assert tuple(_index(Bot, "messenger_bot_state_idx").fields) == ("state", "deleted_at")
    assert tuple(_index(Bot, "messenger_bot_creator_idx").fields) == ("created_by",)

    first = _bot("Приём заявок")
    assert (first.state, first.token_hash, first.token_encrypted) == ("active", None, "")
    with pytest.raises(IntegrityError), transaction.atomic():
        _bot("ПРИЁМ ЗАЯВОК")
    Bot.objects.filter(pk=first.pk).update(deleted_at=timezone.now())
    assert _bot("приём заявок").pk != first.pk, "имя удалённого бота свободно"
    with pytest.raises(models.ProtectedError):
        first.created_by.delete()


def test_bot_token_hash_unique_column():
    """FR-1179 (план 032, «Bot»): хэш токена — уникальный столбец: два бота с одним хэшем невозможны,
    стёртые токены (NULL) друг другу не мешают."""
    Bot = support.model("messenger.Bot")

    _bot("Первый", token_hash="a" * 64, token_encrypted="копия" + "-один")
    with pytest.raises(IntegrityError), transaction.atomic():
        _bot("Второй", token_hash="a" * 64)
    _bot("Третий", token_hash="b" * 64)
    _bot("Четвёртый")  # без токена — NULL, не мешает остальным NULL


# --- FR-1169: BotChat -------------------------------------------------------------------------------------------

def test_botchat_pair_unique_index_and_cascades():
    """FR-1169 (план 032, «BotChat»): строка одна на пару «бот, чат» (`messenger_botchat_uniq`),
    индекс `(chat, bot)`; бот и чат удаляются вместе со строкой (`CASCADE`), добавивший — `PROTECT`;
    обратные связи — `bot.chats` и `chat.bots`; кто и когда добавил — `added_by`/`added_at`."""
    Bot, BotChat, Chat = (support.model("messenger.Bot"), support.model("messenger.BotChat"),
                          support.model("messenger.Chat"))

    uniq = _constraint(BotChat, "messenger_botchat_uniq")
    assert isinstance(uniq, UniqueConstraint)
    assert tuple(uniq.fields) == ("bot", "chat")
    assert uniq.condition is None, "уникальность пары — полная"
    assert tuple(_index(BotChat, "messenger_botchat_chat_idx").fields) == ("chat", "bot")
    bot_field = _field(BotChat, "bot")
    assert bot_field.remote_field.model is Bot and bot_field.remote_field.on_delete is models.CASCADE
    assert bot_field.remote_field.related_name == "chats"
    chat_field = _field(BotChat, "chat")
    assert chat_field.remote_field.model is Chat and chat_field.remote_field.on_delete is models.CASCADE
    assert chat_field.remote_field.related_name == "bots"
    added_by = _field(BotChat, "added_by")
    assert added_by.remote_field.model._meta.label == "core.User"
    assert added_by.remote_field.on_delete is models.PROTECT
    assert isinstance(_field(BotChat, "added_at"), DateTimeField)

    actor = support.make_employee()
    bot = _bot()
    chat = sm.group(actor, [])
    row = BotChat.objects.create(bot=bot, chat=chat, added_by=actor, added_at=timezone.now())
    with pytest.raises(IntegrityError), transaction.atomic():
        BotChat.objects.create(bot=bot, chat=chat, added_by=actor, added_at=timezone.now())
    assert list(bot.chats.values_list("chat_id", flat=True)) == [chat.pk], "bot.chats — строки участия"
    assert list(chat.bots.values_list("bot_id", flat=True)) == [bot.pk], "chat.bots — строки участия"
    with pytest.raises(models.ProtectedError):
        actor.delete()

    Chat.objects.filter(pk=chat.pk).delete()
    assert not BotChat.objects.filter(pk=row.pk).exists(), "строка уходит вместе с чатом"
    second_chat = sm.group(actor, [])
    second = BotChat.objects.create(bot=bot, chat=second_chat, added_by=actor, added_at=timezone.now())
    Bot.objects.filter(pk=bot.pk).delete()
    assert not BotChat.objects.filter(pk=second.pk).exists(), "строка уходит вместе с ботом"


# --- FR-1173: BotCommand ----------------------------------------------------------------------------------------

def test_botcommand_name_and_pair_unique():
    """FR-1173 (план 032, «BotCommand»): команда — имя без слэша (32 знака) у бота; пара «бот, имя»
    уникальна (`messenger_botcmd_uniq`), у разных ботов имя может совпадать; бот владеет списком
    `bot.commands`, строка уходит вместе с ботом (`CASCADE`)."""
    Bot, BotCommand = support.model("messenger.Bot"), support.model("messenger.BotCommand")

    name = _field(BotCommand, "name")
    assert isinstance(name, CharField) and name.max_length == 32
    assert isinstance(_field(BotCommand, "created_at"), DateTimeField)
    bot_field = _field(BotCommand, "bot")
    assert bot_field.remote_field.model is Bot and bot_field.remote_field.on_delete is models.CASCADE
    assert bot_field.remote_field.related_name == "commands"
    uniq = _constraint(BotCommand, "messenger_botcmd_uniq")
    assert isinstance(uniq, UniqueConstraint)
    assert tuple(uniq.fields) == ("bot", "name")

    first, second = _bot("Первый"), _bot("Второй")
    now = timezone.now()
    command = BotCommand.objects.create(bot=first, name="help", created_at=now)
    with pytest.raises(IntegrityError), transaction.atomic():
        BotCommand.objects.create(bot=first, name="help", created_at=now)
    BotCommand.objects.create(bot=second, name="help", created_at=now)
    assert first.commands.count() == 1 and second.commands.count() == 1
    Bot.objects.filter(pk=first.pk).delete()
    assert not BotCommand.objects.filter(pk=command.pk).exists(), "команды уходят вместе с ботом"


# --- FR-1174: BotDelivery ---------------------------------------------------------------------------------------

def test_botdelivery_fields_one_per_message_and_protect():
    """FR-1174 (план 032, «BotDelivery»): вид события `private`/`mention`/`command`, состояние
    `waiting`/`sending`/`sent`/`failed`/`skipped`, очередь `due_at`/`enqueued_at`/`lease_until`,
    счётчик попыток, журнал `log` без текста; пара «бот, сообщение» уникальна — на одно сообщение
    одному боту не больше одной доставки; индексы `(state, due_at)` и `(bot, -created_at)`;
    получатель — `PROTECT`, чат и сообщение — `CASCADE`."""
    Bot, BotDelivery = support.model("messenger.Bot"), support.model("messenger.BotDelivery")

    assert tuple(BotDelivery.Trigger.values) == ("private", "mention", "command")
    assert tuple(BotDelivery.State.values) == ("waiting", "sending", "sent", "failed", "skipped")
    trigger = _field(BotDelivery, "trigger")
    assert isinstance(trigger, CharField) and trigger.max_length == 16
    state = _field(BotDelivery, "state")
    assert isinstance(state, CharField) and state.max_length == 16
    command = _field(BotDelivery, "command")
    assert isinstance(command, CharField) and command.max_length == 32 and command.blank
    for field_name in ("due_at", "enqueued_at", "lease_until"):
        field = _field(BotDelivery, field_name)
        assert isinstance(field, DateTimeField) and field.null and field.blank
    assert isinstance(_field(BotDelivery, "attempts"), PositiveSmallIntegerField)
    assert isinstance(_field(BotDelivery, "log"), JSONField)
    reason = _field(BotDelivery, "reason")
    assert isinstance(reason, CharField) and reason.max_length == 32 and reason.blank
    assert isinstance(_field(BotDelivery, "created_at"), DateTimeField)

    uniq = _constraint(BotDelivery, "messenger_botdelivery_uniq")
    assert isinstance(uniq, UniqueConstraint)
    assert tuple(uniq.fields) == ("bot", "message")
    assert tuple(_index(BotDelivery, "messenger_botdelivery_due_idx").fields) == ("state", "due_at")
    assert tuple(_index(BotDelivery, "messenger_botdelivery_bot_idx").fields) == ("bot", "-created_at")
    bot_field = _field(BotDelivery, "bot")
    assert bot_field.remote_field.model is Bot and bot_field.remote_field.on_delete is models.PROTECT
    assert bot_field.remote_field.related_name == "deliveries"
    for field_name in ("chat", "message"):
        field = _field(BotDelivery, field_name)
        assert field.remote_field.on_delete is models.CASCADE
        assert field.remote_field.related_name == "+", f"{field_name}: обратной связи нет"

    author = support.make_employee()
    chat = sm.group(author, [])
    first, second = _bot("Первый"), _bot("Второй")
    message = sm.post(chat, author, text="Сообщение для доставки")
    now = timezone.now()
    delivery = BotDelivery.objects.create(bot=first, chat=chat, message=message, trigger="private",
                                          state="waiting", due_at=now, attempts=0, log=[],
                                          created_at=now)
    with pytest.raises(IntegrityError), transaction.atomic():
        BotDelivery.objects.create(bot=first, chat=chat, message=message, trigger="mention",
                                   state="waiting", due_at=now, attempts=0, log=[], created_at=now)
    BotDelivery.objects.create(bot=second, chat=chat, message=message, trigger="command", command="help",
                               state="waiting", due_at=now, attempts=0, log=[], created_at=now)
    assert first.deliveries.filter(pk=delivery.pk).count() == 1

    with pytest.raises(models.ProtectedError):
        Bot.objects.filter(pk=first.pk).delete()
    support.model("messenger.Message").objects.filter(pk=message.pk).delete()
    assert not BotDelivery.objects.filter(pk=delivery.pk).exists(), "доставка уходит вместе с сообщением"


# --- FR-1170: Message.bot и ограничение автора -------------------------------------------------------------------

def test_message_bot_field_and_author_constraint():
    """FR-1170 (план 032, «Message»: третий вид автора): `bot` — необязательная ссылка `PROTECT`
    с обратной связью `bot.messages` и индексом `(bot, -created_at)`; ограничение
    `messenger_message_author_chk` вместо `messenger_message_system_chk`: системная запись — без
    автора и без бота, обычная — ровно один из двух; бот с сообщениями не удаляется."""
    Bot, Message = support.model("messenger.Bot"), support.model("messenger.Message")

    bot_field = _field(Message, "bot")
    assert bot_field.remote_field.model is Bot
    assert bot_field.remote_field.on_delete is models.PROTECT
    assert bot_field.remote_field.related_name == "messages"
    assert bot_field.null and bot_field.blank
    assert tuple(_index(Message, "messenger_message_bot_idx").fields) == ("bot", "-created_at")

    names = sorted(item.name for item in Message._meta.constraints)
    assert "messenger_message_author_chk" in names, f"нет ограничения автора: {names}"
    assert "messenger_message_system_chk" not in names, "прежнее ограничение заменено (план 032)"
    constraint = _constraint(Message, "messenger_message_author_chk")
    assert isinstance(constraint, CheckConstraint)
    assert constraint.condition is not None

    author = support.make_employee()
    chat = sm.group(author, [])
    bot = _bot()
    now = timezone.now()
    Message.objects.create(chat=chat, author=author, is_system=False, text="от сотрудника", created_at=now)
    Message.objects.create(chat=chat, author=None, bot=bot, is_system=False, text="от бота", created_at=now)
    assert bot.messages.filter(chat=chat).count() == 1
    with pytest.raises(IntegrityError), transaction.atomic():
        Message.objects.create(chat=chat, author=author, bot=bot, is_system=False, text="оба", created_at=now)
    with pytest.raises(IntegrityError), transaction.atomic():
        Message.objects.create(chat=chat, author=None, bot=None, is_system=False, text="никто", created_at=now)
    Message.objects.create(chat=chat, author=None, bot=None, is_system=True, text="системная", created_at=now)
    with pytest.raises(IntegrityError), transaction.atomic():
        Message.objects.create(chat=chat, author=author, bot=None, is_system=True, text="система", created_at=now)
    with pytest.raises(IntegrityError), transaction.atomic():
        Message.objects.create(chat=chat, author=None, bot=bot, is_system=True, text="система", created_at=now)
    with pytest.raises(models.ProtectedError):
        Bot.objects.filter(pk=bot.pk).delete()


# --- FR-1168…FR-1174: миграция 0006_chat_bots -------------------------------------------------------------------

def test_migration_0006_creates_models_adds_field_and_swaps_constraint():
    """T-32001 (план 032): `messenger 0006_chat_bots` зависит от `0005_messagereminder`, создаёт
    ровно четыре модели ботов; у сообщения снимается `messenger_message_system_chk`, ставится
    `messenger_message_author_chk`, поле `bot` и индекс `messenger_message_bot_idx`; полей и
    ограничений, кроме перечисленных планом, миграция не трогает; имена не длиннее 30 знаков."""
    from django.db import migrations

    module = importlib.import_module("apps.messenger.migrations.0006_chat_bots")
    assert ("messenger", "0005_messagereminder") in module.Migration.dependencies

    operations = module.Migration.operations
    created = {op.name for op in operations if isinstance(op, migrations.CreateModel)}
    assert created == {"Bot", "BotChat", "BotCommand", "BotDelivery"}, \
        f"0006_chat_bots создаёт не четыре модели: {sorted(created)}"

    added = {(op.model_name, op.name) for op in operations if isinstance(op, migrations.AddField)}
    assert ("message", "bot") in added, "нет поля Message.bot"
    assert added == {("bot", "created_by"), ("message", "bot"), ("botchat", "added_by"),
                     ("botchat", "bot"), ("botchat", "chat"), ("botcommand", "bot"),
                     ("botdelivery", "bot"), ("botdelivery", "chat"),
                     ("botdelivery", "message")}, f"лишние поля: {sorted(added)}"

    removed = [(op.model_name, op.name) for op in operations
               if isinstance(op, migrations.RemoveConstraint)]
    assert removed == [("message", "messenger_message_system_chk")], \
        f"снимается не только прежнее ограничение: {removed}"

    constraints = {(op.model_name, op.constraint.name) for op in operations
                   if isinstance(op, migrations.AddConstraint)}
    assert constraints == {
        ("message", "messenger_message_author_chk"),
        ("bot", "messenger_bot_name_uniq"),
        ("botchat", "messenger_botchat_uniq"),
        ("botcommand", "messenger_botcmd_uniq"),
        ("botdelivery", "messenger_botdelivery_uniq"),
    }, f"ограничения миграции: {sorted(constraints)}"

    indexes = {(op.model_name, op.index.name) for op in operations if isinstance(op, migrations.AddIndex)}
    assert ("message", "messenger_message_bot_idx") in indexes
    assert indexes == {
        ("message", "messenger_message_bot_idx"),
        ("bot", "messenger_bot_state_idx"),
        ("bot", "messenger_bot_creator_idx"),
        ("botchat", "messenger_botchat_chat_idx"),
        ("botdelivery", "messenger_botdelivery_due_idx"),
        ("botdelivery", "messenger_botdelivery_bot_idx"),
    }, f"индексы миграции: {sorted(indexes)}"

    names = sorted({name for _, name in constraints} | {name for _, name in indexes})
    assert not [name for name in names if len(name) > 30], f"имена длиннее 30 знаков: {names}"
