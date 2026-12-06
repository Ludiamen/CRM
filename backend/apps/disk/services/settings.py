"""Настройки диска: данные, границы и журнал (SPEC-031, FR-1159)."""
from django.utils import timezone

from apps.core.services import audit

from ..models import DiskSettings
from .storages import DiskError


def get() -> DiskSettings:
    row, _ = DiskSettings.objects.get_or_create()
    return row


def _int(value, low, high, field, title):
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise DiskError(f"{field}_invalid", f"«{title}» — целое число.", field) from None
    if number < low or number > high:
        raise DiskError(f"{field}_range", f"«{title}» — от {low} до {high}.", field)
    return number


def update(actor, *, public_links_enabled, version_limit, trash_days, ip=None) -> DiskSettings:
    row = get()
    row.public_links_enabled = bool(public_links_enabled)
    row.version_limit = _int(version_limit, 1, 1000, "version_limit", "Предел истории")
    row.trash_days = _int(trash_days, 1, 365, "trash_days", "Срок корзины")
    row.updated_at = timezone.now()
    row.save(update_fields=["public_links_enabled", "version_limit", "trash_days", "updated_at"])
    audit.record("disk.settings_changed", actor=actor, object_type="disk", object_id=row.pk,
                 after={"public_links": row.public_links_enabled, "version_limit": row.version_limit,
                        "trash_days": row.trash_days}, ip=ip)
    return row