"""Срез 031: настройки диска и очистка корзины (T-31008, T-31012)."""
from datetime import timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from tests import support

pytestmark = pytest.mark.django_db


def test_settings_boundaries_and_audit():
    from apps.core.models import AuditEvent
    from apps.disk.services import settings
    from apps.disk.services.storages import DiskError

    admin = support.make_with_permissions("disk.use", "disk.manage")
    row = settings.update(admin, public_links_enabled=False, version_limit=7, trash_days=14)
    assert (row.public_links_enabled, row.version_limit, row.trash_days) == (False, 7, 14)
    assert AuditEvent.objects.filter(action="disk.settings_changed").exists()
    with pytest.raises(DiskError) as error:
        settings.update(admin, public_links_enabled=True, version_limit=0, trash_days=14)
    assert error.value.field == "version_limit"
    with pytest.raises(DiskError):
        settings.update(admin, public_links_enabled=True, version_limit=10, trash_days=366)


def test_trash_purge_removes_old_rows_and_files():
    from apps.core.models import StoredFile
    from apps.disk.models import DiskFile
    from apps.disk.services import files, storages, trash

    user = support.make_with_permissions("disk.use", "disk.manage")
    disk = storages.personal_for(user)
    row = files.upload(user, disk, None, SimpleUploadedFile("old.txt", b"old", content_type="text/plain"))
    files.clean(row.versions.get().stored_file)
    row.refresh_from_db()
    files.trash(user, row)
    DiskFile.objects.filter(pk=row.pk).update(deleted_at=timezone.now() - timedelta(days=60))
    stored_id = row.versions.get().stored_file_id
    count = trash.purge()
    assert count >= 1
    assert not DiskFile.objects.filter(pk=row.pk).exists()
    assert not StoredFile.objects.filter(pk=stored_id).exists()