"""Задания автоматизации: отложенные действия и очистка журнала (PLAN-039)."""
import logging

from apps.automation.services import tick

logger = logging.getLogger(__name__)


def automation_tick() -> int:
    return tick.run_due()


def tasks_automation_tick() -> int:
    """Пороги задач через зарегистрированные субъекты; `tasks` автоматизация не импортирует."""
    from apps.automation.extensions import subjects

    return sum(subject.threshold_tick() for subject in subjects().values() if subject.threshold_tick is not None)


def automation_retention(now=None) -> int:
    """Удалить запуски и действия правил и роботов старше трёх лет (FR-809, решение 15)."""
    from datetime import timedelta

    from django.utils import timezone

    from .models import RuleRun, StageRobotRun

    moment = now or timezone.now()
    cutoff = moment - timedelta(days=365 * 3)
    removed = 0
    for model in (RuleRun, StageRobotRun):
        while True:
            ids = list(model.objects.filter(created_at__lt=cutoff).values_list("pk", flat=True)[:1000])
            if not ids:
                break
            removed += model.objects.filter(pk__in=ids).delete()[0]
    logger.info("automation_retention: удалено строк %s", removed)
    return removed
