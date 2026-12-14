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
    assert kinds <= {"CreateModel", "AddField", "AddIndex", "AddConstraint"}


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
    assert formset.non_form_errors()


def _task_with_robot(stage="waiting", *, action_kind="comment", params=None, enabled=True, scope="global",
                     author=None):
    from tests import support_tasks

    author = author or support.make_admin()
    task = support_tasks.make_task(author=author, assignee=author)
    robot = make_robot(author, stage=stage, enabled=enabled, scope=scope)
    make_robot_action(robot, 1, action_kind, params or {"text": "робот сработал"})
    return author, task, robot


def test_robot_runs_only_on_entering_its_stage(django_capture_on_commit_callbacks):
    from apps.automation.models import StageRobotRun
    from apps.tasks.models import TaskComment
    from apps.tasks.services import tasks

    author, task, robot = _task_with_robot()
    with django_capture_on_commit_callbacks(execute=True):
        tasks.change_status(author, task, "in_progress")
    assert StageRobotRun.objects.filter(robot=robot).count() == 0
    with django_capture_on_commit_callbacks(execute=True):
        tasks.change_status(author, task, "waiting")
    assert StageRobotRun.objects.filter(robot=robot, status="done", subject_id=task.pk).count() == 1
    assert TaskComment.objects.filter(task=task, text="робот сработал").exists()


def test_disabled_robot_does_not_run(django_capture_on_commit_callbacks):
    from apps.automation.models import StageRobotRun
    from apps.tasks.services import tasks

    author, task, robot = _task_with_robot(enabled=False)
    with django_capture_on_commit_callbacks(execute=True):
        tasks.change_status(author, task, "waiting")
    assert StageRobotRun.objects.filter(robot=robot).count() == 0


def test_duplicate_event_creates_one_run():
    from apps.automation.models import StageRobotRun
    from apps.automation.services import dispatch

    _, task, robot = _task_with_robot()
    data = {"after": "waiting", "before": "new"}
    assert dispatch.dispatch("task", task.pk, "task_status_changed", "task-status:42", data) == 0
    dispatch.dispatch("task", task.pk, "task_status_changed", "task-status:42", data)
    assert StageRobotRun.objects.filter(robot=robot, event_id="task-status:42").count() == 1


def test_robot_runs_before_rule_on_same_event(django_capture_on_commit_callbacks):
    from apps.automation.models import StageRobotRun
    from apps.tasks.models import TaskComment
    from apps.tasks.services import tasks
    from tests.support_automation import make_action, make_rule

    author, task, robot = _task_with_robot(params={"text": "робот"})
    rule = make_rule(author, subject_type="task", trigger="task_status_changed", enabled=True, priority=1,
                     conditions=[{"field": "status", "op": "=", "value": "waiting"}])
    make_action(rule, 1, "comment", {"text": "правило"})
    with django_capture_on_commit_callbacks(execute=True):
        tasks.change_status(author, task, "waiting")
    assert StageRobotRun.objects.filter(robot=robot, status="done").exists()
    texts = list(TaskComment.objects.filter(task=task).order_by("pk").values_list("text", flat=True))
    assert texts == ["робот", "правило"]


def test_delayed_robot_action_runs_and_is_cancelled_on_disable():
    from datetime import timedelta

    from django.utils import timezone

    from apps.automation.models import StageRobotActionRun
    from apps.automation.services import dispatch, tick

    _, task, robot = _task_with_robot(params={"text": "позже"})
    robot.actions.all().update(delay_seconds=3600)
    data = {"after": "waiting", "before": "new"}
    dispatch.dispatch("task", task.pk, "task_status_changed", "task-status:50", data)
    row = StageRobotActionRun.objects.get(run__robot=robot)
    assert row.status == "pending"
    assert tick.run_due(now=timezone.now() + timedelta(hours=2)) == 1
    row.refresh_from_db()
    assert row.status == "done"

    _, task2, robot2 = _task_with_robot(params={"text": "отмена"})
    robot2.actions.all().update(delay_seconds=3600)
    dispatch.dispatch("task", task2.pk, "task_status_changed", "task-status:51", {"after": "waiting"})
    tick.cancel_robot(robot2)
    assert StageRobotActionRun.objects.get(run__robot=robot2).status == "skipped"


def test_robot_notification_has_no_task_text():
    from apps.automation.services import dispatch
    from apps.notify.models import Notification

    _, task, robot = _task_with_robot(action_kind="notify",
                                      params={"recipients": ["author"], "text": "Задача {number} вошла в стадию"})
    task.title = "Секретное название"
    task.description = "Секретное описание"
    task.save(update_fields=["title", "description"])
    from apps.tasks.models import TaskComment

    TaskComment.objects.create(task=task, author=robot.author, text="Секретный комментарий")
    dispatch.dispatch("task", task.pk, "task_status_changed", "task-status:60", {"after": "waiting"})
    notice = Notification.objects.get(kind="automation.rule_notice")
    assert "Секретное" not in notice.text
    assert "Секретный" not in notice.text


