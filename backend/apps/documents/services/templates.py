"""Шаблоны документов: загрузка, проверка и активность (SPEC-031, FR-1162)."""
import re
import zipfile
from io import BytesIO

from defusedxml import ElementTree
from django.db import transaction
from django.utils import timezone

from apps.core.models import StoredFile
from apps.core.services import audit, uploads

from ..models import DocumentTemplate, GeneratedDocument
from .fields import CODES

MAX_BYTES = 100 * 1024 * 1024
PLACEHOLDER = re.compile(r"\$\{([A-Za-z0-9_]+)\}")
EXTENSIONS = (".docx", ".xlsx")
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class DocumentsError(ValueError):
    def __init__(self, code: str, message: str, field: str = ""):
        super().__init__(message)
        self.code = code
        self.message = message
        self.field = field


def _extension(name: str) -> str:
    name = (name or "").lower()
    for ext in EXTENSIONS:
        if name.endswith(ext):
            return ext[1:]
    return ""


def _docx_codes(data: bytes) -> set[str]:
    codes = set()
    with zipfile.ZipFile(BytesIO(data)) as archive:
        names = [name for name in archive.namelist()
                 if name == "word/document.xml" or re.match(r"word/(header|footer)\d*\.xml$", name)]
        if not names:
            raise DocumentsError("bad_template", "В файле нет документа Word.", "file")
        for name in names:
            root = ElementTree.fromstring(archive.read(name))
            for paragraph in root.iter(W + "p"):
                text = "".join(node.text or "" for node in paragraph.iter(W + "t"))
                codes.update(PLACEHOLDER.findall(text))
    return codes


def _xlsx_codes(data: bytes) -> set[str]:
    from openpyxl import load_workbook

    codes = set()
    workbook = load_workbook(BytesIO(data), read_only=True, data_only=False)
    for sheet in workbook.worksheets:
        for row in sheet.iter_rows():
            for cell in row:
                if isinstance(cell.value, str):
                    codes.update(PLACEHOLDER.findall(cell.value))
    workbook.close()
    return codes


def validate(data: bytes, name: str, size: int) -> str:
    if size > MAX_BYTES:
        raise DocumentsError("file_too_big", "Файл больше 100 МБ.", "file")
    ext = _extension(name)
    if not ext:
        raise DocumentsError("bad_type", "Шаблон должен быть .docx или .xlsx.", "file")
    if data[:2] != b"PK":
        raise DocumentsError("bad_type", "Файл не похож на документ .docx или .xlsx.", "file")
    try:
        codes = _docx_codes(data) if ext == "docx" else _xlsx_codes(data)
    except DocumentsError:
        raise
    except (zipfile.BadZipFile, KeyError, ValueError, OSError):
        raise DocumentsError("bad_template", "Не удалось прочитать шаблон.", "file") from None
    unknown = sorted(set(codes) - set(CODES))
    if unknown:
        raise DocumentsError("unknown_fields",
                             "Неизвестные поля: " + ", ".join(unknown) + ".", "file")
    return ext


@transaction.atomic
def create(user, upload, *, title: str, ip=None) -> DocumentTemplate:
    if upload is None:
        raise DocumentsError("file_required", "Выберите шаблон.", "file")
    name = getattr(upload, "name", "")
    data = upload.read(MAX_BYTES + 1)
    ext = validate(data, name, len(data))
    title = (title or "").strip()
    if not title:
        raise DocumentsError("title_required", "Укажите название шаблона.", "title")
    if len(title) > 200:
        raise DocumentsError("title_long", "Название длиннее 200 знаков.", "title")
    stored = uploads.store(data, name, "doc_template")
    row = DocumentTemplate.objects.create(title=title, provider="employee", file=stored, created_by=user)
    audit.record("documents.template_saved", actor=user, object_type="documents.template",
                 object_id=row.pk, after={"template_type": ext}, ip=ip)
    return row


def set_active(user, template: DocumentTemplate, active: bool, *, ip=None) -> DocumentTemplate:
    template.active = bool(active)
    template.updated_at = timezone.now()
    template.save(update_fields=["active", "updated_at"])
    audit.record("documents.template_saved", actor=user, object_type="documents.template",
                 object_id=template.pk, after={"is_active": template.active}, ip=ip)
    return template


def can_delete(template: DocumentTemplate) -> bool:
    return not GeneratedDocument.objects.filter(template=template).exists()


def delete(user, template: DocumentTemplate, *, ip=None) -> None:
    if not can_delete(template):
        raise DocumentsError("template_in_use", "По шаблону уже созданы документы: выключите его.", "template")
    stored = template.file
    audit.record("documents.template_saved", actor=user, object_type="documents.template",
                 object_id=template.pk, after={"is_deleted": True}, ip=ip)
    template.delete()
    if stored.status == StoredFile.Status.CLEAN:
        from apps.core.services import files

        files.remove_paths([files.attachment_path(stored)])
    StoredFile.objects.filter(pk=stored.pk).delete()