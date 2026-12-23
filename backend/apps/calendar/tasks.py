"""Задания календаря (PLAN-041, T-41014)."""
from .models import ExternalCalendar
from .services import external, public_links


def external_calendars_tick() -> int:
    """Синхронизировать включённые внешние календари и подчистить заявки/почту."""
    public_links._purge(None)
    count = 0
    for row in ExternalCalendar.objects.filter(enabled=True).order_by("pk")[:200]:
        count += external.sync(row)
    return count
