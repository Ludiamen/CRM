"""Публичные ссылки диска (SPEC-031, FR-1157, NFR-838).

Токен идёт во фрагменте адреса и приходит только телом POST; сервер хранит
SHA-256 и зашифрованную копию, а после обмена — короткую анонимную сессию.
"""
from datetime import timedelta

from django.conf import settings
from django.db.models import F
from django.utils import timezone

from apps.core.services import audit, crypto

from ..models import Disk, DiskFile, DiskFolder, DiskSettings, ExternalLink
from . import folders as folder_service, storages
from .storages import DiskError

SESSION_KEY = "disk_link"
SESSION_SECONDS = 3600


def _target_alive(link: ExternalLink) -> bool:
    if link.revoked_at is not None:
        return False
    if link.disk is not None and link.disk.kind == Disk.Kind.COLLAB:
        return False
    if link.file_id:
        row = DiskFile.objects.select_related("folder", "disk").filter(pk=link.file_id).first()
        return bool(row and row.deleted_at is None and not folder_service.hidden(row.folder))
    row = DiskFolder.objects.select_related("parent", "disk").filter(pk=link.folder_id).first()
    return bool(row and not folder_service.hidden(row))


def enabled() -> bool:
    row = DiskSettings.objects.first()
    return bool(row and row.public_links_enabled)


def create(user, disk: Disk, *, file=None, folder=None, ip=None) -> tuple[ExternalLink, str]:
    if disk.kind == Disk.Kind.COLLAB:
        raise DiskError("links_forbidden", "Публичные ссылки для диска коллабы недоступны.")
    if not enabled():
        raise DiskError("links_disabled", "Публичные ссылки выключены.")
    target = file or folder
    if target is None:
        raise DiskError("target_required", "Выберите файл или папку.")
    if (file is not None and file.disk_id != disk.pk) or (folder is not None and folder.disk_id != disk.pk):
        raise DiskError("target_not_found", "Объект не найден.")
    if not storages.can_write(user, disk):
        raise DiskError("forbidden", "Нет права создать ссылку.")
    if file is not None and (file.deleted_at is not None or folder_service.hidden(file.folder)):
        raise DiskError("target_not_found", "Объект не найден.")
    if folder is not None and folder_service.hidden(folder):
        raise DiskError("target_not_found", "Объект не найден.")
    token = crypto.new_link_code()
    link = ExternalLink.objects.create(disk=disk, file=file, folder=folder,
                                       token_hash=crypto.link_token_hash(token),
                                       code_encrypted=crypto.encrypt(token), created_by=user)
    audit.record("disk.link_created", actor=user, object_type="disk.link", object_id=link.pk,
                 after={"disk_kind": disk.kind, "has_file": bool(file), "has_folder": bool(folder)}, ip=ip)
    return link, token


def url_for(token: str) -> str:
    return f"{settings.PORTAL_URL}/d/#{token}"


def token_for_display(link: ExternalLink) -> str:
    value = crypto.decrypt(link.code_encrypted)
    return value.decode() if isinstance(value, bytes) else value


def revoke(user, link: ExternalLink, *, ip=None) -> ExternalLink:
    if link.revoked_at is not None:
        return link
    if not (link.created_by_id == user.pk or storages.can_manage(user, link.disk)):
        raise DiskError("forbidden", "Нет права отозвать ссылку.")
    link.revoked_at = timezone.now()
    link.save(update_fields=["revoked_at"])
    audit.record("disk.link_revoked", actor=user, object_type="disk.link", object_id=link.pk, ip=ip)
    return link


def _by_token(token: str) -> ExternalLink | None:
    if not token:
        return None
    return ExternalLink.objects.filter(token_hash=crypto.link_token_hash(token)).first()


def open_token(token: str, request) -> ExternalLink | None:
    link = _by_token(token)
    if link is None or not enabled() or not _target_alive(link):
        return None
    request.session[SESSION_KEY] = {"id": link.pk, "until": (timezone.now() + timedelta(seconds=SESSION_SECONDS)).isoformat()}
    request.session.set_expiry(SESSION_SECONDS)
    return link


def current(request) -> ExternalLink | None:
    value = request.session.get(SESSION_KEY) or {}
    if not value.get("id"):
        return None
    try:
        until = timezone.datetime.fromisoformat(value.get("until"))
    except (TypeError, ValueError):
        return None
    if timezone.is_naive(until):
        until = timezone.make_aware(until)
    if until <= timezone.now():
        return None
    link = ExternalLink.objects.select_related("file", "folder", "disk").filter(pk=value["id"]).first()
    if link is None or not enabled() or not _target_alive(link):
        return None
    return link


def folder_files(folder: DiskFolder) -> list:
    """Файлы папки для публичной страницы (без вложенных папок)."""
    return list(DiskFile.objects.filter(folder=folder, deleted_at__isnull=True,
                                        current_version__isnull=False).order_by("name"))


def can_download(link: ExternalLink, file: DiskFile) -> bool:
    if file.deleted_at is not None:
        return False
    if link.file_id:
        return link.file_id == file.pk
    return file.folder_id == link.folder_id


def count_download(link: ExternalLink) -> None:
    ExternalLink.objects.filter(pk=link.pk).update(downloads=F("downloads") + 1)