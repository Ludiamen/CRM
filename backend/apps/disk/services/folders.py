"""Папки диска: создание, переименование, перемещение, корзина (SPEC-031)."""
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.services import audit

from ..models import Disk, DiskFile, DiskFolder, DiskVersion
from . import storages
from .storages import DiskError


def clean_name(value) -> str:
    name = (value or "").strip()
    if not name:
        raise DiskError("name_required", "Укажите название.", "name")
    if len(name) > 200:
        raise DiskError("name_long", "Название длиннее 200 знаков.", "name")
    return name


def clean_description(value) -> str:
    text = (value or "").strip()
    if len(text) > 2000:
        raise DiskError("description_long", "Описание длиннее 2000 знаков.", "description")
    return text


def hidden(folder: DiskFolder | None) -> bool:
    """Папка скрыта корзиной сама или любым предком."""
    seen = 0
    while folder is not None and seen < 200:
        if folder.deleted_at is not None:
            return True
        folder = folder.parent
        seen += 1
    return False


def folder_or_none(user, folder_id) -> DiskFolder | None:
    folder = DiskFolder.objects.select_related("disk", "disk__group", "parent").filter(pk=folder_id).first()
    if folder is None or hidden(folder) or not storages.can_read(user, folder.disk):
        return None
    return folder


def breadcrumbs(folder: DiskFolder | None) -> list:
    chain = []
    seen = 0
    while folder is not None and seen < 200:
        chain.append(folder)
        folder = folder.parent
        seen += 1
    return list(reversed(chain))


def _check_parent(disk: Disk, parent: DiskFolder | None, user) -> None:
    if parent is not None:
        if parent.disk_id != disk.pk or hidden(parent):
            raise DiskError("parent_not_found", "Папка не найдена.", "parent")


@transaction.atomic
def create(user, disk: Disk, parent: DiskFolder | None, *, name, description="", ip=None) -> DiskFolder:
    if not storages.can_write(user, disk):
        raise DiskError("forbidden", "Нет права записи в это хранилище.")
    _check_parent(disk, parent, user)
    name = clean_name(name)
    description = clean_description(description)
    try:
        folder = DiskFolder.objects.create(disk=disk, parent=parent, name=name, description=description,
                                           created_by=user)
    except IntegrityError:
        raise DiskError("name_taken", "Папка с таким названием уже есть.", "name") from None
    audit.record("disk.folder_created", actor=user, object_type="disk.folder", object_id=folder.pk,
                 after={"disk_kind": disk.kind}, ip=ip)
    return folder


@transaction.atomic
def rename(user, folder: DiskFolder, *, name, description=None, ip=None) -> DiskFolder:
    folder = DiskFolder.objects.select_for_update().select_related("disk").get(pk=folder.pk)
    if not storages.can_manage_item(user, folder.disk, folder.created_by_id):
        raise DiskError("forbidden", "Нет права изменить папку.")
    name = clean_name(name)
    if description is not None:
        folder.description = clean_description(description)
    folder.name = name
    folder.updated_at = timezone.now()
    try:
        folder.save(update_fields=["name", "description", "updated_at"])
    except IntegrityError:
        raise DiskError("name_taken", "Папка с таким названием уже есть.", "name") from None
    audit.record("disk.folder_renamed", actor=user, object_type="disk.folder", object_id=folder.pk, ip=ip)
    return folder


def _descendant_ids(folder: DiskFolder) -> set[int]:
    ids = {folder.pk}
    frontier = [folder.pk]
    seen = 0
    while frontier and seen < 10000:
        rows = list(DiskFolder.objects.filter(parent_id__in=frontier).values_list("pk", "parent_id"))
        frontier = [pk for pk, _ in rows if pk not in ids]
        ids.update(frontier)
        seen += len(rows)
        if not frontier:
            break
    return ids


