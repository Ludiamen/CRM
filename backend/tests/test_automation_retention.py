"""Очистка журнала автоматизации через три года (PLAN-039, T-39018; FR-1260)."""
from datetime import timedelta

import pytest
from django.utils import timezone

from tests import support
from tests.support_automation import make_action, make_rule, make_run
from tests.support_stage_robots import make_robot, make_robot_action, make_robot_run

pytestmark = pytest.mark.django_db


def _old(moment):
    return moment - timedelta(days=365 * 3, hours=1)


def test_retention_removes_old_runs_and_actions_for_both_engines():
    from apps.automation.models import RuleActionRun, StageRobotActionRun
    from apps.automation.tasks import automation_retention

    moment = timezone.now()
    old = _old(moment)
    author = support.make_admin()
    rule = make_rule(author, enabled=True)
    action = make_action(rule, 1, "comment", {"text": "старое"})
    old_run = make_run(rule, created_at=old)
    RuleActionRun.objects.create(run=old_run, action=action, order=1, kind="comment", status="done")
    fresh_run = make_run(rule, event_id="created:2", created_at=moment)

    robot = make_robot(author, enabled=True)
    robot_action = make_robot_action(robot, 1, "comment", {"text": "старое"})
    old_robot_run = make_robot_run(robot, created_at=old)
    StageRobotActionRun.objects.create(run=old_robot_run, action=robot_action, order=1, kind="comment",
                                       status="done")
    fresh_robot_run = make_robot_run(robot, event_id="task-status:2", created_at=moment)

    removed = automation_retention(now=moment)
    assert removed == 4
    assert not RuleActionRun.objects.filter(run=old_run).exists()
    assert not StageRobotActionRun.objects.filter(run=old_robot_run).exists()
    assert not type(old_run).objects.filter(pk=old_run.pk).exists()
    assert not type(old_robot_run).objects.filter(pk=old_robot_run.pk).exists()
    assert type(fresh_run).objects.filter(pk=fresh_run.pk).exists()
    assert type(fresh_robot_run).objects.filter(pk=fresh_robot_run.pk).exists()
    assert type(rule).objects.filter(pk=rule.pk).exists()
    assert type(robot).objects.filter(pk=robot.pk).exists()
    assert automation_retention(now=moment) == 0


def test_retention_keeps_audit_events():
    from apps.automation.tasks import automation_retention
    from apps.core.models import AuditEvent

    moment = timezone.now()
    author = support.make_admin()
    rule = make_rule(author)
    make_run(rule, created_at=_old(moment))
    event = AuditEvent.objects.create(action="automation.rule_created", object_type="automation.rule",
                                      object_id=str(rule.pk), at=_old(moment))
    automation_retention(now=moment)
    assert AuditEvent.objects.filter(pk=event.pk).exists()
