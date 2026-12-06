"""Список опросов (SPEC-029, FR-1126, NFR-824)."""
from django.db.models import Case, Count, IntegerField, Value, When

from apps.core.widgets import moscow_today
from apps.polls.models import Poll


def rows() -> list[Poll]:
    """Опросы: активные выше завершённых, внутри новые выше; одним запросом со числом вопросов."""
    today = moscow_today()
    return list(Poll.objects.annotate(
        question_count=Count("questions"),
        ended=Case(When(ends_at__lt=today, then=Value(1)), default=Value(0), output_field=IntegerField()),
    ).order_by("ended", "-created_at", "-pk"))