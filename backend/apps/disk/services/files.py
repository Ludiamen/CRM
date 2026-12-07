"""Файлы диска: загрузка, версии, корзина, копирование (SPEC-031)."""
import hashlib

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.core.models import StoredFile
from apps.core.services import audit, files as core_files, uploads

from ..models import Disk, DiskFile, DiskFolder, DiskVersion
from . import storages
from .folders import clean_name, hidden
from .storages import DiskError

MAX_BYTES = 100 * 1024 * 1024
MESSAGES = {
    "too_big": f"Файл больше {MAX_BYTES // (1024 * 1024)} МБ.",
    "executable": "Исполняемые файлы не принимаются.",
    "encrypted": "Архивы с паролем не принимаются.",
}


def file_or_none(user, file_id) -> DiskFile | None:
    row = (DiskFile.objects.select_related("disk", "disk__group", "disk__collab", "folder", "current_version")
           .filter(pk=file_id).first())
    if row is None or row.deleted_at is not None or hidden(row.folder):
        return None
    if not storages.can_read(user, row.disk):
        return None
    return row


def _read_upload(upload, name: str) -> bytes:
    if upload is None:
        raise DiskError("file_required", "Выберите файл.", "file")
    data = upload.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise DiskError("file_too_big", MESSAGES["too_big"], "file")
    reason = uploads.reject_reason(name, data, len(data), MAX_BYTES)
    if reason:
        raise DiskError(f"file_{reason}", MESSAGES[reason], "file")
    return data


def clean_filename(value) -> str:
    name = (value or "").strip().replace("\\", "/").rsplit("/", 1)[-1]
    if not name:
        raise DiskError("name_required", "Укажите название файла.", "name")
    if len(name) > 255:
        raise DiskError("name_long", "Название файла длиннее 255 знаков.", "name")
    return name


def _check_folder(disk: Disk, folder: DiskFolder | None) -> None:
    if folder is not None and (folder.disk_id != disk.pk or hidden(folder)):
        raise DiskError("folder_not_found", "Папка не найдена.", "folder")


@transaction.atomic
def upload(user, disk: Disk, folder: DiskFolder | None, upload, *, name=None, description="", ip=None) -> DiskFile:
    if not storages.can_write(user, disk):
        raise DiskError("forbidden", "Нет права записи в это хранилище.")
    _check_folder(disk, folder)
    filename = clean_filename(name or getattr(upload, "name", ""))
    data = _read_upload(upload, filename)
    try:
        row = DiskFile.objects.create(disk=disk, folder=folder, name=filename, description=(description or "")[:2000],
                                      size=len(data), content_type="application/octet-stream", created_by=user)
    except IntegrityError:
        raise DiskError("name_taken", "Файл с таким названием уже есть.", "name") from None
    stored = uploads.store(data, filename, "disk")
    DiskVersion.objects.create(file=row, stored_file=stored, number=1, state=DiskVersion.State.PENDING,
                               size=len(data), content_type=stored.content_type, uploaded_by=user)
    audit.record("disk.file_uploaded", actor=user, object_type="disk.file", object_id=row.pk,
                 after={"disk_kind": disk.kind, "file_size": len(data)}, ip=ip)
    return row


@transaction.atomic
def new_version(user, file: DiskFile, upload, *, ip=None) -> DiskVersion:
    row = DiskFile.objects.select_for_update().select_related("disk").get(pk=file.pk)
    if row.deleted_at is not None or not storages.can_write(user, row.disk):
        raise DiskError("forbidden", "Нет права загрузить версию.")
    if row.versions.filter(state=DiskVersion.State.PENDING).exists():
        raise DiskError("file_pending", "Предыдущая версия ещё проверяется.")
    filename = clean_filename(getattr(upload, "name", row.name))
    data = _read_upload(upload, filename)
    last = row.versions.order_by("-number").values_list("number", flat=True).first() or 0
    stored = uploads.store(data, filename, "disk")
    version = DiskVersion.objects.create(file=row, stored_file=stored, number=last + 1,
                                         state=DiskVersion.State.PENDING, size=len(data),
                                         content_type=stored.content_type, uploaded_by=user)
    audit.record("disk.version_uploaded", actor=user, object_type="disk.file", object_id=row.pk,
                 after={"version_number": version.number}, ip=ip)
    return version


