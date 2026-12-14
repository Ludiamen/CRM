"""Запуск роботов стадии по переходу задачи (PLAN-039, T-39007; SPEC-039, FR-1252…1258)."""
import logging
import uuid

from django.db import IntegrityError, transaction
from django.utils import timezone

from ..extensions import subjects
from ..models import StageRobot, StageRobotActionRun, StageRobotRun
from . import actions, chain

logger = logging.getLogger(__name__)
EVENT = "task_status_changed"


def matching_robots(after: str, author_id: int | None):
    """Включённые роботы, чья стадия равна новому статусу и чья область доступна."""
    found = StageRobot.objects.filter(enabled=True, subject_type=StageRobot.Subject.TASK, stage=after)
    result = []
    for robot in found.select_related("author").prefetch_related("actions"):
        if robot.scope == StageRobot.Scope.TASK_AUTHOR and (author_id is None or robot.author_id != author_id):
            continue
        result.append(robot)
    return sorted(result, key=lambda robot: (robot.priority, robot.pk))


def on_event(subject_type: str, subject_id: int, event: str, event_id: str, data: dict | None = None) -> int:
    """Выполнить роботов, в стадию которых вошла задача; вернуть число запусков."""
    if subject_type != "task" or event != EVENT:
        return 0
    after = (data or {}).get("after")
    if not after:
        return 0
    subject = subjects().get("task")
    if subject is None:
        return 0
    obj = subject.load(subject_id)
    if obj is None:
        return 0
    author_id = subject.author_id(obj) if callable(subject.author_id) else None
    count = 0
    for robot in matching_robots(after, author_id):
        if not chain.can_run("robot", robot.pk):
            continue
        run = _claim(robot, subject_type, subject_id, event, event_id)
        if run is None:
            continue
        chain.mark("robot", robot.pk)
        try:
            with chain.child("robot", robot.pk), transaction.atomic():
                actions.run_actions(run, robot, StageRobotActionRun, obj, subject)
        except Exception:
            logger.exception("Ошибка робота стадии %s", robot.pk)
            _finish(run, StageRobotRun.Status.FAILED, "ошибка выполнения")
            continue
        _finish(run, StageRobotRun.Status.DONE, "")
        count += 1
    return count


def _claim(robot, subject_type, subject_id, event, event_id):
    current = chain.current()
    root = (current.root_run_id or current.id) if current is not None else None
    try:
        with transaction.atomic():
            return StageRobotRun.objects.create(
                robot=robot, subject_type=subject_type, subject_id=subject_id, event=event, event_id=event_id,
                chain_id=chain.chain_id() or uuid.uuid4(), root_run_id=root, depth=max(chain.depth(), 1))
    except IntegrityError:
        return None


def _finish(run, status: str, reason: str) -> None:
    run.status = status
    run.reason = reason[:255]
    run.finished_at = timezone.now()
    run.save(update_fields=["status", "reason", "finished_at"])



def on_user_dismissed(user_id=None, **kwargs) -> int:
    """Выключить роботов уволенного автора и отменить их отложенные действия."""
    if not user_id:
        return 0
    from . import journal, tick

    count = 0
    for robot in StageRobot.objects.filter(author_id=user_id, enabled=True):
        robot.enabled = False
        robot.save(update_fields=["enabled", "updated_at"])
        tick.cancel_robot(robot)
        journal.stage_robot_changed(robot, "automation.stage_robot_disabled")
        count += 1
    return count
