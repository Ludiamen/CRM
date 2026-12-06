"""Ночная очистка корзины диска (SPEC-031, FR-1156)."""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from ..models import DiskFile, DiskFolder, DiskVersion
from . import settings as disk_settings
from .folders import _descendant_ids
from .files import remove_stored


def purge(now=None) -> int:
    """Удаляет корзину старше настройки; возвращает число удалённых объектов."""
    moment = now or timezone.now()
    days = disk_settings.get().trash_days
    cutoff = moment - timedelta(days=days)
    stored = set()
    count = 0
    with transaction.atomic():
        roots = list(DiskFolder.objects.filter(deleted_at__lt=cutoff))
        for root in roots:
            ids = _descendant_ids(root)
            files = list(DiskFile.objects.filter(folder_id__in=ids))
            stored |= set(DiskVersion.objects.filter(file_id__in=[row.pk for row in files])
                          .values_list("stored_file_id", flat=True))
            count += DiskFolder.objects.filter(pk__in=ids).count()
            DiskFolder.objects.filter(pk__in=ids).delete()
        files = list(DiskFile.objects.filter(deleted_at__lt=cutoff))
        for row in files:
            stored |= set(row.versions.values_list("stored_file_id", flat=True))
        if files:
            DiskFile.objects.filter(pk__in=[row.pk for row in files]).delete()
            count += len(files)
    remove_stored(stored)
    return count