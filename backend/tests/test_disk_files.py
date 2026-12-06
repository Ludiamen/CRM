"""Срез 031: файлы, версии и границы (T-31004, T-31006, FR-1154…FR-1156)."""
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from tests import support

pytestmark = pytest.mark.django_db


def _user():
    return support.make_with_permissions("disk.use", "disk.manage")


def _disk(user):
    from apps.disk.services import storages

    return storages.personal_for(user)


def _file(name="отчёт.txt", data=b"hello 031"):
    return SimpleUploadedFile(name, data, content_type="text/plain")


def test_upload_pending_clean_download_and_trash():
    from apps.disk.services import files, storages

    user = _user()
    disk = _disk(user)
    row = files.upload(user, disk, None, _file())
    version = row.versions.get()
    assert version.state == "pending"
    assert files.download_path(user, row) is None
    stored = version.stored_file
    files.clean(stored)
    row.refresh_from_db()
    assert row.current_version_id == version.pk
    assert files.download_path(user, row).exists()
    files.trash(user, row)
    assert files.file_or_none(user, row.pk) is None
    files.restore(user, row)
    assert files.file_or_none(user, row.pk) is not None


def test_executable_is_rejected():
    from apps.disk.services import files, storages
    from apps.disk.services.storages import DiskError

    user = _user()
    with pytest.raises(DiskError) as error:
        files.upload(user, _disk(user), None, _file("virus.exe", b"MZ..."))
    assert error.value.code == "file_executable"


def test_size_limit_boundary(monkeypatch):
    from apps.disk.services import files, storages
    from apps.disk.services.storages import DiskError

    class FakeUpload:
        name = "big.bin"

        def read(self, size):
            return b"x" * size

    monkeypatch.setattr(files, "MAX_BYTES", 10)
    user = _user()
    with pytest.raises(DiskError) as error:
        files.upload(user, _disk(user), None, FakeUpload())
    assert error.value.code == "file_too_big"


def test_versions_restore_and_delete():
    from apps.disk.services import files, storages

    user = _user()
    disk = _disk(user)
    row = files.upload(user, disk, None, _file(data=b"one"))
    files.clean(row.versions.get().stored_file)
    second = files.new_version(user, row, _file("v2.txt", b"two"))
    files.clean(second.stored_file)
    row.refresh_from_db()
    assert row.versions.count() == 2
    restored = files.restore_version(user, row, 1)
    assert restored.state == "active" and restored.number == 3
    row.refresh_from_db()
    assert row.current_version_id == restored.pk
    stored = files.delete_version(user, row, 2)
    assert stored and row.versions.count() == 2


def test_quarantine_keeps_current_version():
    from apps.disk.services import files, storages

    user = _user()
    disk = _disk(user)
    row = files.upload(user, disk, None, _file(data=b"good"))
    files.clean(row.versions.get().stored_file)
    pending = files.new_version(user, row, _file("bad.txt", b"bad"))
    files.found(pending.stored_file, "EICAR")
    pending.refresh_from_db()
    row.refresh_from_db()
    assert pending.state == "quarantined"
    assert row.current_version.number == 1