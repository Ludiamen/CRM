"""T-33007: приглашения гостей, код, письмо, повтор, отзыв и отказы (FR-1190, FR-1198, NFR-858, NFR-864, NFR-865)."""
from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied
from django.utils import timezone

from apps.collabs.models import CollabInvite, CollabMember
from apps.collabs.services import collabs, invites
from apps.core.models import AuditEvent, User, UserKind, UserState
from apps.integrations.mail import services as mail
from tests import factories, support
from tests.support_mail import mail_jobs

pytestmark = pytest.mark.django_db


def _employee(**extra):
    return support.make_employee(totp=False, **extra)


def _guest(**extra):
    return support.make_employee(totp=False, kind=UserKind.GUEST, **extra)


def _collab(owner, title="Коллаба"):
    return collabs.create(owner, title=title)


def _stored_code(invite):
    return support.fernet().decrypt(invite.code_encrypted.encode()).decode()


def test_invite_code_hash_fernet_and_seven_days():
    """FR-1190, NFR-858: 32 байта кода, SHA-256 и Fernet в базе, срок 7 дней, письмо существующей службой."""
    owner = _employee()
    collab = _collab(owner)
    email = factories.new_email("guest")
    invite, code = invites.invite_guest(owner, collab, email=email, full_name="Внешний Гость")

    assert len(code) >= 43, "32 случайных байта в base64url"
    assert support.sha256(code) == invite.token_hash
    assert _stored_code(invite) == code
    assert invite.email == email.lower()
    assert invite.role == CollabMember.Role.MEMBER
    assert invite.user.kind == UserKind.GUEST and invite.user.state == UserState.INVITED
    assert invite.user.full_name == "Внешний Гость"
    assert timedelta(days=6, hours=23) < invite.expires_at - timezone.now() <= timedelta(days=7)
    message = support.mails(to=email, template="collab.invitation").get()
    assert message.related_ref == f"collab.invite:{invite.pk}"
    assert invites.exchange(code) == invite


def test_only_one_live_invite_and_new_code_cancels_old():
    """FR-1190: одно живое приглашение на пару; повторная отправка гасит старый код и переиспользует гостя."""
    owner = _employee()
    collab = _collab(owner)
    email = factories.new_email("repeat")
    first, first_code = invites.invite_guest(owner, collab, email=email, full_name="Гость")
    guest_id = first.user_id
    second, second_code = invites.invite_guest(owner, collab, email=email.upper(), full_name="Другое Имя")

    first.refresh_from_db()
    assert first.revoked_at is not None and first.code_encrypted == ""
    assert invites.exchange(first_code) is None
    assert invites.exchange(second_code) == second
    assert second.user_id == guest_id, "активный или приглашённый гость переиспользуется"
    assert User.objects.filter(email__iexact=email).count() == 1
    assert CollabInvite.objects.filter(collab=collab, email=email, used_at__isnull=True,
                                       revoked_at__isnull=True).count() == 1


def test_reissue_changes_code_in_same_row_and_extends_deadline():
    """FR-1190: обновление выдаёт новый код в той же строке, старый перестаёт работать."""
    owner = _employee()
    collab = _collab(owner)
    invite, old_code = invites.invite_guest(owner, collab, email=factories.new_email(), full_name="Гость")
    old_expires = invite.expires_at
    same, new_code = invites.reissue(owner, invite)

    assert same.pk == invite.pk and new_code != old_code
    same.refresh_from_db()
    assert same.token_hash == support.sha256(new_code)
    assert _stored_code(same) == new_code
    assert same.expires_at > old_expires
    assert invites.exchange(old_code) is None and invites.exchange(new_code) == same


