"""Модели мессенджера (срез 008, PLAN-008, «Модель данных» → «Приложение `messenger`»; срез 032, PLAN-032, «Модель данных»).

Чат, участник, отметка прочтения, сообщение, вложение, настройки, реакции, пины, напоминания и
боты (срез 032): бот, участие «бот — чат», команда и доставка. Внешние ключи на модели `org`,
`notify` и `feed` не ставятся: узел структуры в `Chat.unit_id` — число (FR-650), а файл вложения —
строка `core.StoredFile` назначения `messenger`. Имена ограничений и индексов заданы контрактами
срезов (2.2) и не длиннее 30 знаков (решение К5); на них опираются тесты среза и SQL помощников.
"""
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVectorField
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower


class Chat(models.Model):
    """Беседа: личный диалог, группа, чат отдела или «Общий чат» (FR-643, 645, 649…651).

    Строк `ChatMember` у чата отдела и «Общего чата» нет — состав считается на момент просмотра; название чата
    отдела хранится не здесь, его даёт узел (`page.chat_title`). `pair_key` — «<меньший id>:<больший id>» личного
    диалога, `unit_id` — номер узла отдела.
    """

    class Kind(models.TextChoices):
        PERSONAL = "personal", "Личный"
        GROUP = "group", "Групповой"
        DEPARTMENT = "department", "Чат отдела"
        GENERAL = "general", "Общий чат"

    kind = models.CharField(max_length=16, choices=Kind.choices)
    title = models.CharField(max_length=200, blank=True, default="")
    unit_id = models.PositiveIntegerField(null=True, blank=True)
    pair_key = models.CharField(max_length=32, blank=True, default="")
    created_by = models.ForeignKey("core.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField()
    last_message_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        default_permissions = ()
        constraints = [
            models.CheckConstraint(
                condition=(
                    (Q(kind="group") | Q(kind="general")) & ~Q(title="")
                    | Q(kind__in=["personal", "department"]) & Q(title="")
                ),
                name="messenger_chat_title_chk",
            ),
            models.CheckConstraint(
                condition=(
                    Q(kind="department", unit_id__isnull=False)
                    | (~Q(kind="department") & Q(unit_id__isnull=True))
                ),
                name="messenger_chat_unit_chk",
            ),
            models.CheckConstraint(
                condition=(Q(kind="personal") & ~Q(pair_key="")) | (~Q(kind="personal") & Q(pair_key="")),
                name="messenger_chat_pair_chk",
            ),
            models.UniqueConstraint(
                fields=["pair_key"],
                condition=Q(kind="personal"),
                name="messenger_chat_pair_uniq",
            ),
            models.UniqueConstraint(
                fields=["unit_id"],
                condition=Q(kind="department"),
                name="messenger_chat_unit_uniq",
            ),
            models.UniqueConstraint(
                fields=["kind"],
                condition=Q(kind="general"),
                name="messenger_chat_general_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["-last_message_at", "-id"], name="messenger_chat_last_msg_idx"),
            models.Index(fields=["created_by"], name="messenger_chat_created_by_idx"),
        ]


class ChatMember(models.Model):
    """Участник личного или группового чата (FR-646, 647).

    Строка одна на пару «чат, сотрудник» и после выхода: вышедший помечается `left_at`, новой строки не появляется.
    """

    chat = models.ForeignKey(Chat, on_delete=models.CASCADE, related_name="members")
    user = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="+")
    is_creator = models.BooleanField(default=False)
    joined_at = models.DateTimeField()
    left_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=["chat", "user"], name="messenger_chatmember_uniq"),
        ]
        indexes = [
            models.Index(
                fields=["user", "chat"],
                condition=Q(left_at__isnull=True),
                name="messenger_chatmember_user_idx",
            ),
        ]


class ChatRead(models.Model):
    """Отметка прочтения беседы сотрудником (FR-659, 660).

    Отдельная таблица, а не поле `ChatMember.last_read_at`: у чата отдела и «Общего чата» строк участников нет.
    """

    chat = models.ForeignKey(Chat, on_delete=models.CASCADE, related_name="reads")
    user = models.ForeignKey("core.User", on_delete=models.CASCADE, related_name="+")
    last_read_at = models.DateTimeField()

    class Meta:
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=["chat", "user"], name="messenger_chatread_uniq"),
        ]
        indexes = [
            models.Index(fields=["user", "chat"], name="messenger_chatread_user_idx"),
        ]


