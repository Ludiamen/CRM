"""Отправка, правка, удаление и цитата сообщения (срез 008, T-8209; CONTRACT-008, 2.2, 5.2; срез 032, T-32006).

PLAN-008 «Отправка, правка, удаление, цитата». Текст после среза пробелов не пуст, NUL удаляется, предел —
4 000 знаков, упоминаний — 20 разных людей. Цитата — сообщение этого же чата (один уровень; ссылка `SET_NULL`).
Правка — только автором и только живого сообщения; удаление — мягкое (`deleted_at`, пустой текст и вектор),
вложения и файлы удаляются в транзакции, диск — после фиксации. `last_message_at` пересчитывается по живому
последнему сообщению. Вектор поиска — `to_tsvector('russian', …)` без маркеров `@[u…]`/`@[c…]`/`@[b…]`.

PLAN-032 «Службы мессенджера»: общий путь создания записи — `send` (сотрудник), `send_as_bot` (бот,
SPEC-032, FR-1170, FR-1177) и `send_system` (системная запись); одна проверка текста, цитаты и вектора.
Сообщение бота — обычное сообщение с автором-ботом: без вложений, считается непрочитанным, даёт живой кадр
и уведомления сотрудникам; правка и удаление чужим автором закрыта проверкой `author_id`. `send` после
фиксации зовёт `bot_messages.on_message` (T-32011, FR-1172, NFR-846) — события ботам ставятся вне
транзакции записи; `send_as_bot` и `send_system` событий ботам не создают.
"""
import pathlib

from django.conf import settings as django_settings
from django.core.exceptions import PermissionDenied
from django.db import connection, transaction
from django.utils import timezone

from apps.core.models import StoredFile
from apps.core.services import files as core_files
from apps.messenger.models import Chat, Message, MessageAttachment
from apps.core.extensions import Draft
from apps.messenger.services import files as file_service, live, mentions, notify_rules, unread
from apps.messenger.services.errors import MessengerError

TEXT_LIMIT = 4000
FILES_LIMIT = 10


def clean_text(text: str) -> str:
    """NUL удаляется, пробелы по краям срезаются; переносы строк и абзацы сохраняются (FR-652)."""
    return (text or "").replace("\x00", "").strip()


def check_text(text: str) -> str:
    """Проверить текст сообщения; возвращает очищенный или поднимает отказ у поля `text`.

    Предел упоминаний — 20 разных людей и ботов вместе; чаты, как и раньше, в предел не входят
    (SPEC-032, FR-1172).
    """
    if not text:
        raise MessengerError("empty_text", field="text")
    if len(text) > TEXT_LIMIT:
        raise MessengerError("too_long", field="text")
    people, _chats, bots = mentions.extract(text)
    if mentions.over_limit(people, bots):
        raise MessengerError("mentions_limit", field="text")
    return text


def send(chat, author, text, quote=None, files=()) -> Message:
    """Отправить сообщение: проверить текст, цитату и вложения, записать в одной транзакции (FR-652–654).

    После фиксации зовёт `bot_messages.on_message` — события ботам ставятся вне транзакции записи
    (SPEC-032, T-32011; NFR-846).
    """
    clean = check_text(clean_text(text))
    quoted = _quote(chat, quote)
    attachment_ids = _file_ids(files)
    now = timezone.now()
    with transaction.atomic():
        message = Message.objects.create(chat=chat, author=author, is_system=False, text=clean,
                                         quote=quoted, created_at=now)
        if attachment_ids:
            file_service.bind(author, attachment_ids, message)
        _notify(message)
        _finish(chat, message, clean, now, owner_id=author.pk)
        transaction.on_commit(lambda: _bot_event(message))
    return message


def _bot_event(message) -> None:
    """События ботам — после фиксации сообщения сотрудника (SPEC-032, T-32011; NFR-846): постановка
    доставок не задерживает ответ сотруднику и не роняет его при сбое."""
    from apps.messenger.services import bot_messages

    bot_messages.on_message(message)


def send_as_bot(chat, bot, text, quote=None) -> Message:
    """Сообщение бота (SPEC-032, FR-1170, FR-1177): общий путь проверок текста и цитаты, без вложений.

    Автор — бот, не сотрудник: вектор, `last_message_at`, непрочитанное и живой кадр — как у сообщения
    сотрудника; уведомления боту не строятся (`notify_rules.decide` раздаёт их только сотрудникам чата).
    Кадр уходит без автора-владельца: получатели — все сотрудники чата. Файлы боту не разрешены —
    параметра `files` нет; правка и удаление сотруднику запрещены проверкой `author_id` в `edit`/`delete`.
    """
    clean = check_text(clean_text(text))
    quoted = _quote(chat, quote)
    now = timezone.now()
    with transaction.atomic():
        message = Message.objects.create(chat=chat, bot=bot, author=None, is_system=False, text=clean,
                                         quote=quoted, created_at=now)
        _notify(message)
        _finish(chat, message, clean, now, owner_id=None)
    return message


def send_system(chat, text: str) -> Message:
    """Системная запись чата (SPEC-024, FR-1034): без автора, уведомлений и непрочитанного.

    Вектор поиска и `last_message_at` обновляются, кадр уходит живым подписчикам.
    """
    clean = check_text(clean_text(text))
    now = timezone.now()
    with transaction.atomic():
        message = Message.objects.create(chat=chat, author=None, is_system=True, text=clean, created_at=now)
        _finish(chat, message, clean, now, owner_id=None)
    return message


