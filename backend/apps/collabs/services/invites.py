"""Приглашения гостей в коллабу (SPEC-033, FR-1190, FR-1198, NFR-858, NFR-864).

Код приглашения — 32 случайных байта: в базе лежат только SHA-256 и
Fernet-копия для письма, в адресе — фрагмент, на сервере — тело POST.
Живое приглашение на пару «коллаба, почта» одно; повторная отправка гасит
прежний код, а обновление перевыпускает код в той же строке. Просроченная,
использованная и отозванная ссылки неотличимы: обмен возвращает `None`.
Письмо собирает рендерер `collab.invitation` в момент отправки; кода нет ни
в журнале, ни в очереди.
"""
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from apps.collabs.models import CollabInvite, CollabMember
from apps.core.models import User, UserKind, UserState
from apps.integrations.mail import services as mail
from apps.messenger.models import ChatMember

from . import access

LIFETIME = timedelta(days=7)
JOIN_PATH = "/collab/join/"
ANONYMIZED_DOMAIN = "collab.invalid"


class InviteError(Exception):
    """Приглашение невозможно: причина — для сотрудника, не для гостя."""


def url_for(code: str) -> str:
    """Адрес из письма: код стоит во фрагменте и в Referer не попадает."""
    return f"{settings.PORTAL_URL.rstrip('/')}{JOIN_PATH}#{code}"


def _moment(now=None):
    return now or timezone.now()


def _live(invite, now=None) -> bool:
    moment = _moment(now)
    return (invite is not None and invite.used_at is None and invite.revoked_at is None
            and invite.expires_at > moment and bool(invite.code_encrypted)
            and invite.user.kind == UserKind.GUEST
            and invite.user.state not in (UserState.BLOCKED, UserState.DISMISSED))


def is_live(invite, now=None) -> bool:
    """Живо ли приглашение (для страницы пароля и рендерера письма)."""
    return _live(invite, now)


def get_live(invite_id, now=None) -> CollabInvite | None:
    """Приглашение по номеру из сессии, если оно ещё живо."""
    if not invite_id:
        return None
    invite = (CollabInvite.objects.select_related("collab", "user", "invited_by")
              .filter(pk=invite_id).first())
    return invite if _live(invite, now) else None


def exchange(code: str, now=None) -> CollabInvite | None:
    """Обмен кода из тела POST: неизвестный, просроченный, использованный и отозванный — один `None`."""
    from apps.core.services import crypto

    code = (code or "").strip()
    if not code:
        return None
    invite = (CollabInvite.objects.select_related("collab", "user", "invited_by")
              .filter(token_hash=crypto.link_token_hash(code)).first())
    return invite if _live(invite, now) else None


def expire(now=None) -> int:
    """Гасит просроченные живые приглашения: их код больше не нужен."""
    moment = _moment(now)
    return (CollabInvite.objects
            .filter(used_at__isnull=True, revoked_at__isnull=True, expires_at__lte=moment)
            .update(revoked_at=moment, code_encrypted=""))


def _new_code():
    from apps.core.services import crypto

    return crypto.new_link_code(), crypto


def _store_code(invite, code, crypto, moment) -> None:
    invite.token_hash = crypto.link_token_hash(code)
    invite.code_encrypted = crypto.encrypt(code)
    invite.expires_at = moment + LIFETIME


def _send(invite, ip=None) -> None:
    """Письмо существующей почтовой службой: тело соберёт рендерер `collab.invitation`."""
    from apps.core.services import portal_settings

    subject = f"Приглашение в коллабу «{invite.collab.title}» — портал «{portal_settings.get().name}»"
    mail.send_rendered("collab.invitation", invite.email, subject=subject[:300], cc=[], reply_to="",
                       message_id="", references="", auto_submitted="", related_ref=f"collab.invite:{invite.pk}",
                       attachments=[], context={"invite": invite.pk})


def _guest_for(email: str, full_name: str, moment) -> User:
    """Гость по почте: новый `invited`, активный переиспользуется, сотруднику и недоступному гостю — отказ."""
    user = User.objects.filter(email__iexact=email).first()
    if user is not None:
        if user.kind != UserKind.GUEST:
            raise InviteError("Эта почта принадлежит сотруднику: пригласите внешний адрес.")
        if user.state in (UserState.BLOCKED, UserState.DISMISSED):
            raise InviteError("Этот гость заблокирован или уволен: приглашение невозможно.")
        return user
    name = (full_name or "").strip()
    if not 1 <= len(name) <= 255:
        raise InviteError("Имя гостя: от 1 до 255 знаков.")
    user = User(email=email, full_name=name, kind=UserKind.GUEST, state=UserState.INVITED, created_at=moment)
    user.set_unusable_password()
    user.save()
    return user