class Message(models.Model):
    """Сообщение беседы или системная запись (FR-649, 652, 654, 657, 658, 668; SPEC-032, FR-1170).

    Текст хранится как есть (до 4 000 знаков проверяет служба); у системной записи автора нет, у
    удалённой текст пуст. У обычного сообщения автор ровно один — сотрудник или бот
    (`messenger_message_author_chk`). `search` заполняет служба, индекс `GIN` — для сквозного
    поиска.
    """

    chat = models.ForeignKey(Chat, on_delete=models.CASCADE, related_name="messages")
    author = models.ForeignKey("core.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    bot = models.ForeignKey("Bot", on_delete=models.PROTECT, null=True, blank=True, related_name="messages")
    is_system = models.BooleanField(default=False)
    text = models.TextField(blank=True, default="")
    quote = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField()
    edited_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    search = SearchVectorField(null=True)

    class Meta:
        default_permissions = ()
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(is_system=True, author__isnull=True, bot__isnull=True)
                    | Q(is_system=False, author__isnull=False, bot__isnull=True)
                    | Q(is_system=False, author__isnull=True, bot__isnull=False)
                ),
                name="messenger_message_author_chk",
            ),
            models.CheckConstraint(
                condition=Q(deleted_at__isnull=True) | Q(text=""),
                name="messenger_message_deleted_chk",
            ),
        ]
        indexes = [
            models.Index(fields=["chat", "-created_at", "-id"], name="messenger_message_chat_idx"),
            models.Index(fields=["created_at"], name="messenger_message_created_idx"),
            models.Index(fields=["bot", "-created_at"], name="messenger_message_bot_idx"),
            GinIndex(fields=["search"], name="messenger_message_search_gin"),
        ]


class MessageAttachment(models.Model):
    """Вложение сообщения: строка файла ядра назначения `messenger` (FR-662).

    Пока файл не привязан к сообщению, `message` пусто; один файл — одно вложение.
    """

    message = models.ForeignKey(Message, on_delete=models.CASCADE, null=True, blank=True, related_name="files")
    file = models.OneToOneField("core.StoredFile", on_delete=models.PROTECT, related_name="+")
    name = models.CharField(max_length=255)
    thumb = models.CharField(max_length=255, blank=True, default="")
    uploaded_by = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="+")
    uploaded_at = models.DateTimeField()

    class Meta:
        default_permissions = ()
        indexes = [
            models.Index(fields=["message"], name="messenger_attach_message_idx"),
            models.Index(
                fields=["uploaded_by", "uploaded_at"],
                condition=Q(message__isnull=True),
                name="messenger_attach_unbound_idx",
            ),
        ]


class MessengerSettings(models.Model):
    """Настройки мессенджера: одна строка `pk=1` (FR-651, 670).

    Срок хранения — 1…10 лет (по умолчанию 3), «Общий чат» по умолчанию включён; строку создаёт миграция `0002`.
    """

    retention_years = models.PositiveSmallIntegerField(default=3)
    general_chat_enabled = models.BooleanField(default=True)
    updated_at = models.DateTimeField(null=True, blank=True)
    updated_by = models.ForeignKey("core.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+")

    class Meta:
        default_permissions = ()
        constraints = [
            models.CheckConstraint(
                condition=Q(retention_years__gte=1, retention_years__lte=10),
                name="messenger_settings_years_chk",
            ),
        ]

class MessageReaction(models.Model):
    """Реакция сотрудника на сообщение (SPEC-028, FR-1107): одна реакция на пару «сообщение, сотрудник»."""

    class Kind(models.TextChoices):
        LIKE = "like", "Нравится"
        LAUGH = "laugh", "Смеюсь"
        SURPRISE = "surprise", "Удивляюсь"
        SAD = "sad", "Грустно"
        THANKS = "thanks", "Спасибо"

    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="reactions")
    user = models.ForeignKey("core.User", on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    created_at = models.DateTimeField()

    class Meta:
        default_permissions = ()
        constraints = [models.UniqueConstraint(fields=["message", "user"], name="messenger_reaction_msg_user")]
        indexes = [
            models.Index(fields=["message", "kind"], name="messenger_reaction_msg_kind"),
            models.Index(fields=["user"], name="messenger_reaction_user_idx"),
        ]


class ChatPin(models.Model):
    """Личный пин диалога в списке чатов сотрудника (SPEC-028, FR-1110)."""

    user = models.ForeignKey("core.User", on_delete=models.CASCADE, related_name="+")
    chat = models.ForeignKey(Chat, on_delete=models.CASCADE, related_name="pins")
    pinned_at = models.DateTimeField()

    class Meta:
        default_permissions = ()
        constraints = [models.UniqueConstraint(fields=["user", "chat"], name="messenger_chatpin_user_uniq")]
        indexes = [models.Index(fields=["user", "-pinned_at", "-chat_id"], name="messenger_chatpin_order_idx")]


class ChatPinnedMessage(models.Model):
    """Общее закреплённое сообщение чата (SPEC-028, FR-1111): одно на чат."""

    chat = models.OneToOneField(Chat, on_delete=models.CASCADE, related_name="pinned_message")
    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="+")
    pinned_by = models.ForeignKey("core.User", on_delete=models.CASCADE, related_name="+")
    pinned_at = models.DateTimeField()

    class Meta:
        default_permissions = ()