@transaction.atomic
def move(user, folder: DiskFolder, parent: DiskFolder | None, *, ip=None) -> DiskFolder:
    folder = DiskFolder.objects.select_for_update().select_related("disk").get(pk=folder.pk)
    if hidden(folder) or not storages.can_write(user, folder.disk):
        raise DiskError("forbidden", "Нет права переместить папку.")
    if parent is not None:
        if parent.disk_id != folder.disk_id or hidden(parent):
            raise DiskError("parent_not_found", "Папка не найдена.", "parent")
        if parent.pk in _descendant_ids(folder):
            raise DiskError("cycle", "Нельзя переместить папку внутрь себя.", "parent")
    folder.parent = parent
    folder.updated_at = timezone.now()
    try:
        folder.save(update_fields=["parent", "updated_at"])
    except IntegrityError:
        raise DiskError("name_taken", "Папка с таким названием уже есть.", "parent") from None
    audit.record("disk.folder_moved", actor=user, object_type="disk.folder", object_id=folder.pk, ip=ip)
    return folder


@transaction.atomic
def trash(user, folder: DiskFolder, *, ip=None) -> DiskFolder:
    folder = DiskFolder.objects.select_for_update().select_related("disk").get(pk=folder.pk)
    if hidden(folder) or not storages.can_manage_item(user, folder.disk, folder.created_by_id):
        raise DiskError("forbidden", "Нет права удалить папку.")
    folder.deleted_at = timezone.now()
    folder.updated_at = folder.deleted_at
    folder.save(update_fields=["deleted_at", "updated_at"])
    audit.record("disk.folder_deleted", actor=user, object_type="disk.folder", object_id=folder.pk, ip=ip)
    return folder


@transaction.atomic
def restore(user, folder: DiskFolder, *, ip=None) -> DiskFolder:
    folder = DiskFolder.objects.select_for_update().select_related("disk").get(pk=folder.pk)
    if folder.deleted_at is None or not storages.can_write(user, folder.disk):
        raise DiskError("forbidden", "Папку нельзя восстановить.")
    if folder.parent_id and hidden(folder.parent):
        folder.parent = None
    folder.deleted_at = None
    folder.updated_at = timezone.now()
    folder.save(update_fields=["parent", "deleted_at", "updated_at"])
    audit.record("disk.folder_restored", actor=user, object_type="disk.folder", object_id=folder.pk, ip=ip)
    return folder


def _stored_ids(folder: DiskFolder) -> set:
    files = DiskFile.objects.filter(folder_id__in=_descendant_ids(folder)).values_list("pk", flat=True)
    return set(DiskVersion.objects.filter(file_id__in=list(files)).values_list("stored_file_id", flat=True))


@transaction.atomic
def destroy(user, folder: DiskFolder, *, ip=None) -> set:
    folder = DiskFolder.objects.select_for_update().select_related("disk").get(pk=folder.pk)
    if folder.deleted_at is None or not storages.can_write(user, folder.disk):
        raise DiskError("forbidden", "Удалить навсегда можно только из корзины.")
    stored_ids = _stored_ids(folder)
    audit.record("disk.folder_destroyed", actor=user, object_type="disk.folder", object_id=folder.pk, ip=ip)
    folder.delete()
    return stored_ids


def empty_trash(user, disk: Disk, *, ip=None) -> set:
    if not storages.can_write(user, disk):
        raise DiskError("forbidden", "Нет права очистить корзину.")
    roots = list(DiskFolder.objects.select_for_update().filter(disk=disk, deleted_at__isnull=False))
    stored = set()
    with transaction.atomic():
        for folder in roots:
            stored |= _stored_ids(folder)
            DiskFolder.objects.filter(pk__in=_descendant_ids(folder)).delete()
        stored_files = list(DiskFile.objects.filter(disk=disk, deleted_at__isnull=False))
        for row in stored_files:
            stored |= set(row.versions.values_list("stored_file_id", flat=True))
            row.delete()
    audit.record("disk.trash_emptied", actor=user, object_type="disk", object_id=disk.pk, ip=ip)
    return stored