def invite_guest(actor, collab, *, email: str, full_name: str = "", ip=None, now=None) -> tuple[CollabInvite, str]:
    """Приглашение гостя: одно живое на пару «коллаба, почта», код 32 байта, срок 7 дней (FR-1190)."""
    if getattr(collab, "deleted_at", None) is not None:
        raise InviteError("Коллаба удалена.")
    if not access.can_manage_members(actor, collab):
        raise PermissionDenied
    email = (email or "").strip().lower()
    if not email or "@" not in email:
        raise InviteError("Укажите почту гостя.")
    moment = _moment(now)
    with transaction.atomic():
        locked = type(collab).objects.select_for_update().get(pk=collab.pk)
        if locked.deleted_at is not None:
            raise InviteError("Коллаба удалена.")
        expire(moment)
        CollabInvite.objects.filter(collab=locked, email__iexact=email, used_at__isnull=True,
                                    revoked_at__isnull=True).update(revoked_at=moment, code_encrypted="")
        user = _guest_for(email, full_name, moment)
        code, crypto = _new_code()
        invite = CollabInvite(collab=locked, email=email, user=user, role=CollabMember.Role.MEMBER,
                              invited_by=actor, expires_at=moment + LIFETIME, created_at=moment)
        _store_code(invite, code, crypto, moment)
        invite.save()
        _send(invite, ip=ip)
        _audit("collab.invite_sent", invite, actor, ip)
    return invite, code


def reissue(actor, invite, *, ip=None, now=None) -> tuple[CollabInvite, str]:
    """Новый код в той же строке: прежний сразу перестаёт работать, срок снова 7 дней."""
    if getattr(invite.collab, "deleted_at", None) is not None:
        raise InviteError("Коллаба удалена.")
    if not access.can_manage_members(actor, invite.collab):
        raise PermissionDenied
    moment = _moment(now)
    with transaction.atomic():
        locked = CollabInvite.objects.select_for_update().select_related("collab", "user").get(pk=invite.pk)
        if not _live(locked, moment):
            raise InviteError("Приглашение уже недействительно: отправьте новое.")
        code, crypto = _new_code()
        _store_code(locked, code, crypto, moment)
        locked.save(update_fields=["token_hash", "code_encrypted", "expires_at"])
        _send(locked, ip=ip)
        _audit("collab.invite_reissued", locked, actor, ip)
    return locked, code


def revoke(actor, invite, *, ip=None, now=None) -> CollabInvite:
    """Отзыв: код стирается, ссылка больше не обменивается."""
    if getattr(invite.collab, "deleted_at", None) is not None:
        raise InviteError("Коллаба удалена.")
    if not access.can_manage_members(actor, invite.collab):
        raise PermissionDenied
    moment = _moment(now)
    with transaction.atomic():
        locked = CollabInvite.objects.select_for_update().get(pk=invite.pk)
        if locked.used_at is None and locked.revoked_at is None:
            locked.revoked_at = moment
            locked.code_encrypted = ""
            locked.save(update_fields=["revoked_at", "code_encrypted"])
            _audit("collab.invite_revoked", locked, actor, ip)
    invite.refresh_from_db()
    return invite


def _attach(invite, user, moment) -> None:
    """Членство коллабы и строка чата появляются вместе с активацией гостя."""
    member, created = CollabMember.objects.get_or_create(
        collab=invite.collab, user=user, defaults={"role": CollabMember.Role.MEMBER, "created_at": moment})
    if not created and member.role != CollabMember.Role.MEMBER:
        member.role = CollabMember.Role.MEMBER
        member.save(update_fields=["role"])
    chat_member, created = ChatMember.objects.get_or_create(
        chat=invite.collab.chat, user=user,
        defaults={"is_creator": False, "joined_at": moment})
    if not created and chat_member.left_at is not None:
        ChatMember.objects.filter(pk=chat_member.pk).update(left_at=None)


def accept(invite, password: str, *, ip=None, now=None) -> User:
    """Пароль по политике, `active`, членство и `ChatMember` одной транзакцией; ссылка гаснет."""
    from apps.core.services import passwords

    moment = _moment(now)
    with transaction.atomic():
        locked = (CollabInvite.objects.select_for_update()
                  .select_related("collab", "user", "collab__chat").get(pk=invite.pk))
        if not _live(locked, moment):
            raise InviteError("Ссылка недействительна: срок истёк, она использована или заменена новой.")
        user = User.objects.select_for_update().get(pk=locked.user_id)
        if user.kind != UserKind.GUEST or user.state in (UserState.BLOCKED, UserState.DISMISSED):
            raise InviteError("Ссылка недействительна: срок истёк, она использована или заменена новой.")
        passwords.set_initial_password(user, password)
        user.state = UserState.ACTIVE
        user.activated_at = user.activated_at or moment
        user.save(update_fields=["state", "activated_at"])
        _attach(locked, user, moment)
        locked.used_at = moment
        locked.code_encrypted = ""
        locked.save(update_fields=["used_at", "code_encrypted"])
        _audit("collab.invite_accepted", locked, user, ip, after={"collab": locked.collab_id})
    return user


def _audit(action: str, invite, actor, ip, after=None) -> None:
    """Журнал без кода и почты: только номера и срок."""
    from apps.core.services import audit

    payload = {"collab": invite.collab_id, "invite": invite.pk,
               "expires_at": invite.expires_at.isoformat() if invite.expires_at else ""}
    payload.update(after or {})
    audit.record(action, actor=actor, object_type="collab_invite", object_id=invite.pk,
                 after=payload, ip=ip)