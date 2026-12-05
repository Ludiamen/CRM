"""Закрепления мессенджера (SPEC-028, FR-1110…FR-1112).

Личный пин чата — порядок списка у одного сотрудника; общий пин сообщения —
один на чат, виден участникам. Текст сообщения в журнал не попадает.
"""
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from apps.core.services import audit
from apps.messenger.models import ChatPin, ChatPinnedMessage
from apps.messenger.services import live, members
from apps.messenger.services.errors import MessengerError


def _check(chat, user) -> None:
    if not members.is_member(user, chat):
        raise PermissionDenied


def toggle_chat(chat, user) -> bool:
    """Закрепить или открепить диалог; возвращает `True`, если теперь закреплён."""
    _check(chat, user)
    with transaction.atomic():
        row = ChatPin.objects.filter(user=user, chat=chat).first()
        if row is not None:
            row.delete()
            pinned = False
        else:
            ChatPin.objects.create(user=user, chat=chat, pinned_at=timezone.now())
            pinned = True
        transaction.on_commit(lambda: live.enqueue(chat.pk, None, "pin", owner_id=user.pk, recipients=[user.pk]))
    return pinned


def pinned_chat_ids(user) -> set[int]:
    return set(ChatPin.objects.filter(user=user).values_list("chat_id", flat=True))


def pinned_for(chat, viewer):
    """Запись пина сообщения, если она видна зрителю и сообщение живо; иначе `None`."""
    if not members.is_member(viewer, chat):
        return None
    pin = (ChatPinnedMessage.objects.filter(chat=chat)
           .select_related("message", "message__author", "pinned_by").first())
    if pin is None or pin.message.deleted_at is not None:
        return None
    return pin


def pin_message(chat, message, user):
    """Закрепить сообщение чата; новый пин заменяет прежний. Пишется журнал без текста."""
    _check(chat, user)
    if message.chat_id != chat.pk or message.deleted_at is not None or message.is_system:
        raise MessengerError("message_not_pinnable", field="message")
    with transaction.atomic():
        old = ChatPinnedMessage.objects.filter(chat=chat).first()
        old_id = old.message_id if old is not None else None
        pin, created = ChatPinnedMessage.objects.update_or_create(
            chat=chat,
            defaults={"message": message, "pinned_by": user, "pinned_at": timezone.now()})
        audit.record("messenger.pinned", actor=user, object_type="messenger.chat", object_id=chat.pk,
                     before=None if old_id is None else {"message": old_id},
                     after={"message": message.pk})
        transaction.on_commit(lambda: live.enqueue(chat.pk, message.pk, "pin", owner_id=user.pk))
    return pin


def unpin_message(chat, user) -> bool:
    """Снять пин сообщения; возвращает `True`, если что-то снято."""
    _check(chat, user)
    with transaction.atomic():
        pin = ChatPinnedMessage.objects.filter(chat=chat).first()
        if pin is None:
            return False
        message_id = pin.message_id
        pin.delete()
        audit.record("messenger.unpinned", actor=user, object_type="messenger.chat", object_id=chat.pk,
                     before={"message": message_id}, after=None)
        transaction.on_commit(lambda: live.enqueue(chat.pk, message_id, "pin", owner_id=user.pk))
    return True


def clear_for_message(message) -> None:
    """Удаление сообщения снимает его пин (вызывается службой удаления сообщения)."""
    ChatPinnedMessage.objects.filter(chat_id=message.chat_id, message=message).delete()