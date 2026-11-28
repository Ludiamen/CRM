"""Занятость и пересечения встреч (PLAN-016, T-16010; этап 4 расширяет до планировщика)."""
from django.utils import timezone

from ..models import EventParticipant

BUSY = (EventParticipant.Status.PENDING, EventParticipant.Status.ACCEPTED, EventParticipant.Status.MAYBE,
        EventParticipant.Status.ORGANIZER)


def conflicts(actor, user_ids, start_at, end_at) -> list[int]:
    """Кого из сотрудников уже занимает встреча в интервале `[start_at, end_at)`; без названий."""
    wanted = [int(pk) for pk in user_ids or ()]
    if not wanted or start_at is None or end_at is None or end_at <= start_at:
        return []
    rows = (EventParticipant.objects.filter(user_id__in=wanted, status__in=BUSY,
                                           event__state="active", event__end_at__gt=start_at,
                                           event__start_at__lt=end_at)
            .values_list("user_id", flat=True).distinct())
    return sorted(set(rows))