def download_path(user, file: DiskFile):
    row = file_or_none(user, file.pk)
    if row is None or row.current_version_id is None:
        return None
    version = row.current_version
    if version.state != DiskVersion.State.ACTIVE or version.stored_file.status != StoredFile.Status.CLEAN:
        return None
    return core_files.attachment_path(version.stored_file)


def _copy_clean(stored: StoredFile, purpose="disk") -> StoredFile:
    source = core_files.attachment_path(stored)
    data = source.read_bytes()
    copy = StoredFile.objects.create(purpose=purpose, owner=None, size=len(data),
                                     sha256=hashlib.sha256(data).hexdigest(),
                                     content_type=stored.content_type, status=StoredFile.Status.CLEAN,
                                     scanned_at=timezone.now())
    target = core_files.attachment_path(copy)
    uploads.write_file(target, data)
    return copy


@transaction.atomic
def copy_clean(user, disk: Disk, folder: DiskFolder | None, stored: StoredFile, name: str, *, ip=None) -> DiskFile:
    """Копия готового файла (например, созданного документа) в диск."""
    if not storages.can_write(user, disk):
        raise DiskError("forbidden", "Нет права записи в это хранилище.")
    _check_folder(disk, folder)
    filename = clean_filename(name)
    try:
        row = DiskFile.objects.create(disk=disk, folder=folder, name=filename, size=stored.size,
                                      content_type=stored.content_type, created_by=user)
    except IntegrityError:
        raise DiskError("name_taken", "Файл с таким названием уже есть.", "name") from None
    copy = _copy_clean(stored)
    version = DiskVersion.objects.create(file=row, stored_file=copy, number=1, state=DiskVersion.State.ACTIVE,
                                         size=copy.size, content_type=copy.content_type, uploaded_by=user)
    row.current_version = version
    row.size = copy.size
    row.content_type = copy.content_type
    row.save(update_fields=["current_version", "size", "content_type"])
    audit.record("disk.file_uploaded", actor=user, object_type="disk.file", object_id=row.pk,
                 after={"disk_kind": disk.kind, "is_copy": True}, ip=ip)
    return row


@transaction.atomic
def trash(user, file: DiskFile, *, ip=None) -> DiskFile:
    row = DiskFile.objects.select_for_update().select_related("disk").get(pk=file.pk)
    if row.deleted_at is not None or not storages.can_manage_item(user, row.disk, row.created_by_id):
        raise DiskError("forbidden", "Нет права удалить файл.")
    row.deleted_at = timezone.now()
    row.updated_at = row.deleted_at
    row.save(update_fields=["deleted_at", "updated_at"])
    audit.record("disk.file_deleted", actor=user, object_type="disk.file", object_id=row.pk, ip=ip)
    return row


@transaction.atomic
def restore(user, file: DiskFile, *, ip=None) -> DiskFile:
    row = DiskFile.objects.select_for_update().select_related("disk").get(pk=file.pk)
    if row.deleted_at is None or not storages.can_write(user, row.disk):
        raise DiskError("forbidden", "Файл нельзя восстановить.")
    if row.folder_id and hidden(row.folder):
        row.folder = None
    row.deleted_at = None
    row.updated_at = timezone.now()
    row.save(update_fields=["folder", "deleted_at", "updated_at"])
    audit.record("disk.file_restored", actor=user, object_type="disk.file", object_id=row.pk, ip=ip)
    return row


@transaction.atomic
def destroy(user, file: DiskFile, *, ip=None) -> set:
    row = DiskFile.objects.select_for_update().select_related("disk").get(pk=file.pk)
    if row.deleted_at is None or not storages.can_write(user, row.disk):
        raise DiskError("forbidden", "Удалить навсегда можно только из корзины.")
    stored = set(row.versions.values_list("stored_file_id", flat=True))
    audit.record("disk.file_destroyed", actor=user, object_type="disk.file", object_id=row.pk, ip=ip)
    row.delete()
    return stored


def delete_version(user, file: DiskFile, number: int, *, ip=None) -> set:
    with transaction.atomic():
        row = DiskFile.objects.select_for_update().select_related("disk").get(pk=file.pk)
        version = row.versions.select_for_update().filter(number=number).first()
        if version is None or not storages.can_write(user, row.disk):
            raise DiskError("forbidden", "Версия не найдена.")
        if row.current_version_id == version.pk:
            raise DiskError("current_version", "Текущую версию удалить нельзя.")
        stored = version.stored_file_id
        audit.record("disk.version_deleted", actor=user, object_type="disk.file", object_id=row.pk,
                     after={"version_number": number}, ip=ip)
        version.delete()
    return {stored}


