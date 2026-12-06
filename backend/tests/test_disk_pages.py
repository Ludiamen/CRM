"""Срез 031: страницы диска и генератора (T-31005, T-31016)."""
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from tests import support

pytestmark = pytest.mark.django_db


def test_disk_page_requires_permission_and_lists_files():
    from apps.disk.services import files, storages

    user = support.make_with_permissions("disk.use")
    client = support.logged_in(user)
    page = client.get("/disk/")
    assert page.status_code == 200 and b"/disk/" in page.content
    disk = storages.personal_for(user)
    row = files.upload(user, disk, None, SimpleUploadedFile("page.txt", b"page", content_type="text/plain"))
    files.clean(row.versions.get().stored_file)
    page = client.get("/disk/")
    assert b"page.txt" in page.content
    assert client.get(f"/disk/file/{row.pk}/download/").status_code == 200

    other = support.logged_in(support.make_with_permissions("disk.use"))
    assert other.get(f"/disk/file/{row.pk}/download/").status_code == 404

    denied = support.logged_in(support.make_employee())
    assert denied.get("/disk/").status_code == 403


def test_documents_page_and_template_upload():
    from apps.documents.models import DocumentTemplate

    manager = support.make_with_permissions("documents.manage", "documents.use")
    client = support.logged_in(manager)
    assert client.get("/documents/").status_code == 200
    assert client.get("/documents/templates/").status_code == 200

    import zipfile
    from io import BytesIO

    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml",
                         '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                         '<w:body><w:p><w:r><w:t>${full_name}</w:t></w:r></w:p></w:body></w:document>')
    response = client.post("/documents/templates/", {
        "title": "Шаблон 031", "file": SimpleUploadedFile("t.docx", buffer.getvalue())})
    assert response.status_code == 302
    assert DocumentTemplate.objects.filter(title="Шаблон 031").exists()

    plain = support.logged_in(support.make_with_permissions("documents.use"))
    assert plain.get("/documents/templates/").status_code == 403