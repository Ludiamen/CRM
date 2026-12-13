"""Выполнение действий правила и робота (PLAN-013 T-13030…T-13036; PLAN-039 T-39008).

Обработчики, схемы и защита от цикла общие; различаются только модель строки
журнала и владелец действий (`Rule` или `StageRobot`).
"""
import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from ...models import RuleActionRun, RuleRun

logger = logging.getLogger(__name__)


class ActionSkip(Exception):
    """Действие пропущено: причина для журнала."""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


def _handlers():
    from . import assign, comment, notify, status, task

    handlers = {"notify": notify.run, "assign": assign.run, "create_task": task.run,
                "change_status": status.run, "comment": comment.run}
    from ... import extensions

    for descriptor in extensions.actions().values():
        if descriptor.handler is not None:
            handlers[descriptor.code] = descriptor.handler
    return handlers


def run_rule(run: RuleRun, rule, obj, subject) -> None:
    """Создать строки действий правила и выполнить немедленные."""
    run_actions(run, rule, RuleActionRun, obj, subject)


def run_actions(run, owner, action_run_model, obj, subject) -> None:
    """Создать строки действий владельца; отложенные ждут `tick`."""
    handlers = _handlers()
    now = timezone.now()
    for action in owner.actions.all():
        due = now + timedelta(seconds=action.delay_seconds) if action.delay_seconds else None
        row = action_run_model.objects.create(
            run=run, action=action, order=action.order, kind=action.kind,
            status=action_run_model.Status.PENDING if due else action_run_model.Status.RUNNING, due_at=due)
        if due:
            continue
        _execute(row, action.kind, action.params or {}, obj, subject, owner, handlers)


def execute(row, subject, obj, owner=None) -> None:
    """Выполнить отложенное действие из `tick`; `owner` — правило или робот."""
    _execute(row, row.kind, (row.action.params if row.action else {}) or {}, obj, subject, owner, _handlers())


def _execute(row, kind: str, params: dict, obj, subject, owner, handlers: dict) -> None:
    from .. import chain

    if not chain.can_action():
        _finish(row, row.Status.SKIPPED, "предел 20 действий")
        return
    chain.count_action()
    row.status = row.Status.RUNNING
    row.started_at = timezone.now()
    row.save(update_fields=["status", "started_at"])
    handler = handlers.get(kind)
    if handler is None:
        _finish(row, row.Status.SKIPPED, "действие недоступно")
        return
    try:
        with transaction.atomic():
            handler(row, params, obj, subject, owner)
    except ActionSkip as exc:
        _finish(row, row.Status.SKIPPED, exc.reason)
    except Exception:
        logger.exception("Ошибка действия %s запуска %s", kind, row.run_id)
        _finish(row, row.Status.FAILED, "ошибка выполнения")
    else:
        _finish(row, row.Status.DONE, "")


def _finish(row, status: str, reason: str) -> None:
    row.status = status
    row.reason = reason[:255]
    row.finished_at = timezone.now()
    row.save(update_fields=["status", "reason", "finished_at"])