def edit(message, author, text) -> Message:
    """Правит автор живого сообщения: новый текст, `edited_at`, пересчёт вектора (FR-656).

    Сообщение бота и системная запись не имеют автора-сотрудника — правка им запрещена (SPEC-032, FR-1177).
    """
    if message.author_id is None or message.author_id != getattr(author, "pk", None):
        raise PermissionDenied
    clean = check_text(clean_text(text))
    now = timezone.now()
    with transaction.atomic():
        message.text = clean
        message.edited_at = now
        message.save(update_fields=["text", "edited_at"])
        _set_vector(message, clean)
        unread.invalidate(None)
        transaction.on_commit(lambda: live.enqueue(message.chat_id, message.pk, "edit",
                                                   owner_id=author.pk))
    return message


def delete(message, author) -> Message:
    """Удаляет автор: мягкая запись, пустой текст и вектор, вложения и файлы, пересчёт `last_message_at` (FR-657).

    Сообщение бота и системная запись не имеют автора-сотрудника — удаление им запрещено (SPEC-032, FR-1177).
    """
    if message.author_id is None or message.author_id != getattr(author, "pk", None):
        raise PermissionDenied
    now = timezone.now()
    with transaction.atomic():
        attachments = list(MessageAttachment.objects.filter(message=message).select_related("file"))
        paths: list[pathlib.Path] = []
        stored_ids: list[int] = []
        for attachment in attachments:
            paths.append(core_files.attachment_path(attachment.file))
            stored_ids.append(attachment.file_id)
            if attachment.thumb:
                paths.append(pathlib.Path(django_settings.PROTECTED_ROOT) / attachment.thumb)
        MessageAttachment.objects.filter(message=message).delete()
        if stored_ids:
            StoredFile.objects.filter(pk__in=stored_ids).delete()
        message.deleted_at = now
        message.text = ""
        message.save(update_fields=["deleted_at", "text"])
        _set_vector(message, "")
        _recalculate_last(message.chat_id)
        from apps.messenger.services import pins, reminders

        pins.clear_for_message(message)
        reminders.cancel_for_message(message)
        unread.invalidate(None)
        transaction.on_commit(lambda: live.enqueue(message.chat_id, message.pk, "delete",
                                                   owner_id=author.pk))
        if paths:
            transaction.on_commit(lambda: core_files.remove_paths(paths))
    return message


def _notify(message) -> None:
    """Уведомления участникам: «упомянул» — только упомянутым, остальным — «новое сообщение» (FR-663, 664).

    Черновики собираются по коду вида и создаются одним вызовом `dispatch.create`: запись уведомлений
    не делает отдельный вызов и транзакцию на каждого получателя (T-8304).
    """
    from apps.notify.services import dispatch

    decisions = notify_rules.decide(message)
    if not decisions:
        return
    grouped: dict[str, list[Draft]] = {}
    for user_id, (code, text) in decisions.items():
        grouped.setdefault(code, []).append(Draft(
            user_id=user_id, text=text,
            url=f"/messenger/chats/{message.chat_id}/#m{message.pk}",
            object_ref=f"messenger.chat:{message.chat_id}"))
    for code, drafts in grouped.items():
        dispatch.create(code, drafts)


def _finish(chat, message, clean: str, now, *, owner_id) -> None:
    """Общий шаг создания записи (PLAN-032, «Службы мессенджера»): вектор, `last_message_at`,
    сброс чисел непрочитанного и постановка живого кадра; зовётся внутри транзакции записи."""
    _set_vector(message, clean)
    Chat.objects.filter(pk=chat.pk).update(last_message_at=now)
    unread.invalidate(None)
    transaction.on_commit(lambda: live.enqueue(chat.pk, message.pk, "new", owner_id=owner_id))


def _quote(chat, value) -> Message | None:
    """Цитата — сообщение этого же чата; нет номера, нет строки или другой чат — отказ `message_missing` (FR-654)."""
    if value in (None, "", 0):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise MessengerError("message_missing", field="quote") from None
    message = Message.objects.filter(pk=number).first()
    if message is None or message.chat_id != chat.pk:
        raise MessengerError("message_missing", field="quote")
    return message


def _file_ids(values) -> list[int]:
    """Номера файлов из формы: положительные целые без повторов, не больше десяти."""
    result: list[int] = []
    for value in values or ():
        try:
            number = int(value)
        except (TypeError, ValueError):
            continue
        if number > 0 and number not in result:
            result.append(number)
    if len(result) > FILES_LIMIT:
        raise MessengerError("files_limit", field="files")
    return result


def _set_vector(message, text: str) -> None:
    """Вектор поиска без маркеров упоминаний, включая `@[b<id>]`; текст уходит параметром (NFR-703, FR-1183)."""
    with connection.cursor() as cursor:
        cursor.execute(
            "UPDATE messenger_message SET search = to_tsvector('russian', "
            "regexp_replace(%s, '@\\[[ucb][0-9]{1,9}\\]', ' ', 'g')) WHERE id = %s",
            [text, message.pk])
    message.refresh_from_db(fields=["search"])


def _recalculate_last(chat_id: int) -> None:
    """`last_message_at` — время последнего живого сообщения или `None`, если живых нет (FR-644, 657)."""
    last = (Message.objects.filter(chat_id=chat_id, deleted_at__isnull=True)
            .order_by("-created_at", "-id").values_list("created_at", flat=True).first())
    Chat.objects.filter(pk=chat_id).update(last_message_at=last)