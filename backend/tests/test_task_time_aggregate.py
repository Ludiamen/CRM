"""Агрегаты учёта времени (T-19011, FR-964…FR-967)."""
from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.core.widgets import moscow_today
from apps.tasks.services import list as list_service
from apps.tasks.services import time_entries as te
from tests import support
from tests.support_tasks import add_member, make_task, staff_user

pytestmark = pytest.mark.django_db
TODAY = moscow_today()


def _manual(actor, task, minutes, note=""):
    return te.add_manual(actor, task.pk, work_date=TODAY, minutes=minutes, note=note)


def test_summary_math_and_zero_plan():
    owner = staff_user()
    task = make_task(author=owner, assignee=owner)
    te.set_plan(owner, task, minutes=120)
    _manual(owner, task, 30)
    _manual(owner, task, 50)
    task.refresh_from_db()
    data = te.summary(owner, task)
    assert (data["planned"], data["minutes"], data["remaining"], data["overrun"]) == (120, 80, 40, 0)

    te.set_plan(owner, task, minutes=0)
    task.refresh_from_db()
    data = te.summary(owner, task)
    assert (data["planned"], data["minutes"], data["remaining"], data["overrun"]) == (0, 80, None, 0)


def test_running_interval_excluded():
    owner = staff_user()
    task = make_task(author=owner, assignee=owner)
    _manual(owner, task, 45)
    te.start_timer(owner, task.pk, expected_version=0, expected_token=None)
    assert te.summary(owner, task)["minutes"] == 45


def test_hidden_entries_excluded():
    owner = staff_user()
    task = make_task(author=owner, assignee=owner)
    te.set_plan(owner, task, minutes=10)
    _manual(owner, task, 60)
    te.set_tracking(owner, task, enabled=False)
    task.refresh_from_db()
    data = te.summary(owner, task)
    assert data["hidden"] is True and data["minutes"] == 0
    assert data["planned"] is None and data["remaining"] is None and data["overrun"] == 0
    assert not data["entries"].exists()


def test_entries_of_lost_access_authors_still_counted():
    author = staff_user()
    member = staff_user()
    task = make_task(author=author, assignee=author)
    add_member(task, member, role="coexecutor")
    _manual(member, task, 25)
    support.model("tasks.TaskMember").objects.filter(task=task, user=member).delete()
    assert te.summary(author, task)["minutes"] == 25


def test_sum_with_several_members_not_doubled():
    owner = staff_user()
    task = make_task(author=owner, assignee=owner)
    for _ in range(3):
        add_member(task, staff_user(), role="coexecutor")
    _manual(owner, task, 60)
    assert te.summary(owner, task)["minutes"] == 60
    page = list_service.rows(owner)
    row = next(item for item in page["rows"] if item.pk == task.pk)
    assert row.time_minutes == 60


def test_parent_excludes_subtasks():
    owner = staff_user()
    parent = make_task(author=owner, assignee=owner)
    child = make_task(author=owner, assignee=owner, parent=parent)
    _manual(owner, child, 90)
    assert te.summary(owner, parent)["minutes"] == 0
    assert te.summary(owner, child)["minutes"] == 90


def test_list_overrun_no_n_plus_one():
    owner = staff_user()
    first = make_task(author=owner, assignee=owner)
    te.set_plan(owner, first, minutes=10)
    _manual(owner, first, 30)
    with CaptureQueriesContext(connection) as one:
        page = list_service.rows(owner)
    row = next(item for item in page["rows"] if item.pk == first.pk)
    assert row.time_minutes == 30 and row.time_overrun is True

    for _ in range(4):
        task = make_task(author=owner, assignee=owner)
        te.set_plan(owner, task, minutes=100)
        _manual(owner, task, 10)
    with CaptureQueriesContext(connection) as many:
        page = list_service.rows(owner)
    assert len(page["rows"]) >= 5
    assert len(many) == len(one)


def test_list_hidden_time_not_marked_overrun():
    owner = staff_user()
    task = make_task(author=owner, assignee=owner)
    te.set_plan(owner, task, minutes=10)
    _manual(owner, task, 60)
    te.set_tracking(owner, task, enabled=False)
    page = list_service.rows(owner)
    row = next(item for item in page["rows"] if item.pk == task.pk)
    assert row.time_minutes == 0 and row.time_overrun is False
