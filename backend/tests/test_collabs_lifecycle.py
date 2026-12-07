"""T-33012: жизненный цикл коллабы — чат, диск, переименование и мягкое удаление (FR-1187, FR-1193…FR-1197)."""
from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied
from django.utils import timezone

from apps.collabs.models import Collab, CollabInvite, CollabMember
from apps.collabs.services import access, collabs
from apps.core.models import AuditEvent, UserState
from apps.disk.models import Disk
from apps.messenger.models import Chat, ChatMember
from apps.messenger.services import chats as chat_service
from apps.tasks.models import Task
from tests import support

pytestmark = pytest.mark.django_db


def _employee():
    return support.make_employee(totp=False)


def _guest():
    return support.make_employee(totp=False, kind="guest", state=UserState.ACTIVE)


def _join(collab, user, role=CollabMember.Role.MEMBER):
    CollabMember.objects.create(collab=collab, user=user, role=role)
    ChatMember.objects.create(chat=collab.chat, user=user, joined_at=timezone.now())


def _invite(collab, guest):
    return CollabInvite.objects.create(
        collab=collab, email=guest.email, user=guest, invited_by=collab.owner,
        token_hash=f"hash-{guest.pk}-{timezone.now().timestamp()}", code_encrypted="***",
        expires_at=timezone.now() + timedelta(days=7))


def test_create_builds_group_chat_owner_member_and_disk():
    """FR-1187, FR-1193, FR-1195: чат вида `group` с названием коллабы, владелец в чате и диск."""
    owner = _employee()
    collab = collabs.create(owner, title="Подрядчик", description="Работы")
    assert collab.chat.kind == Chat.Kind.GROUP
    assert collab.chat.title == "Подрядчик"
    assert CollabMember.objects.get(collab=collab, user=owner).role == CollabMember.Role.OWNER
    assert ChatMember.objects.filter(chat=collab.chat, user=owner, is_creator=True,
                                     left_at__isnull=True).exists()
    assert Disk.objects.get(collab=collab).kind == Disk.Kind.COLLAB
    event = AuditEvent.objects.get(action="collab.created", object_id=str(collab.pk))
    assert event.actor_id == owner.pk
    assert "description" not in event.after and event.after["title"] == "Подрядчик"


def test_rename_changes_chat_title_in_same_transaction():
    """FR-1187, FR-1193: переименование коллабы и её чата — одна транзакция."""
    owner = _employee()
    collab = collabs.create(owner, title="Старое имя")
    collabs.rename(collab, title="Новое имя", actor=owner)
    collab.refresh_from_db()
    collab.chat.refresh_from_db()
    assert collab.title == collab.chat.title == "Новое имя"
    event = AuditEvent.objects.get(action="collab.renamed", object_id=str(collab.pk))
    assert event.before["title"] == "Старое имя" and event.after["title"] == "Новое имя"


def test_disk_for_is_idempotent_and_recreates_missing_disk():
    """FR-1195: диск коллабы один; при открытии создаётся `get_or_create`."""
    owner = _employee()
    collab = collabs.create(owner, title="Диск")
    first = collabs.disk_for(collab)
    second = collabs.disk_for(collab)
    assert first.pk == second.pk and first.kind == Disk.Kind.COLLAB
    first.delete()
    recreated = collabs.disk_for(collab)
    assert recreated.pk != first.pk and recreated.collab_id == collab.pk


def test_soft_delete_closes_chat_and_hides_tasks_and_disk_but_keeps_chat():
    """FR-1197, FR-1199: состав чата закрыт, приглашения погашены, чат и данные остаются."""
    owner, guest = _employee(), _guest()
    invite_guest = _guest()
    collab = collabs.create(owner, title="Удаляемая")
    _join(collab, guest)
    invite = _invite(collab, invite_guest)
    disk = Disk.objects.get(collab=collab)
    task = Task.objects.create(title="В работе", author=owner, assignee=guest, collab=collab)

    collabs.delete(collab, actor=owner)
    collab.refresh_from_db()
    invite.refresh_from_db()
    guest.refresh_from_db()
    assert collab.deleted_at is not None
    assert Chat.objects.filter(pk=collab.chat_id).exists(), "чат не удаляется"
    assert not ChatMember.objects.filter(chat=collab.chat, left_at__isnull=True).exists()
    assert invite.revoked_at is not None and invite.code_encrypted == ""
    assert guest.state == UserState.DISMISSED
    assert Chat.objects.filter(pk=collab.chat_id).exists()
    assert not access.can_view(owner, collab)
    from apps.tasks.services import access as task_access

    assert not task_access.visible(owner, task)
    assert not task_access.visible(owner, Task.objects.get(pk=task.pk))
    from apps.disk.services import storages

    disk.refresh_from_db()
    assert not storages.can_read(owner, disk)
    assert AuditEvent.objects.filter(action="collab.deleted", object_id=str(collab.pk)).exists()


def test_messenger_cannot_delete_or_leave_collab_chat():
    """FR-1193: чат коллабы не удаляется и не покидается из мессенджера."""
    owner = _employee()
    collab = collabs.create(owner, title="Чат коллабы")
    with pytest.raises(PermissionDenied):
        chat_service.delete(collab.chat, owner)
    with pytest.raises(PermissionDenied):
        chat_service.leave(collab.chat, owner)
    with pytest.raises(PermissionDenied):
        chat_service.remove_members(collab.chat, owner, [owner.pk])


def test_non_member_and_deleted_collab_page_are_404():
    """FR-1187: чужая и удалённая коллаба неотличимы от несуществующей."""
    owner, outsider = support.make_employee(), support.make_employee()
    collab = collabs.create(owner, title="Закрытая")
    client = support.logged_in(outsider)
    assert client.get(f"/collab/{collab.pk}/").status_code == 404
    collabs.delete(collab)
    assert support.logged_in(owner).get(f"/collab/{collab.pk}/").status_code == 404