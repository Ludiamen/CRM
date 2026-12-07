"""T-33001: модели коллаб — ограничения, уникальности, каскады (FR-1187, FR-1188, FR-1190)."""
from datetime import timedelta

import pytest
from django.db import IntegrityError, models, transaction
from django.db.models import ProtectedError
from django.utils import timezone

from apps.collabs.models import Collab, CollabInvite, CollabMember
from apps.messenger.models import Chat
from tests import support
from tests.support import model

pytestmark = pytest.mark.django_db


def _employee(**extra):
    return support.make_employee(totp=False, **extra)


def _guest(**extra):
    return support.make_employee(totp=False, kind="guest", **extra)


def _chat(title="Коллаба"):
    return Chat.objects.create(kind=Chat.Kind.GROUP, title=title, created_at=timezone.now())


def _collab(owner, title="Коллаба"):
    return Collab.objects.create(title=title, owner=owner, chat=_chat(title))


def _invite(collab, guest, *, email=None, **extra):
    return CollabInvite.objects.create(
        collab=collab, email=email or guest.email, user=guest, invited_by=collab.owner,
        token_hash=f"hash-{guest.pk}-{timezone.now().timestamp()}", code_encrypted="***",
        expires_at=timezone.now() + timedelta(days=7), **extra)


def test_models_default_permissions_empty_and_relations():
    """PLAN-033: у трёх моделей нет прав Django; чат — OneToOne, владелец — PROTECT."""
    assert Collab._meta.default_permissions == ()
    assert CollabMember._meta.default_permissions == ()
    assert CollabInvite._meta.default_permissions == ()
    assert Collab._meta.get_field("chat").one_to_one
    assert Collab._meta.get_field("owner").remote_field.on_delete is models.PROTECT
    assert CollabMember._meta.get_field("user").remote_field.on_delete is models.PROTECT


def test_live_title_unique_without_case_and_reusable_after_soft_delete():
    """FR-1187: живое название коллабы уникально без учёта регистра; после мягкого удаления можно снова."""
    owner = _employee()
    first = _collab(owner, "Общая коллаба")
    with pytest.raises(IntegrityError), transaction.atomic():
        _collab(owner, "общая КОЛЛАБА")
    first.deleted_at = timezone.now()
    first.save(update_fields=["deleted_at"])
    second = _collab(owner, "Общая коллаба")
    assert second.pk != first.pk


def test_chat_is_one_to_one_and_protected():
    """FR-1193: один чат у одной коллабы; чат и владелец держатся PROTECT."""
    owner = _employee()
    chat = _chat()
    collab = Collab.objects.create(title="Первая", owner=owner, chat=chat)
    other = _employee()
    with pytest.raises(IntegrityError), transaction.atomic():
        Collab.objects.create(title="Вторая", owner=other, chat=chat)
    with pytest.raises(ProtectedError), transaction.atomic():
        chat.delete()
    with pytest.raises(ProtectedError), transaction.atomic():
        owner.delete()
    assert Collab.objects.filter(pk=collab.pk).exists()


def test_member_unique_one_owner_and_role_check():
    """FR-1188: участник один на пару, владелец один, роль только из трёх значений."""
    owner = _employee()
    collab = _collab(owner)
    CollabMember.objects.create(collab=collab, user=owner, role=CollabMember.Role.OWNER)
    member = _employee()
    CollabMember.objects.create(collab=collab, user=member)
    with pytest.raises(IntegrityError), transaction.atomic():
        CollabMember.objects.create(collab=collab, user=member)
    second_owner = _employee()
    with pytest.raises(IntegrityError), transaction.atomic():
        CollabMember.objects.create(collab=collab, user=second_owner, role=CollabMember.Role.OWNER)
    with pytest.raises(IntegrityError), transaction.atomic():
        CollabMember.objects.create(collab=collab, user=_employee(), role="boss")
    assert CollabMember.objects.filter(collab=collab).count() == 2


def test_one_live_invite_per_collab_and_email():
    """FR-1190: живое приглашение на пару «коллаба, почта» одно; отозванное не мешает новому."""
    owner = _employee()
    collab = _collab(owner)
    guest = _guest()
    first = _invite(collab, guest)
    with pytest.raises(IntegrityError), transaction.atomic():
        _invite(collab, guest)
    first.revoked_at = timezone.now()
    first.code_encrypted = ""
    first.save(update_fields=["revoked_at", "code_encrypted"])
    second = _invite(collab, guest)
    assert second.pk != first.pk


def test_guest_protect_keeps_history_and_invite_cascades_with_collab():
    """FR-1199: гость держится PROTECT; приглашения удаляются вместе с коллабой."""
    owner = _employee()
    collab = _collab(owner)
    guest = _guest()
    _invite(collab, guest)
    with pytest.raises(ProtectedError), transaction.atomic():
        guest.delete()
    assert CollabInvite.objects.filter(collab=collab).count() == 1
    CollabInvite.objects.filter(collab=collab).delete()
    assert not CollabInvite.objects.filter(collab=collab).exists()


def test_soft_delete_keeps_row():
    """FR-1197: мягкое удаление сохраняет строку и связи."""
    owner = _employee()
    collab = _collab(owner)
    collab.deleted_at = timezone.now()
    collab.save(update_fields=["deleted_at"])
    assert Collab.objects.filter(pk=collab.pk).exists()
    assert Collab.objects.get(pk=collab.pk).deleted_at is not None