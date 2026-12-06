"""Срез 031: групповой диск и защита удаления группы (T-31009, FR-1152)."""
import pytest

from tests import support

pytestmark = pytest.mark.django_db


def _group(owner):
    from apps.groups.services import groups

    return groups.create(owner, title="Группа с диском 031")


def test_group_with_disk_cannot_be_deleted():
    from apps.disk.services import folders, storages
    from apps.groups.services import groups
    from apps.groups.services.groups import GroupError

    owner = support.make_with_permissions("groups.create", "groups.use", "disk.use")
    group = _group(owner)
    disk = storages.group_for(group)
    folders.create(owner, disk, None, name="Документы")
    group.archived_at = group.created_at
    group.save(update_fields=["archived_at"])
    with pytest.raises(GroupError) as error:
        groups.delete(owner, group)
    assert error.value.code == "group_has_disk"


def test_empty_group_disk_does_not_block_deletion():
    from apps.groups.services import groups
    from apps.groups.services.groups import GroupError

    owner = support.make_with_permissions("groups.create", "groups.use", "disk.use")
    group = _group(owner)
    group.archived_at = group.created_at
    group.save(update_fields=["archived_at"])
    deleted = groups.delete(owner, group)
    assert deleted.deleted_at is not None