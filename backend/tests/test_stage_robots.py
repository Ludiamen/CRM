"""Робот стадии задачи: модели, запуск и журнал (PLAN-039, T-39001/T-39006)."""
import pytest
from django.db import IntegrityError, transaction

from tests import support
from tests.support_automation import make_action, make_rule
from tests.support_stage_robots import make_robot, make_robot_action, make_robot_run

pytestmark = pytest.mark.django_db


def test_stage_choices_match_task_statuses():
    from apps.automation.models import StageRobot
    from apps.tasks.models import Task

    assert set(StageRobot.Stage.values) == set(Task.Status.values)


def test_stage_robot_defaults_and_author():
    robot = make_robot()
    assert robot.subject_type == "task"
    assert robot.scope == "global"
    assert robot.enabled is False
    assert robot.priority == 100
    assert robot.author_id


def test_stage_robot_priority_range_is_enforced():
    from apps.automation.models import StageRobot

    author = support.make_employee()
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            StageRobot.objects.create(name="Ноль", author=author, stage="waiting", priority=0)


def test_stage_robot_action_delay_limit_is_enforced():
    from apps.automation.models import StageRobotAction

    robot = make_robot()
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            StageRobotAction.objects.create(robot=robot, order=1, kind="comment", delay_seconds=2_592_001)


def test_stage_robot_run_event_is_unique():
    robot = make_robot()
    make_robot_run(robot, event_id="task-status:7")
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            make_robot_run(robot, event_id="task-status:7")


def test_stage_robot_action_order_is_unique():
    from apps.automation.models import StageRobotAction

    robot = make_robot()
    make_robot_action(robot, 1, "comment", {"text": "раз"})
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            StageRobotAction.objects.create(robot=robot, order=1, kind="comment", params={"text": "два"})


def test_rule_validation_rejects_more_than_twenty_actions():
    from apps.automation.services import validation

    rule = make_rule()
    for order in range(1, 22):
        make_action(rule, order, "comment", {"text": f"шаг {order}"})
    with pytest.raises(validation.RuleError) as error:
        validation.validate_rule(rule)
    assert error.value.code == "actions_limit"


def test_rule_action_formset_limits_twenty():
    from apps.automation.forms import RuleActionFormSet

    assert RuleActionFormSet.max_num == 20
    assert RuleActionFormSet.validate_max is True