"""Создание документов по шаблонам (SPEC-031, FR-1164…FR-1166)."""
import hashlib
import zipfile
from io import BytesIO

from django.apps import apps as django_apps
from django.db import transaction
from django.utils import timezone

from apps.core.models import StoredFile
from apps.core.services import audit, files as core_files, permissions, uploads

from ..models import DocumentTemplate, GeneratedDocument
from . import fields, render, templates
from .templates import DocumentsError

MAX_BYTES = 100 * 1024 * 1024


def _kind(template: DocumentTemplate) -> str:
    path = core_files.attachment_path(template.file)
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
    return "docx" if "word/document.xml" in names else "xlsx"


def can_generate(user, template: DocumentTemplate, employee) -> bool:
    status = StoredFile.objects.filter(pk=template.file_id).values_list("status", flat=True).first()
    if not template.active or status != StoredFile.Status.CLEAN:
        return False
    if employee.pk == user.pk:
        return permissions.has_permission(user, "documents.use")
    return permissions.has_permission(user, "documents.manage")


def store_generated(data: bytes, name: str) -> StoredFile:
    stored = StoredFile.objects.create(
        purpose=StoredFile.Purpose.DOC_OUTPUT, owner=None, size=len(data),
        sha256=hashlib.sha256(data).hexdigest(), content_type="application/octet-stream",
        status=StoredFile.Status.CLEAN, scanned_at=timezone.now())
    uploads.write_file(core_files.attachment_path(stored), data)
    return stored


@transaction.atomic
def generate(user, template: DocumentTemplate, employee, *, ip=None) -> GeneratedDocument:
    if not can_generate(user, template, employee):
        raise DocumentsError("forbidden", "Нет права создать документ.")
    path = core_files.attachment_path(template.file)
    data = path.read_bytes()
    kind = _kind(template)
    values = fields.values_for(employee)
    output = render.docx_bytes(data, values) if kind == "docx" else render.xlsx_bytes(data, values)
    if len(output) > MAX_BYTES:
        raise DocumentsError("file_too_big", "Созданный документ больше 100 МБ.")
    name = f"{template.title} — {employee.full_name}.{kind}"[:255]
    stored = store_generated(output, name)
    row = GeneratedDocument.objects.create(template=template, employee=employee, created_by=user,
                                           file=stored, name=name)
    audit.record("documents.generated", actor=user, object_type="documents.document",
                 object_id=row.pk, after={"template_id": template.pk, "employee_id": employee.pk}, ip=ip)
    return row


def can_view(user, row: GeneratedDocument) -> bool:
    return row.created_by_id == user.pk or permissions.has_permission(user, "documents.manage")


def list_for(user):
    qs = GeneratedDocument.objects.select_related("template", "employee", "created_by")
    if not permissions.has_permission(user, "documents.manage"):
        qs = qs.filter(created_by=user)
    return qs


def download_path(user, row: GeneratedDocument):
    if not can_view(user, row) or row.file.status != StoredFile.Status.CLEAN:
        return None
    return core_files.attachment_path(row.file)


def to_disk(user, row: GeneratedDocument, folder_id=None):
    if not can_view(user, row):
        raise DocumentsError("forbidden", "Документ не найден.")
    if not django_apps.is_installed("apps.disk"):
        raise DocumentsError("disk_off", "Модуль «Диск» выключен.")
    from apps.disk.models import DiskFolder
    from apps.disk.services import files as disk_files, storages

    disk = storages.personal_for(user)
    folder = None
    if folder_id:
        folder = DiskFolder.objects.filter(pk=folder_id, disk=disk, deleted_at__isnull=True).first()
        if folder is None:
            raise DocumentsError("folder_not_found", "Папка не найдена.")
    return disk_files.copy_clean(user, disk, folder, row.file, row.name)