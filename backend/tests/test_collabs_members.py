"""T-33013: участники и роли коллабы (FR-1188, FR-1196, FR-1197, FR-1199)."""
import pytest
from django.core.exceptions import PermissionDenied
from django.utils import timezone

from apps.collabs.models import CollabMember
from apps.collabs.services import collabs
from apps.collabs.services import members as member_service
from apps.core.models import AuditEvent, UserState
from apps.messenger.models import ChatMember, Message
from tests import support
from tests.support import model

pytestmark = pytest.mark.django_db


def _employee():
    return support.make_employee(totp=False)


def _guest():
    return support.make_employee(totp=False, kind="guest", state=UserState.ACTIVE)


def _join(collab, user, role=CollabMember.Role.MEMBER):
    CollabMember.objects.create(collab=collab, user=user, role=role)
    ChatMember.objects.create(chat=collab.chat, user=user, joined_at=timezone.now())


def _session(user, key):
    return model("core.UserSession").objects.create(
        user=user, session_key=key, created_at=timezone.now(), last_activity=timezone.now())


def test_add_employee_syncs_membership_and_chat():
    """FR-1188: добавление сотрудника владельцем и модератором, обе строки вместе."""
    owner, moderator, person = _employee(), _employee(), _employee()
    collab = collabs.create(owner, title="Состав")
    _join(collab, moderator, CollabMember.Role.MODERATOR)
    member = member_service.add_employee(moderator, collab, person)
    assert member.role == CollabMember.Role.MEMBER
    assert ChatMember.objects.filter(chat=collab.chat, user=person, left_at__isnull=True).exists()
    assert AuditEvent.objects.filter(action="collab.member_added", object_id=str(collab.pk),
                                     after__user=person.pk).exists()


def test_only_owner_changes_roles_and_guest_stays_member():
    """FR-1188, FR-1196: роль меняет владелец; гость — только участник; модератор не повышает."""
    owner, moderator, person, guest = _employee(), _employee(), _employee(), _guest()
    collab = collabs.create(owner, title="Роли")
    _join(collab, moderator, CollabMember.Role.MODERATOR)
    _join(collab, person)
    _join(collab, guest)
    member_service.change_role(owner, collab, person, CollabMember.Role.MODERATOR)
    assert CollabMember.objects.get(collab=collab, user=person).role == "moderator"
    with pytest.raises(PermissionDenied):
        member_service.change_role(moderator, collab, person, CollabMember.Role.MEMBER)
    with pytest.raises(member_service.MemberError):
        member_service.change_role(owner, collab, guest, CollabMember.Role.MODERATOR)
    with pytest.raises(member_service.MemberError):
        member_service.change_role(owner, collab, owner, CollabMember.Role.MEMBER)


def test_remove_member_keeps_history_and_closes_guest_session():
    """FR-1196, FR-1197: исключение закрывает чат, `left_at`, история и сессии гостя."""
    owner, guest = _employee(), _guest()
    collab = collabs.create(owner, title="Исключение")
    _join(collab, guest)
    message = Message.objects.create(chat=collab.chat, author=guest, text="История", created_at=timezone.now())
    _session(guest, "guest-session-one")
    member_service.remove_member(owner, collab, guest)
    guest.refresh_from_db()
    assert not CollabMember.objects.filter(collab=collab, user=guest).exists()
    assert ChatMember.objects.get(chat=collab.chat, user=guest).left_at is not None
    assert Message.objects.filter(pk=message.pk, text="История").exists()
    assert not model("core.UserSession").objects.filter(user=guest).exists()
    assert guest.state == UserState.DISMISSED, "последняя коллаба — гость обезличен"
    assert guest.full_name == "Гость" and guest.email.endswith("@collab.invalid")


def test_moderator_removes_member_but_not_another_moderator():
    """FR-1196: модератор исключает участников, но не модераторов и не владельца."""
    owner, moderator, person, other = _employee(), _employee(), _employee(), _employee()
    collab = collabs.create(owner, title="Модерация")
    _join(collab, moderator, CollabMember.Role.MODERATOR)
    _join(collab, person)
    _join(collab, other, CollabMember.Role.MODERATOR)
    member_service.remove_member(moderator, collab, person)
    assert not CollabMember.objects.filter(collab=collab, user=person).exists()
    with pytest.raises(member_service.MemberError):
        member_service.remove_member(moderator, collab, other)
    with pytest.raises(member_service.MemberError):
        member_service.remove_member(moderator, collab, owner)


def test_leave_keeps_history_and_owner_cannot_leave():
    """FR-1197: участник выходит, владелец — нет; история остаётся."""
    owner, person = _employee(), _employee()
    collab = collabs.create(owner, title="Выход")
    _join(collab, person)
    Message.objects.create(chat=collab.chat, author=person, text="До выхода", created_at=timezone.now())
    with pytest.raises(member_service.MemberError):
        member_service.leave(owner, collab)
    member_service.leave(person, collab)
    assert not CollabMember.objects.filter(collab=collab, user=person).exists()
    assert ChatMember.objects.get(chat=collab.chat, user=person).left_at is not None
    assert Message.objects.filter(chat=collab.chat, author=person, text="До выхода").exists()
    assert AuditEvent.objects.filter(action="collab.left", object_id=str(collab.pk),
                                     after__user=person.pk).exists()


def test_guest_cannot_invite_or_manage_roles_by_http():
    """FR-1196: гостю недоступны приглашения и смена ролей — 403."""
    owner, guest = _employee(), _guest()
    collab = collabs.create(owner, title="Права гостя")
    _join(collab, guest)
    client = support.make_client(ip="198.51.100.231")
    done = client.post("/collab/login/", {"email": guest.email, "password": guest.test_password})
    assert done.status_code == 302
    assert client.get(f"/collab/{collab.pk}/invites/").status_code == 403
    assert client.post(f"/collab/{collab.pk}/invites/", {"email": "x@example.com"}).status_code == 403
    assert client.post(f"/collab/{collab.pk}/members/{owner.pk}/role/", {"role": "member"}).status_code == 403
    assert client.get(f"/collab/{collab.pk}/").status_code == 200


def test_guest_last_collab_anonymized_on_leave():
    """FR-1199: выход из последней коллабы обезличивает гостя."""
    owner, guest = _employee(), _guest()
    collab = collabs.create(owner, title="Одна коллаба")
    _join(collab, guest)
    member_service.leave(guest, collab)
    guest.refresh_from_db()
    assert guest.state == UserState.DISMISSED
    assert guest.display_name == "Гость"