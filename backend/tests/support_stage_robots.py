"""Синтетические роботы стадии для тестов среза 039."""
from tests import support


def make_robot(author=None, **fields):
    from apps.automation.models import Rule, StageRobot

    values = {
        "name": fields.pop("name", "Робот стадии"),
        "subject_type": fields.pop("subject_type", StageRobot.Subject.TASK),
        "scope": fields.pop("scope", Rule.Scope.GLOBAL),
        "author": author or support.make_employee(),
        "stage": fields.pop("stage", StageRobot.Stage.WAITING),
        "priority": fields.pop("priority", 100),
        "enabled": fields.pop("enabled", False),
    }
    values.update(fields)
    return StageRobot.objects.create(**values)


def make_robot_action(robot, order, kind, params=None, delay_seconds=0):
    from apps.automation.models import StageRobotAction

    return StageRobotAction.objects.create(robot=robot, order=order, kind=kind, params=params or {},
                                           delay_seconds=delay_seconds)


def make_robot_run(robot, subject_type="task", subject_id=1, event="task_status_changed",
                   event_id="task-status:1", **fields):
    from apps.automation.models import StageRobotRun

    values = {"robot": robot, "subject_type": subject_type, "subject_id": subject_id, "event": event,
              "event_id": event_id}
    values.update(fields)
    return StageRobotRun.objects.create(**values)
