"""Срез 019: хранение учёта времени (FR-960/961/964, NFR-763)."""
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from django.db import IntegrityError, transaction

from tests import support
from tests.support_tasks import make_task, staff_user

pytestmark = pytest.mark.django_db


def _entry(**fields):
    return support.model("tasks.TimeEntry")(**fields)


def _timer(task, user, **fields):
    return _entry(task=task, user=user, source="timer", work_date=date(2026, 12, 1),
                  started_at=datetime(2026, 12, 1, 9, tzinfo=timezone.utc), token=uuid.uuid4(),
                  **fields)


def test_active_timer_index_name_and_predicate():
    constraints = {item.name: item for item in support.model("tasks.TimeEntry")._meta.constraints}
    assert "tasks_time_active_user_uniq" in constraints
    index = constraints["tasks_time_active_user_uniq"]
    assert tuple(index.fields) == ("user",)
    sql = str(index.condition)
    assert "ended_at__isnull" in sql and "source" in sql and "timer" in sql
    assert len("tasks_time_active_user_uniq") <= 30


def test_existing_tasks_get_plan_null_and_tracking_on():
    task = make_task()
    task.refresh_from_db()
    assert task.planned_minutes is None
    assert task.tracking_enabled is True


def test_row_shape_by_source():
    task = make_task()
    owner = task.author
    manual_ok = _entry(task=task, user=owner, source="manual", work_date=date(2026, 12, 1), minutes=30,
                       ended_at=datetime(2026, 12, 1, 10, tzinfo=timezone.utc))
    manual_ok.save()
    for bad in (
        dict(source="manual", work_date=date(2026, 12, 1), minutes=None,
             ended_at=datetime(2026, 12, 1, 10, tzinfo=timezone.utc)),
        dict(source="manual", work_date=date(2026, 12, 1), minutes=30),
        dict(source="timer", work_date=date(2026, 12, 1), minutes=None,
             started_at=None, ended_at=None, token=uuid.uuid4()),
    ):
        with pytest.raises(IntegrityError), transaction.atomic():
            _entry(task=task, user=owner, **bad).save()
    _timer(task, owner).save()


def test_partial_unique_one_active_timer():
    task = make_task()
    owner = staff_user()
    _timer(task, owner).save()
    with pytest.raises(IntegrityError), transaction.atomic():
        _timer(task, owner).save()


def test_note_and_plan_bounds():
    task = make_task()
    with pytest.raises(IntegrityError), transaction.atomic():
        support.model("tasks.Task").objects.filter(pk=task.pk).update(planned_minutes=60001)
    with pytest.raises(IntegrityError), transaction.atomic():
        _entry(task=task, user=task.author, source="manual", work_date=date(2026, 12, 1), minutes=1441,
               ended_at=datetime(2026, 12, 1, 10, tzinfo=timezone.utc)).save()


def test_timer_over_1440_minutes_allowed():
    task = make_task()
    owner = staff_user()
    entry = _timer(task, owner)
    entry.ended_at = entry.started_at + timedelta(minutes=1500)
    entry.minutes = 1500
    entry.save()


def test_task_purge_and_stand_remove_entries():
    from apps.tasks.services import retention

    task = make_task(deleted_at=datetime.now(timezone.utc) - timedelta(days=365 * 10))
    owner = staff_user()
    entry = _timer(task, owner)
    entry.ended_at = entry.started_at + timedelta(minutes=5)
    entry.minutes = 5
    entry.save()
    slot_model = support.model("tasks.TimerSlot")
    slot = slot_model.objects.create(user=owner, version=1)
    request_model = support.model("tasks.TimeClosureRequest")
    request_model.objects.create(timer_id=entry.pk, token=entry.token, user=owner,
                                 revoked_at=datetime.now(timezone.utc))

    assert retention.purge()["tasks"] >= 1

    assert not support.model("tasks.TimeEntry").objects.filter(task_id=task.pk).exists()
    assert not request_model.objects.filter(timer_id=entry.pk).exists()
    slot.refresh_from_db()
    assert slot.version == 1
    assert slot.active_entry_id is None
