"""Срез 031: публичные ссылки (T-31010, FR-1157, NFR-838)."""
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from tests import support

pytestmark = pytest.mark.django_db


def _ready_file(user):
    from apps.disk.services import files, storages, links

    disk = storages.personal_for(user)
    row = files.upload(user, disk, None, SimpleUploadedFile("link.txt", b"link 031", content_type="text/plain"))
    files.clean(row.versions.get().stored_file)
    row.refresh_from_db()
    return row, links.create(user, disk, file=row)


def test_public_link_flow_with_fragment_and_post():
    from apps.disk.services import links

    user = support.make_with_permissions("disk.use")
    row, (link, token) = _ready_file(user)
    assert f"/d/#{token}" in links.url_for(token)
    client = support.make_client()
    assert client.get("/d/").status_code == 200
    response = client.post("/d/open/", {"token": token})
    assert response.status_code == 302
    page = client.get("/d/view/")
    assert page.status_code == 200 and b"link.txt" in page.content
    download = client.get(f"/d/file/{row.pk}/download/")
    assert download.status_code == 200
    assert download["Cache-Control"] == "no-store"
    assert download["Referrer-Policy"] == "no-referrer"
    assert download["X-Robots-Tag"] == "noindex"
    links.revoke(user, link)
    assert client.post("/d/open/", {"token": token}).status_code == 404


def test_disabled_public_links_and_bad_token():
    from apps.disk.services import links, settings

    user = support.make_with_permissions("disk.use", "disk.manage")
    _, _ = _ready_file(user)
    settings.update(user, public_links_enabled=False, version_limit=50, trash_days=30)
    client = support.make_client()
    assert client.post("/d/open/", {"token": "x" * 43}).status_code == 404
    assert links.enabled() is False