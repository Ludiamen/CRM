"""Срез 045: вложения обращений, ClamAV, эскизы и доступ к файлам (FR-1304, NFR-908)."""
import io
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from tests import support
from tests.support import model

pytestmark = pytest.mark.django_db


def _png() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), (20, 80, 160)).save(buffer, format="PNG")
    return buffer.getvalue()


def _pdf() -> bytes:
    return b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"


def _post(client, *, files, title="Обращение с файлами", links=""):
    return client.post("/feedback/new/", {"kind": "remark", "title": title, "text": "Описание",
                                          "links": links, "files": files})


def test_upload_pending_file_shown_without_link_then_clean_with_thumb(monkeypatch, protected_root):
    author = support.make_employee()
    client = support.logged_in(author)
    response = _post(client, files=[SimpleUploadedFile("снимок.png", _png(), content_type="image/png")])
    assert response.status_code == 302
    item = model("feedback.FeedbackItem").objects.get()
    attachment = item.attachments.select_related("file").get()
    assert attachment.file.purpose == "feedback" and attachment.file.status == "pending"
    assert attachment.name == "снимок.png"
    assert (protected_root / "incoming" / str(attachment.file.pk)).is_file()
    card = client.get(f"/feedback/{item.pk}/")
    html = card.content.decode()
    assert "снимок.png" in html and "проверяется" in html
    assert f"/feedback/{item.pk}/files/{attachment.pk}/" not in html
    assert client.get(f"/feedback/{item.pk}/files/{attachment.pk}/").status_code == 404
    assert client.get(f"/feedback/{item.pk}/files/{attachment.pk}/thumb/").status_code == 404

    from apps.core import tasks
    from apps.integrations.clamav.services import ScanResult

    monkeypatch.setattr(tasks.clamav, "scan", lambda path: ScanResult(True, ""))
    tasks.scan_file(str(attachment.file.pk))
    attachment.refresh_from_db()
    attachment.file.refresh_from_db()
    assert attachment.file.status == "clean" and attachment.thumb.endswith(".jpg")
    download = client.get(f"/feedback/{item.pk}/files/{attachment.pk}/")
    assert download.status_code == 200
    assert download["X-Accel-Redirect"].startswith("/protected/attachments/")
    assert download["X-Content-Type-Options"] == "nosniff" and download["Cache-Control"] == "no-store"
    thumb = client.get(f"/feedback/{item.pk}/files/{attachment.pk}/thumb/")
    assert thumb.status_code == 200
    assert thumb["X-Accel-Redirect"] == f"/protected/attachments/thumbs/{Path(attachment.thumb).name}"
    html = client.get(f"/feedback/{item.pk}/").content.decode()
    assert f"/feedback/{item.pk}/files/{attachment.pk}/" in html
    assert "проверяется" not in html


def test_quarantine_file_not_given_and_other_item_file_404(monkeypatch, protected_root):
    author = support.make_employee()
    client = support.logged_in(author)
    _post(client, files=[SimpleUploadedFile("документ.pdf", _pdf(), content_type="application/pdf")])
    item = model("feedback.FeedbackItem").objects.get()
    attachment = item.attachments.select_related("file").get()
    from apps.core import tasks
    from apps.integrations.clamav.services import ScanResult

    monkeypatch.setattr(tasks.clamav, "scan", lambda path: ScanResult(False, "EICAR-Test"))
    tasks.scan_file(str(attachment.file.pk))
    attachment.refresh_from_db()
    attachment.file.refresh_from_db()
    assert attachment.file.status == "quarantine"
    assert client.get(f"/feedback/{item.pk}/files/{attachment.pk}/").status_code == 404
    assert client.get(f"/feedback/{item.pk}/files/{attachment.pk}/thumb/").status_code == 404
    html = client.get(f"/feedback/{item.pk}/").content.decode()
    assert "карантин" in html and f"/feedback/{item.pk}/files/{attachment.pk}/" not in html
    assert client.get(f"/feedback/{item.pk}/files/999999/").status_code == 404
    other = support.logged_in(support.make_employee())
    assert other.get(f"/feedback/{item.pk}/files/{attachment.pk}/").status_code == 404


def test_pdf_accepted_and_limits_and_types_rejected(monkeypatch, protected_root):
    author = support.make_employee()
    client = support.logged_in(author)
    ok = _post(client, files=[SimpleUploadedFile("паспорт.pdf", _pdf(), content_type="application/pdf")],
               title="С PDF")
    assert ok.status_code == 302
    item = model("feedback.FeedbackItem").objects.get(title="С PDF")
    attachment = item.attachments.select_related("file").get()
    assert attachment.file.purpose == "feedback" and attachment.name == "паспорт.pdf"

    before = model("feedback.FeedbackItem").objects.count()
    bad_type = _post(client, files=[SimpleUploadedFile("заметка.txt", b"text", content_type="text/plain")],
                     title="Плохой тип")
    assert bad_type.status_code == 200 and 'data-feedback-error="files"' in bad_type.content.decode()
    gif = io.BytesIO()
    Image.new("RGB", (4, 4), (1, 2, 3)).save(gif, format="GIF")
    bad_gif = _post(client, files=[SimpleUploadedFile("анимация.gif", gif.getvalue(), content_type="image/gif")],
                    title="GIF")
    assert bad_gif.status_code == 200 and 'data-feedback-error="files"' in bad_gif.content.decode()
    monkeypatch.setattr("apps.feedback.services.files.MAX_FILE", 10)
    too_big = _post(client, files=[SimpleUploadedFile("большой.png", _png(), content_type="image/png")],
                    title="Большой")
    assert too_big.status_code == 200 and 'data-feedback-error="files"' in too_big.content.decode()
    monkeypatch.setattr("apps.feedback.services.files.MAX_FILE", 20 * 1024 * 1024)
    many = [SimpleUploadedFile(f"файл-{i}.png", _png(), content_type="image/png") for i in range(6)]
    too_many = _post(client, files=many, title="Много файлов")
    assert too_many.status_code == 200 and 'data-feedback-error="files"' in too_many.content.decode()
    assert model("feedback.FeedbackItem").objects.count() == before
