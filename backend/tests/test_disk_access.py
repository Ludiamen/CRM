"""Срез 031: доступ к хранилищам (T-31003, FR-1149…FR-1152, NFR-837)."""
import pytest

from tests import support

pytestmark = pytest.mark.django_db


def _group(owner, title="Группа доступа 031"):
    from apps.groups.services import groups

    return groups.create(owner, title=title)


def test_personal_disk_is_private_even_for_admin():
    from apps.disk.services import storages

    owner = support.make_with_permissions("disk.use")
    admin = support.make_with_permissions("disk.use", "disk.manage")
    disk = storages.personal_for(owner)
    assert storages.can_read(owner, disk)
    assert not storages.can_read(admin, disk)
    assert not storages.can_write(admin, disk)


def test_common_disk_read_for_use_and_write_for_manage():
    from apps.disk.services import storages

    reader = support.make_with_permissions("disk.use")
    manager = support.make_with_permissions("disk.use", "disk.manage")
    disk = storages.common()
    assert storages.can_read(reader, disk)
    assert not storages.can_write(reader, disk)
    assert storages.can_read(manager, disk) and storages.can_write(manager, disk)


def test_group_disk_uses_membership_and_archive():
    from apps.groups.models import GroupMember
    from apps.disk.services import storages

    owner = support.make_with_permissions("groups.create", "groups.use")
    member = support.make_with_permissions("disk.use")
    stranger = support.make_with_permissions("disk.use")
    group = _group(owner)
    GroupMember.objects.create(group=group, user=member, role=GroupMember.Role.MEMBER)
    disk = storages.group_for(group)
    assert storages.can_read(member, disk) and storages.can_write(member, disk)
    assert not storages.can_read(stranger, disk)
    assert storages.can_manage(owner, disk)
    assert not storages.can_manage(member, disk)
    group.archived_at = group.created_at
    group.save(update_fields=["archived_at"])
    assert storages.can_read(member, disk)
    assert not storages.can_write(member, disk)