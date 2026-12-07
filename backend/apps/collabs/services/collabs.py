"""Жизненный цикл коллабы (SPEC-033, PLAN-033, «Службы» → `collabs`).

Создание коллабы, её чата (`Chat(kind=group)`) и диска (`Disk(kind=collab)`) —
одна транзакция; переименование меняет название чата там же; удаление мягкое,
состав чата закрывается, приглашения гаснут, гости без других коллаб
обезличиваются.
"""
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.collabs.models import Collab, CollabInvite, CollabMember
from apps.core.models import User, UserKind, UserState
from apps.core.services import audit, sessions
from apps.disk.models import Disk
from apps.messenger.models import Chat, ChatMember

TITLE_MAX = 200
DESCRIPTION_MAX = 5000
ANONYMIZED_DOMAIN = "collab.invalid"


class CollabError(Exception):
    """Нарушено правило коллабы; текст — для человека."""


def _clean_title(value) -> str:
    title = (value or "").strip()
    if not 1 <= len(title) <= TITLE_MAX:
        raise CollabError(f"Название коллабы: от 1 до {TITLE_MAX} знаков.")
    return title


def _clean_description(value) -> str:
    text = value or ""
    if len(text) > DESCRIPTION_MAX:
        raise CollabError(f"Описание коллабы: не больше {DESCRIPTION_MAX} знаков.")
    return text


def create(owner, *, title, description="", now=None) -> Collab:
    """Создать коллабу с чатом и диском; владелец сразу в составе (FR-1187)."""
    if getattr(owner, "kind", None) != UserKind.EMPLOYEE:
        raise CollabError("Коллабу создаёт сотрудник с правом collabs.use.")
    title = _clean_title(title)
    description = _clean_description(description)
    moment = now or timezone.now()
    try:
        with transaction.atomic():
            chat = Chat.objects.create(kind=Chat.Kind.GROUP, title=title, created_by=owner, created_at=moment)
            collab = Collab.objects.create(title=title, description=description, owner=owner, chat=chat,
                                           created_at=moment, updated_at=moment)
            CollabMember.objects.create(collab=collab, user=owner, role=CollabMember.Role.OWNER,
                                        created_at=moment)
            ChatMember.objects.create(chat=chat, user=owner, is_creator=True, joined_at=moment)
            disk = Disk.objects.create(kind=Disk.Kind.COLLAB, collab=collab, created_at=moment)
            audit.record("collab.created", actor=owner, object_type="collab", object_id=collab.pk,
                         after={"title": title, "chat": chat.pk, "disk": disk.pk, "owner": owner.pk})
    except IntegrityError:
        raise CollabError("Коллаба с таким названием уже есть.") from None
    return collab


def sync_chat_title(collab) -> None:
    """Название чата совпадает с названием коллабы (FR-1193)."""
    Chat.objects.filter(pk=collab.chat_id).update(title=collab.title)


def rename(collab, *, title, actor=None, now=None) -> Collab:
    """Переименовать коллабу и её чат в одной транзакции (FR-1187, FR-1193)."""
    title = _clean_title(title)
    moment = now or timezone.now()
    with transaction.atomic():
        locked = Collab.objects.select_for_update().get(pk=collab.pk)
        if locked.deleted_at is not None:
            raise CollabError("Коллаба удалена.")
        previous = locked.title
        locked.title = title
        locked.updated_at = moment
        locked.save(update_fields=["title", "updated_at"])
        sync_chat_title(locked)
        audit.record("collab.renamed", actor=actor, object_type="collab", object_id=locked.pk,
                     before={"title": previous}, after={"title": title})
    collab.refresh_from_db()
    return collab


def disk_for(collab) -> Disk:
    """Диск коллабы; создаётся при открытии, если его ещё нет (FR-1195)."""
    disk, _created = Disk.objects.get_or_create(kind=Disk.Kind.COLLAB, collab=collab)
    return disk


def anonymize_guest(user, *, now=None) -> User:
    """Обезличить гостя: служебная почта, «Гость», `dismissed`, приглашения удалены (FR-1199).

    Строка `User` остаётся ради `PROTECT`-ссылок сообщений, задач и диска;
    история подписывается «Гость» свойством `User.display_name`.
    """
    if getattr(user, "kind", None) != UserKind.GUEST:
        return user
    moment = now or timezone.now()
    with transaction.atomic():
        locked = User.objects.select_for_update().get(pk=user.pk)
        locked.full_name = "Гость"
        locked.email = f"guest-{locked.pk}@{ANONYMIZED_DOMAIN}"
        locked.state = UserState.DISMISSED
        locked.dismissed_at = moment
        locked.blocked_from = ""
        locked.blocked_reason = ""
        locked.set_unusable_password()
        locked.save(update_fields=["full_name", "email", "state", "dismissed_at", "blocked_from",
                                   "blocked_reason", "password"])
        locked.roles.clear()
        CollabInvite.objects.filter(user=locked).delete()
        sessions.close_all(locked)
        audit.record("collab.guest_anonymized", object_type="user", object_id=locked.pk,
                     after={"guest": locked.pk})
        user.refresh_from_db()
    return user


def delete(collab, *, actor=None, now=None) -> Collab:
    """Мягко удалить коллабу: состав чата закрыт, приглашения погашены, гости обезличены (FR-1197, FR-1199)."""
    moment = now or timezone.now()
    with transaction.atomic():
        locked = Collab.objects.select_for_update().get(pk=collab.pk)
        if locked.deleted_at is not None:
            return locked
        title = locked.title
        locked.deleted_at = moment
        locked.updated_at = moment
        locked.save(update_fields=["deleted_at", "updated_at"])
        ChatMember.objects.filter(chat_id=locked.chat_id, left_at__isnull=True).update(left_at=moment)
        CollabInvite.objects.filter(collab=locked).update(revoked_at=moment, code_encrypted="")
        audit.record("collab.deleted", actor=actor, object_type="collab", object_id=locked.pk,
                     after={"title": title, "chat": locked.chat_id, "members": "закрыт"})
        guests = list(CollabMember.objects.filter(collab=locked, user__kind=UserKind.GUEST)
                      .values_list("user_id", flat=True))
        for user_id in guests:
            if not CollabMember.objects.filter(user_id=user_id, collab__deleted_at__isnull=True).exists():
                anonymize_guest(User.objects.get(pk=user_id), now=moment)
    collab.refresh_from_db()
    return collab