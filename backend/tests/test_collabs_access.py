"""T-33004: роли, видимость, создание, переименование, удаление и бюджет (FR-1187, FR-1188, FR-1197, FR-1199)."""
from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.utils import timezone

from apps.collabs.models import Collab, CollabInvite, CollabMember
from apps.collabs.services import access, collabs, pages
from apps.core.models import UserState
from apps.disk.models import Disk
from apps.messenger.models import Chat, ChatMember
from tests import support

pytestmark = pytest.mark.django_db


def _employee(**extra):
    return support.make_employee(totp=False, **extra)


def _guest(**extra):
    return support.make_employee(totp=False, kind="guest", **extra)


def _collab(owner, title="Коллаба"):
    return collabs.create(owner, title=title, description="Описание")


def _join(collab, user, role=CollabMember.Role.MEMBER):
    CollabMember.objects.create(collab=collab, user=user, role=role)
    ChatMember.objects.create(chat=collab.chat, user=user, joined_at=timezone.now())


def _invite(collab, guest):
    return CollabInvite.objects.create(
        collab=collab, email=guest.email, user=guest, invited_by=collab.owner,
        token_hash=f"hash-{guest.pk}-{timezone.now().timestamp()}", code_encrypted="***",
        expires_at=timezone.now() + timedelta(days=7))


def test_roles_and_visibility():
    """FR-1188: роли владельца, модератора и участника; не-член и чужая коллаба — 404."""
    owner, moderator, member, outsider = (_employee() for _ in range(4))
    collab = _collab(owner)
    _join(collab, moderator, CollabMember.Role.MODERATOR)
    _join(collab, member)
    assert access.role_of(owner, collab) == CollabMember.Role.OWNER
    assert access.role_of(moderator, collab) == CollabMember.Role.MODERATOR
    assert access.role_of(member, collab) == CollabMember.Role.MEMBER
    assert access.role_of(outsider, collab) is None
    assert access.member_ids(collab) == {owner.pk, moderator.pk, member.pk}
    assert access.can_manage_members(owner, collab) and access.can_manage_members(moderator, collab)
    assert not access.can_manage_members(member, collab)
    assert access.can_edit(owner, collab) and not access.can_edit(moderator, collab)
    access.require_member(member, collab)
    with pytest.raises(Http404):
        access.require_member(outsider, collab)
    with pytest.raises(PermissionDenied):
        access.require_manager(member, collab)
    with pytest.raises(PermissionDenied):
        access.require_owner(moderator, collab)


def test_list_and_use_right_for_employee_and_guest():
    """FR-1187, FR-1192: список — свои живые коллабы; открыть его можно правом или членством."""
    owner, guest, outsider = _employee(), _guest(), _employee()
    collab = _collab(owner)
    _join(collab, guest)
    assert set(access.list_for(owner)) == {collab}
    assert set(access.list_for(guest)) == {collab}
    assert list(access.list_for(outsider)) == []
    assert access.can_use_list(owner) is True, "владелец — участник коллабы"
    assert access.can_use_list(guest) is True
    permitted = support.make_with_permissions("collabs.use", totp=False)
    other = support.make_with_permissions("staff.view", totp=False)
    assert access.can_use_list(permitted) is True
    assert access.can_use_list(other) is False
    collabs.delete(collab)
    assert list(access.list_for(owner)) == []
    assert access.role_of(owner, collab) is None
    with pytest.raises(Http404):
        access.require_member(owner, collab)


def test_create_builds_chat_disk_and_owner_in_one_transaction():
    """FR-1187: коллаба, групповой чат, участник-владелец и диск коллабы создаются вместе."""
    owner = _employee()
    collab = _collab(owner, "Новая коллаба")
    assert collab.chat.kind == Chat.Kind.GROUP
    assert collab.chat.title == "Новая коллаба"
    assert CollabMember.objects.get(collab=collab, user=owner).role == CollabMember.Role.OWNER
    assert ChatMember.objects.filter(chat=collab.chat, user=owner, is_creator=True).exists()
    assert Disk.objects.get(collab=collab).kind == Disk.Kind.COLLAB
    with pytest.raises(collabs.CollabError):
        collabs.create(_guest(), title="Гость не создаёт")
    with pytest.raises(collabs.CollabError):
        collabs.create(owner, title="   ")


