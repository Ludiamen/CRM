"""Срез 031: генератор документов (T-31014…T-31016, FR-1162…FR-1167)."""
import zipfile
from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from tests import support

pytestmark = pytest.mark.django_db


def _docx(text="${full_name} — ${position}"):
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml",
                         '<?xml version="1.0" encoding="UTF-8"?>'
                         '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                         f'<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>')
    return buffer.getvalue()


def _xlsx(text="${full_name}"):
    from openpyxl import Workbook

    buffer = BytesIO()
    book = Workbook()
    book.active["A1"] = text
    book.save(buffer)
    return buffer.getvalue()


def _template(user, data=None, name="Шаблон.docx", title="Акт 031"):
    from apps.documents.services import files as doc_files, templates

    row = templates.create(user, SimpleUploadedFile(name, data or _docx()), title=title)
    doc_files.clean(row.file)
    row.refresh_from_db()
    return row


def test_unknown_field_is_rejected():
    from apps.documents.services import templates

    user = support.make_with_permissions("documents.manage", "documents.use")
    with pytest.raises(templates.DocumentsError) as error:
        templates.create(user, SimpleUploadedFile("x.docx", _docx("${unknown}")), title="Ошибка")
    assert error.value.code == "unknown_fields"


def test_docx_generation_for_self_and_other():
    from apps.documents.services import documents

    manager = support.make_with_permissions("documents.manage", "documents.use")
    employee = support.make_employee(full_name="Иванов Иван", position="Инженер")
    template = _template(manager)
    row = documents.generate(manager, template, employee)
    path = documents.download_path(manager, row)
    assert path.exists()
    with zipfile.ZipFile(path) as archive:
        body = archive.read("word/document.xml").decode()
    assert "Иванов Иван" in body and "Инженер" in body
    assert documents.generate(manager, template, manager).pk
    with pytest.raises(documents.DocumentsError):
        documents.generate(employee, template, manager)


def test_xlsx_generation_and_to_disk():
    from apps.documents.services import documents

    manager = support.make_with_permissions("documents.manage", "documents.use", "disk.use")
    employee = support.make_employee(full_name="Петров Пётр")
    template = _template(manager, _xlsx(), name="Шаблон.xlsx", title="Список 031")
    row = documents.generate(manager, template, employee)
    path = documents.download_path(manager, row)
    from openpyxl import load_workbook

    book = load_workbook(BytesIO(path.read_bytes()))
    assert book.active["A1"].value == "Петров Пётр"
    book.close()
    disk_file = documents.to_disk(manager, row)
    assert disk_file.name.endswith(".xlsx")


def test_template_delete_is_blocked_after_documents():
    from apps.documents.services import documents, templates

    manager = support.make_with_permissions("documents.manage", "documents.use")
    template = _template(manager)
    documents.generate(manager, template, manager)
    with pytest.raises(templates.DocumentsError) as error:
        templates.delete(manager, template)
    assert error.value.code == "template_in_use"