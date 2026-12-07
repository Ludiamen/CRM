"""T-33016: диск коллабы — доступ, загрузка, выдача и запрет публичных ссылок (FR-1195, NFR-861)."""
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from apps.collabs.models import CollabMember
from apps.collabs.services import collabs
from apps.core.models import UserState
from apps.disk.models import Disk
from apps.disk.services import files, links, storages
from apps.disk.services.storages import DiskError
from apps.messenger.models import ChatMember
from tests import support

pytestmark = pytest.mark.django_db


def _employee():
    return support.make_employee(totp=False)


def _guest():
    return support.make_employee(totp=False, kind="guest", state=UserState.ACTIVE)


def _join(collab, user, role=CollabMember.Role.MEMBER):
    CollabMember.objects.create(collab=collab, user=user, role=role)
    ChatMember.objects.create(chat=collab.chat, user=user, joined_at=timezone.now())


def _upload():
    return SimpleUploadedFile("отчёт.txt", b"collab file", content_type="text/plain")


def test_collab_disk_membership_read_write_and_manage():
    """FR-1195: чтение и запись по членству, модератор управляет, чужой не видит."""
    owner, moderator, member, outsider = _employee(), _employee(), _employee(), _employee()
    collab = collabs.create(owner, title="Диск доступа")
    _join(collab, moderator, CollabMember.Role.MODERATOR)
    _join(collab, member)
    disk = storages.collab_for(collab)
    second = storages.collab_for(collab)
    assert disk.pk == second.pk and disk.kind == Disk.Kind.COLLAB
    assert storages.can_read(owner, disk) and storages.can_read(member, disk)
    assert storages.can_write(member, disk)
    assert storages.can_manage(moderator, disk) and not storages.can_manage(member, disk)
    assert not storages.can_read(outsider, disk) and not storages.can_write(outsider, disk)


def test_deleted_collab_closes_disk():
    """FR-1197: удалённая коллаба закрывает свой диск и страницу."""
    owner = support.make_employee()
    collab = collabs.create(owner, title="Закрытый диск")
    disk = storages.collab_for(collab)
    collabs.delete(collab)
    disk.refresh_from_db()
    assert not storages.can_read(owner, disk)
    assert support.logged_in(owner).get(f"/collab/{collab.pk}/disk/").status_code == 404


def test_upload_clean_and_download_with_x_accel_redirect():
    """NFR-861: загрузка, антивирус и выдача через `X-Accel-Redirect` после проверки членства."""
    owner, member = support.make_employee(), support.make_employee()
    collab = collabs.create(owner, title="Файлы")
    _join(collab, member)
    disk = storages.collab_for(collab)
    row = files.upload(member, disk, None, _upload())
    version = row.versions.get()
    files.clean(version.stored_file)
    row.refresh_from_db()
    response = support.logged_in(member).get(
        f"/collab/{collab.pk}/disk/file/{row.pk}/download/")
    assert response.status_code == 200
    assert response["X-Accel-Redirect"].startswith("/protected/")
    assert response["X-Content-Type-Options"] == "nosniff"
    outsider = support.logged_in(support.make_employee())
    assert outsider.get(f"/collab/{collab.pk}/disk/file/{row.pk}/download/").status_code == 404


def test_upload_limit_is_100_mb():
    """NFR-861: предел файла — 100 МБ; больше — отказ службы."""
    assert files.MAX_BYTES == 100 * 1024 * 1024
    owner = _employee()
    collab = collabs.create(owner, title="Предел")
    disk = storages.collab_for(collab)

    class FakeUpload:
        name = "big.bin"

        def read(self, size):
            return b"x" * size

    import apps.disk.services.files as service

    old = service.MAX_BYTES
    service.MAX_BYTES = 10
    try:
        with pytest.raises(DiskError):
            service.upload(owner, disk, None, FakeUpload())
    finally:
        service.MAX_BYTES = old


def test_public_links_are_forbidden_for_collab_disk():
    """NFR-861: публичные ссылки для диска коллабы недоступны."""
    owner = _employee()
    collab = collabs.create(owner, title="Без ссылок")
    disk = storages.collab_for(collab)
    row = files.upload(owner, disk, None, _upload())
    with pytest.raises(DiskError) as error:
        links.create(owner, disk, file=row)
    assert error.value.code == "links_forbidden"


def test_nginx_allows_105m_for_collab_upload():
    """NFR-861: в обоих конфигах nginx загрузка файла коллабы — 105m."""
    import re

    for name in ("nginx.conf", "nginx.prod.conf"):
        text = support.repo_file("deploy", name).read_text()
        found = re.findall(r"location\s*~\s*\^/collab/\[0-9\]\+/disk/upload/\$\s*\{([^{}]*)\}", text)
        assert len(found) == 1, name
        assert "client_max_body_size 105m" in found[0], name