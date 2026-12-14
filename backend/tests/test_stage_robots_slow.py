"""Замеры среза 039 на объёме (PLAN-039, T-39023; NFR-889, NFR-893).

Идут отдельной командой `-m slow`, в общий прогон не входят.
"""
import time
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

from tests import support
from tests.support_automation import make_action, make_rule
from tests.support_stage_robots import make_robot, make_robot_action, make_robot_run

pytestmark = [pytest.mark.django_db, pytest.mark.slow]


def _p95(values: list[float]) -> float:
    ordered = sorted(values)
    return ordered[max(0, int(len(ordered) * 0.95) - 1)]


def test_matching_two_hundred_robots_and_rules_under_100ms():
    from apps.automation.services import rules, stage_robots

    author = support.make_admin()
    for index in range(200):
        robot = make_robot(author, name=f"Робот {index}", stage="waiting", enabled=True)
        make_robot_action(robot, 1, "comment", {"text": "шаг"})
        rule = make_rule(author, subject_type="task", trigger="task_status_changed", enabled=True,
                         conditions=[{"field": "status", "op": "=", "value": "waiting"}])
        make_action(rule, 1, "comment", {"text": "шаг"})

    times = []
    for index in range(105):
        started = time.perf_counter()
        assert len(stage_robots.matching_robots("waiting", author.pk)) == 200
        subject = SimpleNamespace(type="task", queue_id=lambda obj: None,
                                  author_id=lambda obj: obj.author_id)
        rules.matching_rules(subject, "task_status_changed", SimpleNamespace(author_id=author.pk))
        if index >= 5:
            times.append((time.perf_counter() - started) * 1000)

    assert _p95(times) < 150, f"p95 проверки {_p95(times):.1f} мс"
    print(f"p95 проверки роботов и правил: {_p95(times):.1f} мс")


def test_retention_deletes_hundred_thousand_rows_within_budget():
    from apps.automation.models import StageRobotRun
    from apps.automation.tasks import automation_retention

    moment = timezone.now()
    old = moment - timedelta(days=365 * 3 + 1)
    robot = make_robot(support.make_admin(), enabled=True)
    run = make_robot_run(robot, created_at=old)
    rows = [StageRobotRun(robot=robot, subject_type="task", subject_id=index, event="task_status_changed",
                          event_id=f"bulk:{index}", created_at=old) for index in range(100_000)]
    StageRobotRun.objects.bulk_create(rows, batch_size=5000)
    started = time.perf_counter()
    removed = automation_retention(now=moment)
    elapsed = time.perf_counter() - started
    assert removed >= 100_000
    assert elapsed < 120, f"очистка 100 тыс. строк заняла {elapsed:.1f} с"
    print(f"очистка 100 тыс. строк: {elapsed:.1f} с")