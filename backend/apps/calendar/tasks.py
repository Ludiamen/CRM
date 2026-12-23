"""Задания календаря (PLAN-041, T-41014)."""
from django.db.models import F

from .models import ExternalCalendar
from .services import external, public_links


def external_calendars_tick() -> int:
    """Синхронизировать включённые внешние календари и подчистить заявки/почту."""
    public_links._purge(None)
    count = 0
    rotations = ExternalCalendar.objects.filter(enabled=True).order_by(
        F("last_sync_at").asc(nulls_first=True), "pk")[:20]
    for row in list(rotations):
        count += external.sync(row)
    return count