def test_revoke_and_expired_used_revoked_are_indistinguishable():
    """FR-1190, NFR-864: отзыв гасит код; просроченная, использованная и отозванная ссылки дают один отказ."""
    owner = _employee()
    collab = _collab(owner)
    email = factories.new_email("dead")
    invite, code = invites.invite_guest(owner, collab, email=email, full_name="Гость")
    CollabInvite.objects.filter(pk=invite.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
    assert invites.exchange(code) is None

    fresh, fresh_code = invites.invite_guest(owner, collab, email=email, full_name="Гость")
    invites.revoke(owner, fresh)
    fresh.refresh_from_db()
    assert fresh.revoked_at is not None and fresh.code_encrypted == ""
    assert invites.exchange(fresh_code) is None

    used, used_code = invites.invite_guest(owner, collab, email=factories.new_email("used"), full_name="Гость")
    CollabInvite.objects.filter(pk=used.pk).update(used_at=timezone.now())
    assert invites.exchange(used_code) is None
    assert invites.exchange(factories.new_password()) is None


def test_employee_email_blocked_and_dismissed_guest_are_refused():
    """FR-1190: почта сотрудника и недоступный гость не получают приглашение; гость не приглашает."""
    owner = _employee()
    collab = _collab(owner)
    employee = _employee()
    with pytest.raises(invites.InviteError):
        invites.invite_guest(owner, collab, email=employee.email, full_name="Сотрудник")

    blocked = _guest(state=UserState.BLOCKED)
    dismissed = _guest(state=UserState.DISMISSED)
    for person in (blocked, dismissed):
        with pytest.raises(invites.InviteError):
            invites.invite_guest(owner, collab, email=person.email, full_name="Гость")

    guest = _guest()
    CollabMember.objects.create(collab=collab, user=guest, role=CollabMember.Role.MODERATOR)
    with pytest.raises(PermissionDenied):
        invites.invite_guest(guest, collab, email=factories.new_email(), full_name="Ещё гость")


def test_existing_active_guest_is_reused_without_renaming():
    """FR-1190: активный гость переиспользуется, прежнее имя сохраняется."""
    owner = _employee()
    collab = _collab(owner)
    guest = _guest(full_name="Прежнее Имя")
    invite, _code = invites.invite_guest(owner, collab, email=guest.email, full_name="Новое Имя")
    guest.refresh_from_db()
    assert invite.user_id == guest.pk
    assert guest.full_name == "Прежнее Имя" and guest.state == UserState.ACTIVE
    assert User.objects.filter(kind=UserKind.GUEST).count() == 1


def test_code_not_in_audit_journal_or_mail_queue(django_capture_on_commit_callbacks):
    """NFR-858, FR-1198: код не попадает в журнал и очередь; в журнале только номера и срок."""
    owner = _employee()
    collab = _collab(owner)
    email = factories.new_email("secret")
    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        invite, code = invites.invite_guest(owner, collab, email=email, full_name="Гость")
    for callback in callbacks:
        callback()

    dumped = " ".join(str(event.before) + str(event.after) for event in AuditEvent.objects.all())
    assert code not in dumped and email not in dumped and invite.token_hash not in dumped
    assert AuditEvent.objects.filter(action="collab.invite_sent", object_id=str(invite.pk)).exists()
    message = support.mails(to=email, template="collab.invitation").get()
    jobs = [job for job in mail_jobs() if job.args and job.args[0] == message.pk]
    assert jobs and code not in repr((jobs[0].args, jobs[0].kwargs, jobs[0].meta))
    assert email not in repr((jobs[0].args, jobs[0].kwargs, jobs[0].meta))


def test_mail_renderer_builds_link_from_database_at_send_time():
    """T-33007: рендерер `collab.invitation` берёт код из базы и собирает ссылку с фрагментом."""
    owner = _employee()
    collab = _collab(owner, "Проект «Восток»")
    email = factories.new_email("render")
    invite, code = invites.invite_guest(owner, collab, email=email, full_name="Гость Письмов")
    renderer = mail.renderer_for("collab.invitation")
    assert renderer is not None
    body = renderer.render(support.mails(to=email, template="collab.invitation").get(),
                           {"invite": invite.pk}).body
    assert invites.url_for(code) in body and "#" in invites.url_for(code)
    assert "Гость Письмов" in body and "Проект «Восток»" in body and "TOTP" not in body

    invites.revoke(owner, invite)
    dead = renderer.render(support.mails(to=email, template="collab.invitation").get(),
                           {"invite": invite.pk}).body
    assert code not in dead and invites.url_for(code) not in dead and "недействительно" in dead


def test_invite_refused_for_deleted_collab():
    """FR-1190: удалённая коллаба не приглашает."""
    owner = _employee()
    collab = _collab(owner)
    collabs.delete(collab)
    with pytest.raises(invites.InviteError):
        invites.invite_guest(owner, collab, email=factories.new_email(), full_name="Гость")