def test_robot_and_rule_share_twenty_action_budget():
    """FR-1257/1267: робот и правило в одной цепочке вместе не больше 20 действий."""
    from apps.automation.models import StageRobotActionRun
    from apps.automation.services import dispatch
    from tests.support_automation import make_action, make_rule

    author, task, robot = _task_with_robot()
    task.status = "waiting"
    task.save(update_fields=["status"])
    robot.actions.all().delete()
    for order in range(1, 13):
        make_robot_action(robot, order, "comment", {"text": f"робот {order}"})
    rule = make_rule(author, subject_type="task", trigger="task_status_changed", enabled=True, priority=1,
                     conditions=[{"field": "status", "op": "=", "value": "waiting"}])
    for order in range(1, 13):
        make_action(rule, order, "comment", {"text": f"правило {order}"})
    dispatch.dispatch("task", task.pk, "task_status_changed", "task-status:70", {"after": "waiting"})
    rows = StageRobotActionRun.objects.filter(run__robot=robot)
    rule_actions = rule.runs.get().actions
    assert rows.filter(status="done").count() + rule_actions.filter(status="done").count() == 20
    assert rule_actions.filter(status="skipped", reason="предел 20 действий").count() == 4


def test_task_creation_and_field_change_do_not_run_robot(django_capture_on_commit_callbacks):
    from apps.automation.models import StageRobotRun
    from apps.tasks.services import tasks
    from tests import support_tasks

    author, _, robot = _task_with_robot()
    with django_capture_on_commit_callbacks(execute=True):
        task = support_tasks.make_task(author=author, assignee=author)
        tasks.update(author, task, title="Новое название")
    assert StageRobotRun.objects.filter(robot=robot).count() == 0


def test_task_author_scope_limits_robot_to_own_tasks(django_capture_on_commit_callbacks):
    from apps.automation.models import StageRobotRun
    from apps.tasks.services import tasks
    from tests import support_tasks

    author = support.make_admin()
    other = support.make_employee()
    task = support_tasks.make_task(author=author, assignee=author)
    foreign = make_robot(other, stage="waiting", enabled=True, scope="task_author")
    make_robot_action(foreign, 1, "comment", {"text": "чужой"})
    with django_capture_on_commit_callbacks(execute=True):
        tasks.change_status(author, task, "waiting")
    assert StageRobotRun.objects.filter(robot=foreign).count() == 0


def test_robot_action_error_does_not_stop_next_action():
    from apps.automation.models import StageRobotActionRun
    from apps.automation.services import dispatch
    from apps.tasks.models import TaskComment

    _, task, robot = _task_with_robot()
    robot.actions.all().delete()
    make_robot_action(robot, 1, "assign", {"mode": "employee", "employee": 999999})
    make_robot_action(robot, 2, "comment", {"text": "после ошибки"})
    dispatch.dispatch("task", task.pk, "task_status_changed", "task-status:80", {"after": "waiting"})
    rows = StageRobotActionRun.objects.filter(run__robot=robot).order_by("order")
    assert [row.status for row in rows] == ["skipped", "done"]
    assert TaskComment.objects.filter(task=task, text="после ошибки").exists()


def test_stale_robot_rows_are_failed():
    from datetime import timedelta

    from django.utils import timezone

    from apps.automation.models import StageRobotActionRun
    from apps.automation.services import tick
    from tests.support_stage_robots import make_robot_run

    robot = make_robot()
    edge = timezone.now() - timedelta(minutes=20)
    run = make_robot_run(robot, created_at=edge)
    row = StageRobotActionRun.objects.create(run=run, order=1, kind="comment", status="running",
                                             started_at=edge)
    tick.run_due()
    row.refresh_from_db()
    run.refresh_from_db()
    assert row.status == "failed"
    assert run.status == "failed"


def test_dispatch_stops_at_depth_limit_for_robot_and_rule():
    """FR-1257: общая глубина 3 — на глубине 4 не запускаются ни робот, ни правило."""
    from apps.automation.models import StageRobotRun
    from apps.automation.services import chain, dispatch
    from tests.support_automation import make_action, make_rule

    author, task, robot = _task_with_robot()
    task.status = "waiting"
    task.save(update_fields=["status"])
    rule = make_rule(author, subject_type="task", trigger="task_status_changed", enabled=True, priority=1,
                     conditions=[{"field": "status", "op": "=", "value": "waiting"}])
    make_action(rule, 1, "comment", {"text": "не должно"})
    token = chain.start("task", task.pk)
    try:
        with chain.child("rule", 1):
            with chain.child("rule", 2):
                with chain.child("rule", 3):
                    assert chain.depth() == 4
                    dispatch.dispatch("task", task.pk, "task_status_changed", "task-status:90",
                                      {"after": "waiting"})
    finally:
        chain.reset(token)
    assert StageRobotRun.objects.filter(robot=robot).count() == 0
    assert rule.runs.count() == 0


def test_atomic_requests_stays_disabled_for_chain_context():
    """Защита цепочки опирается на on_commit при выходе атомика внутри child()."""
    from django.conf import settings

    assert settings.DATABASES["default"].get("ATOMIC_REQUESTS", False) is False


def test_task_author_scope_runs_on_own_task(django_capture_on_commit_callbacks):
    from apps.automation.models import StageRobotRun
    from apps.tasks.services import tasks
    from tests import support_tasks

    author = support.make_employee()
    task = support_tasks.make_task(author=author, assignee=author)
    own = make_robot(author, stage="waiting", enabled=True, scope="task_author")
    make_robot_action(own, 1, "comment", {"text": "свой"})
    with django_capture_on_commit_callbacks(execute=True):
        tasks.change_status(author, task, "waiting")
    assert StageRobotRun.objects.filter(robot=own, status="done").count() == 1