def test_create_rolls_back_on_failure(monkeypatch):
    """FR-1187: сбой на любом шаге не оставляет частичных строк."""
    owner = _employee()
    before = Chat.objects.count()

    def boom(*args, **kwargs):
        raise RuntimeError("диск недоступен")

    monkeypatch.setattr(Disk.objects, "create", boom)
    with pytest.raises(RuntimeError):
        collabs.create(owner, title="Обречённая")
    assert not Collab.objects.filter(title="Обречённая").exists()
    assert Chat.objects.count() == before


def test_rename_syncs_chat_title_and_refuses_deleted():
    """FR-1187, FR-1193: название чата меняется в той же транзакции; удалённую не переименовать."""
    owner = _employee()
    collab = _collab(owner, "Старое")
    collabs.rename(collab, title="Новое")
    collab.refresh_from_db()
    collab.chat.refresh_from_db()
    assert collab.title == "Новое" and collab.chat.title == "Новое"
    collabs.delete(collab)
    with pytest.raises(collabs.CollabError):
        collabs.rename(collab, title="Ещё новее")


def test_soft_delete_closes_chat_and_anonymizes_last_guest_only():
    """FR-1197, FR-1199: мягкое удаление, гашение приглашений, обезличивание гостя без других коллаб."""
    owner, guest = _employee(), _guest(full_name="Внешний Человек")
    first = _collab(owner, "Первая")
    second = _collab(owner, "Вторая")
    _join(first, guest)
    _join(second, guest)
    invite = _invite(first, guest)
    collabs.delete(first)
    first.refresh_from_db()
    guest.refresh_from_db()
    invite.refresh_from_db()
    assert first.deleted_at is not None
    assert not ChatMember.objects.filter(chat=first.chat, left_at__isnull=True).exists()
    assert invite.revoked_at is not None and invite.code_encrypted == ""
    assert guest.state == UserState.ACTIVE and guest.full_name == "Внешний Человек", "есть другая коллаба"
    collabs.delete(second)
    guest.refresh_from_db()
    assert guest.state == UserState.DISMISSED
    assert guest.full_name == "Гость"
    assert guest.email == f"guest-{guest.pk}@collab.invalid"
    assert not guest.has_usable_password()
    assert guest.display_name == "Гость"


def test_anonymize_guest_removes_invites_and_email():
    """FR-1199: обезличивание стирает почту и приглашения, строка остаётся."""
    owner, guest = _employee(), _guest(full_name="Гость Настоящий")
    collab = _collab(owner)
    _join(collab, guest)
    _invite(collab, guest)
    collabs.anonymize_guest(guest)
    guest.refresh_from_db()
    assert guest.full_name == "Гость" and guest.state == UserState.DISMISSED
    assert guest.email.endswith("@collab.invalid")
    assert not CollabInvite.objects.filter(user=guest).exists()
    assert CollabMember.objects.filter(collab=collab, user=guest).exists()


def test_page_and_list_query_budget(django_assert_max_num_queries):
    """NFR-860: список и страница коллабы — не больше десяти запросов на любом числе участников."""
    owner = _employee()
    collab = _collab(owner)
    for _ in range(20):
        _join(collab, _employee())
    with django_assert_max_num_queries(10):
        data = pages.list_context(owner)
        assert data["collabs"] == [collab]
    with django_assert_max_num_queries(10):
        data = pages.page_context(owner, collab)
        assert len(data["members"]) == 21 and data["role"] == CollabMember.Role.OWNER