class MessageReminder(models.Model):
    """Личное напоминание о сообщении (SPEC-030, FR-1137): одно ожидающее на пару «сообщение, сотрудник»."""

    class State(models.TextChoices):
        PENDING = "pending", "ждёт"
        SENT = "sent", "отправлено"
        CANCELLED = "cancelled", "отменено"

    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="reminders")
    user = models.ForeignKey("core.User", on_delete=models.CASCADE, related_name="message_reminders")
    remind_at = models.DateTimeField("момент")
    state = models.CharField("состояние", max_length=16, choices=State.choices, default=State.PENDING)
    created_at = models.DateTimeField("создано")
    sent_at = models.DateTimeField("отправлено", null=True, blank=True)

    class Meta:
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(
                fields=["message", "user"],
                condition=Q(state="pending"),
                name="messenger_remind_pending_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["state", "remind_at"], name="messenger_remind_due_idx"),
            models.Index(fields=["user", "state"], name="messenger_remind_user_idx"),
        ]


class Bot(models.Model):
    """Служебный участник чатов (SPEC-032, FR-1168): имя, адрес вебхука, состояние, токен.

    Бот — не сотрудник: учётной записи, ролей и места в справочнике у него нет. Токен хранится
    двумя видами — SHA-256 для проверки и Fernet-копией для заголовка вебхука; `null`/пусто —
    токен стёрт при выключении или удалении. Уникальность имени — среди неудалённых и без учёта
    регистра; удаление мягкое (`deleted_at`), имя остаётся в истории.
    """

    class State(models.TextChoices):
        ACTIVE = "active", "активен"
        DISABLED = "disabled", "выключен"

    name = models.CharField(max_length=100)
    webhook_url = models.URLField(max_length=500)
    state = models.CharField(max_length=16, choices=State.choices, default=State.ACTIVE)
    token_hash = models.CharField(max_length=64, null=True, blank=True, unique=True)
    token_encrypted = models.TextField(blank=True, default="")
    created_by = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                condition=Q(deleted_at__isnull=True),
                name="messenger_bot_name_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["state", "deleted_at"], name="messenger_bot_state_idx"),
            models.Index(fields=["created_by"], name="messenger_bot_creator_idx"),
        ]


class BotChat(models.Model):
    """Участие бота в чате (SPEC-032, FR-1169): связь «бот — чат» для личного, группового и общего."""

    bot = models.ForeignKey(Bot, on_delete=models.CASCADE, related_name="chats")
    chat = models.ForeignKey(Chat, on_delete=models.CASCADE, related_name="bots")
    added_by = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="+")
    added_at = models.DateTimeField()

    class Meta:
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=["bot", "chat"], name="messenger_botchat_uniq"),
        ]
        indexes = [
            models.Index(fields=["chat", "bot"], name="messenger_botchat_chat_idx"),
        ]


class BotCommand(models.Model):
    """Команда бота (SPEC-032, FR-1173): имя без слэша, зарегистрированное ботом через API."""

    bot = models.ForeignKey(Bot, on_delete=models.CASCADE, related_name="commands")
    name = models.CharField(max_length=32)
    created_at = models.DateTimeField()

    class Meta:
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=["bot", "name"], name="messenger_botcmd_uniq"),
        ]


class BotDelivery(models.Model):
    """Доставка события на вебхук бота (SPEC-032, FR-1174): одна на пару «бот, сообщение».

    Очередь с арендой: `due_at` — срок следующей попытки, `lease_until` — до какого момента строка
    считается взятой; `log` — попытки (время, код, класс ошибки) без текста сообщения. Получатель
    — `PROTECT`: строка держит бота, чат и сообщение удаляются вместе с ними.
    """

    class Trigger(models.TextChoices):
        PRIVATE = "private", "личное сообщение"
        MENTION = "mention", "упоминание"
        COMMAND = "command", "команда"

    class State(models.TextChoices):
        WAITING = "waiting", "ждёт"
        SENDING = "sending", "отправляется"
        SENT = "sent", "отправлено"
        FAILED = "failed", "неудача"
        SKIPPED = "skipped", "пропущено"

    bot = models.ForeignKey(Bot, on_delete=models.PROTECT, related_name="deliveries")
    chat = models.ForeignKey(Chat, on_delete=models.CASCADE, related_name="+")
    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="+")
    trigger = models.CharField(max_length=16, choices=Trigger.choices)
    command = models.CharField(max_length=32, blank=True, default="")
    state = models.CharField(max_length=16, choices=State.choices, default=State.WAITING)
    due_at = models.DateTimeField(null=True, blank=True)
    enqueued_at = models.DateTimeField(null=True, blank=True)
    lease_until = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    log = models.JSONField(blank=True, default=list)
    reason = models.CharField(max_length=32, blank=True, default="")
    created_at = models.DateTimeField()

    class Meta:
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=["bot", "message"], name="messenger_botdelivery_uniq"),
        ]
        indexes = [
            models.Index(fields=["state", "due_at"], name="messenger_botdelivery_due_idx"),
            models.Index(fields=["bot", "-created_at"], name="messenger_botdelivery_bot_idx"),
        ]