def restore_version(user, file: DiskFile, number: int, *, ip=None) -> DiskVersion:
    with transaction.atomic():
        row = DiskFile.objects.select_for_update().select_related("disk").get(pk=file.pk)
        version = row.versions.select_related("stored_file").filter(number=number).first()
        if version is None or version.state != DiskVersion.State.ACTIVE or not storages.can_write(user, row.disk):
            raise DiskError("forbidden", "Версия не найдена.")
        copy = _copy_clean(version.stored_file)
        last = row.versions.order_by("-number").values_list("number", flat=True).first() or 0
        new = DiskVersion.objects.create(file=row, stored_file=copy, number=last + 1,
                                         state=DiskVersion.State.ACTIVE, size=copy.size,
                                         content_type=copy.content_type, uploaded_by=user)
        row.current_version = new
        row.size = copy.size
        row.content_type = copy.content_type
        row.updated_at = timezone.now()
        row.save(update_fields=["current_version", "size", "content_type", "updated_at"])
        audit.record("disk.version_restored", actor=user, object_type="disk.file", object_id=row.pk,
                     after={"version_number": new.number, "from_version": number}, ip=ip)
        return new


def _stored_paths(ids) -> list:
    return [core_files.attachment_path(row) for row in StoredFile.objects.filter(pk__in=list(ids))]


def remove_stored(ids) -> None:
    """Удаляет строки и файлы после фиксации транзакции."""
    if not ids:
        return
    rows = list(StoredFile.objects.filter(pk__in=list(ids)))
    paths = [core_files.attachment_path(row) for row in rows]
    StoredFile.objects.filter(pk__in=[row.pk for row in rows]).delete()
    core_files.remove_paths(paths)


def _prune(file: DiskFile, limit: int) -> list:
    active = list(file.versions.filter(state=DiskVersion.State.ACTIVE).order_by("-number"))
    if len(active) <= limit:
        return []
    keep = {file.current_version_id}
    remove = []
    for version in reversed(active):
        if len(active) - len(remove) <= limit:
            break
        if version.pk in keep:
            continue
        remove.append(version)
    rows = list(StoredFile.objects.filter(pk__in=[v.stored_file_id for v in remove]))
    paths = [core_files.attachment_path(row) for row in rows]
    for version in remove:
        version.delete()
    StoredFile.objects.filter(pk__in=[row.pk for row in rows]).delete()
    return paths


def activate(stored: StoredFile) -> list:
    """Итог антивируса «чисто»: включить ожидающую версию в файл."""
    from ..models import DiskSettings

    with transaction.atomic():
        version = (DiskVersion.objects.select_for_update().select_related("file", "file__disk")
                   .filter(stored_file=stored, state=DiskVersion.State.PENDING).first())
        if version is None:
            return []
        version.state = DiskVersion.State.ACTIVE
        version.save(update_fields=["state"])
        row = DiskFile.objects.select_for_update().get(pk=version.file_id)
        row.current_version = version
        row.size = version.size
        row.content_type = stored.content_type
        row.updated_at = timezone.now()
        row.save(update_fields=["current_version", "size", "content_type", "updated_at"])
        limit = DiskSettings.objects.values_list("version_limit", flat=True).first() or 50
        return _prune(row, limit)


def clean(stored: StoredFile) -> list:
    """Обработчик точки `file_purposes`: перенести файл и активировать версию."""
    leftovers = uploads.move(stored, StoredFile.Status.CLEAN)
    return leftovers + activate(stored)


def found(stored: StoredFile, signature: str = "") -> list:
    """Обработчик точки `file_purposes`: карантин версии."""
    leftovers = uploads.move(stored, StoredFile.Status.QUARANTINE, signature)
    quarantine(stored)
    return leftovers


def quarantine(stored: StoredFile) -> None:
    with transaction.atomic():
        version = (DiskVersion.objects.select_for_update()
                   .filter(stored_file=stored, state=DiskVersion.State.PENDING).first())
        if version is not None:
            version.state = DiskVersion.State.QUARANTINED
            version.save(update_fields=["state"])


def still_waiting(stored: StoredFile) -> bool:
    return DiskVersion.objects.filter(stored_file=stored, state=DiskVersion.State.PENDING).exists()