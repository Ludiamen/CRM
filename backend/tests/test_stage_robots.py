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

def test_stage_migration_is_additive_only():
    """T-39002/FR-1262: миграция 0002 только добавляет таблицы, индексы и ограничения."""
    from django.db.migrations.loader import MigrationLoader

    loader = MigrationLoader(None, ignore_no_migrations=True)
    migration = loader.disk_migrations[("automation", "0002_stage_robots")]
    kinds = {operation.__class__.__name__ for operation in migration.operations}
    assert kinds <= {"CreateModel", "AddIndex", "AddConstraint"}


def test_rule_action_formset_rejects_twenty_one_forms():
    """FR-1267: форма не принимает больше 20 действий."""
    from apps.automation.forms import RuleActionFormSet

    data = {"actions-TOTAL_FORMS": "21", "actions-INITIAL_FORMS": "0",
            "actions-MIN_NUM_FORMS": "0", "actions-MAX_NUM_FORMS": "20"}
    for index in range(21):
        data[f"actions-{index}-order"] = str(index + 1)
        data[f"actions-{index}-kind"] = "comment"
        data[f"actions-{index}-params_text"] = '{"text": "шаг"}'
        data[f"actions-{index}-delay_seconds"] = "0"
    formset = RuleActionFormSet(data)
    assert formset.is_valid() is False
