"""T-33017: журнал `collab.*` без кода, пароля, почты и текста переписки (FR-1198, NFR-863)."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.collabs import audit_labels
from apps.collabs.models import CollabInvite, CollabMember
from apps.collabs.services import collabs, invites
from apps.collabs.services import members as member_service
from apps.core.models import AuditEvent, UserState
from apps.messenger.models import ChatMember, Message
from tests import factories, support

pytestmark = pytest.mark.django_db

ACTIONS = (
    "collab.created", "collab.renamed", "collab.deleted", "collab.member_added",
    "collab.member_removed", "collab.role_changed", "collab.left", "collab.invite_sent",
    "collab.invite_reissued", "collab.invite_revoked", "collab.invite_accepted",
    "collab.guest_login", "collab.guest_anonymized",
)


def _employee():
    return support.make_employee(totp=False)


def _join(collab, user, role=CollabMember.Role.MEMBER):
    CollabMember.objects.create(collab=collab, user=user, role=role)
    ChatMember.objects.create(chat=collab.chat, user=user, joined_at=timezone.now())


def test_every_collab_action_is_recorded_and_labelled():
    """FR-1198: все события жизненного цикла, ролей, приглашений и входа гостя есть в журнале."""
    owner, employee, leaver = _employee(), _employee(), _employee()
    collab = collabs.create(owner, title="Журнал")
    collabs.rename(collab, title="Журнал 2", actor=owner)
    member_service.add_employee(owner, collab, employee, role=CollabMember.Role.MEMBER)
    member_service.change_role(owner, collab, employee, CollabMember.Role.MODERATOR)
    member_service.add_employee(owner, collab, leaver)
    member_service.leave(leaver, collab)
    member_service.remove_member(owner, collab, employee)

    invite, code = invites.invite_guest(owner, collab, email=factories.new_email("audit"),
                                        full_name="Гость Журнала")
    invites.reissue(owner, invite)
    invites.revoke(owner, invite)

    accepted, _ = invites.invite_guest(owner, collab, email=factories.new_email("audit2"),
                                       full_name="Гость Второй")
    password = factories.new_password()
    guest = invites.accept(accepted, password)
    client = support.make_client(ip="198.51.100.251")
    assert client.post("/collab/login/", {"email": guest.email, "password": password}).status_code == 302

    collabs.delete(collab, actor=owner)
    found = set(AuditEvent.objects.filter(action__startswith="collab.").values_list("action", flat=True))
    assert set(ACTIONS) <= found, sorted(set(ACTIONS) - found)
    labels = audit_labels.audit_labels()["actions"]
    assert set(ACTIONS) <= set(labels)
    assert all(labels[action] for action in ACTIONS)


def test_audit_keeps_secrets_emails_and_message_text_out():
    """NFR-863: в «было / стало» нет кода, пароля, почты и текста переписки."""
    owner = _employee()
    collab = collabs.create(owner, title="Без секретов")
    email = factories.new_email("secret")
    invite, code = invites.invite_guest(owner, collab, email=email, full_name="Внешний")
    invites.reissue(owner, invite)
    invites.revoke(owner, invite)
    Message.objects.create(chat=collab.chat, author=owner, text="Секретный текст переписки",
                           created_at=timezone.now())
    collabs.delete(collab, actor=owner)

    payload = []
    for event in AuditEvent.objects.filter(action__startswith="collab."):
        payload.append(repr(event.before))
        payload.append(repr(event.after))
    joined = "\n".join(payload)
    assert email not in joined
    assert code not in joined
    assert "Секретный текст переписки" not in joined
    assert "password" not in joined.lower()
    invite.refresh_from_db()
    assert invite.code_encrypted == ""