"""Срез 031: модели диска и настройки (T-31001, T-31002)."""
import pytest

from tests import support

pytestmark = pytest.mark.django_db


def test_personal_and_common_disks_are_single():
    from apps.disk.services import storages

    user = support.make_employee()
    first = storages.personal_for(user)
    second = storages.personal_for(user)
    assert first.pk == second.pk and first.kind == "personal" and first.owner_id == user.pk
    assert storages.common().pk == storages.common().pk
    assert storages.common().kind == "common"


def test_group_disk_requires_group():
    from apps.disk.services import storages
    from apps.groups.services import groups

    owner = support.make_with_permissions("groups.create", "groups.use")
    group = groups.create(owner, title="Диск группы 031")
    disk = storages.group_for(group)
    assert disk.kind == "group" and disk.group_id == group.pk
    assert storages.group_for(group).pk == disk.pk


def test_settings_defaults_and_choices():
    from apps.disk.models import DiskSettings
    from apps.core.models import StoredFile

    row = DiskSettings.objects.get()
    assert row.public_links_enabled is True
    assert row.version_limit == 50
    assert row.trash_days == 30
    assert {"disk", "doc_template", "doc_output"} <= set(StoredFile.Purpose.values)


def test_name_uniqueness_in_one_folder_only():
    from django.db import IntegrityError, transaction

    from apps.disk.models import DiskFolder
    from apps.disk.services import folders, storages

    user = support.make_with_permissions("disk.use", "disk.manage")
    disk = storages.personal_for(user)
    folders.create(user, disk, None, name="Отчёты")
    with pytest.raises(folders.DiskError) as error:
        folders.create(user, disk, None, name="отчёты")
    assert error.value.code == "name_taken"
    other = storages.common()
    assert folders.create(user, other, None, name="Отчёты").pk
    assert DiskFolder.objects.filter(disk=other).count() == 1