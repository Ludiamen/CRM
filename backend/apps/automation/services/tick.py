"""Отложенные действия правил и роботов: очередь и минутное задание (PLAN-039 T-39009)."""
import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from ..extensions import subjects
from ..models import RuleActionRun, RuleRun, StageRobotActionRun, StageRobotRun
from . import actions, chain

logger = logging.getLogger(__name__)
STALE = timedelta(minutes=10)


def pending_count(*, rule=None, robot=None) -> int:
    queryset = RuleActionRun.objects.filter(status=RuleActionRun.Status.PENDING)
    robots = StageRobotActionRun.objects.filter(status=StageRobotActionRun.Status.PENDING)
    if rule is not None:
        queryset = queryset.filter(run__rule=rule)
        robots = robots.none()
    elif robot is not None:
        robots = robots.filter(run__robot=robot)
        queryset = queryset.none()
    return queryset.count() + robots.count()


def cancel_rule(rule) -> int:
    return RuleActionRun.objects.filter(run__rule=rule, status=RuleActionRun.Status.PENDING).update(
        status=RuleActionRun.Status.SKIPPED, reason="правило выключено", finished_at=timezone.now())


def cancel_robot(robot) -> int:
    return StageRobotActionRun.objects.filter(run__robot=robot,
                                             status=StageRobotActionRun.Status.PENDING).update(
        status=StageRobotActionRun.Status.SKIPPED, reason="робот выключен", finished_at=timezone.now())


def run_due(now=None) -> int:
    """Выполнить созревшие отложенные действия правил и роботов."""
    now = now or timezone.now()
    done = 0
    for model, owner_field, disabled_reason in (
        (RuleActionRun, "rule", "правило выключено"),
        (StageRobotActionRun, "robot", "робот выключен"),
    ):
        rows = model.objects.filter(status=model.Status.PENDING, due_at__lte=now).order_by("due_at", "pk")[:50]
        for row in rows:
            with transaction.atomic():
                claimed = model.objects.select_for_update(skip_locked=True).filter(
                    pk=row.pk, status=model.Status.PENDING).first()
                if claimed is None:
                    continue
                claimed.status = model.Status.RUNNING
                claimed.started_at = now
                claimed.save(update_fields=["status", "started_at"])
            run = claimed.run
            owner = getattr(run, owner_field)
            subject = subjects().get(run.subject_type)
            obj = subject.load(run.subject_id) if subject is not None else None
            if subject is None or obj is None:
                _finish(claimed, model.Status.SKIPPED, "субъект недоступен")
            elif owner.enabled is False:
                _finish(claimed, model.Status.SKIPPED, disabled_reason)
            else:
                token = chain.start(run.subject_type, run.subject_id,
                                    root_run_id=run.root_run_id or run.chain_id)
                try:
                    actions.execute(claimed, subject, obj, owner)
                finally:
                    chain.reset(token)
            done += 1
    _stale(now)
    return done


def _stale(now) -> None:
    edge = now - STALE
    for model in (RuleActionRun, StageRobotActionRun):
        model.objects.filter(status=model.Status.RUNNING, started_at__lt=edge).update(
            status=model.Status.FAILED, reason="зависло", finished_at=now)
    for model in (RuleRun, StageRobotRun):
        model.objects.filter(status=model.Status.RUNNING, created_at__lt=edge).update(
            status=model.Status.FAILED, reason="зависло", finished_at=now)


def _finish(row, status: str, reason: str) -> None:
    row.status = status
    row.reason = reason
    row.finished_at = timezone.now()
    row.save(update_fields=["status", "reason", "finished_at"])