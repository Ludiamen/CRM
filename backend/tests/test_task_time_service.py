"""Срез 019: сервис учёта времени (T-19004…19008)."""
from datetime import date, datetime, timedelta, timezone as dt_timezone
import uuid
from types import SimpleNamespace

import pytest

from apps.tasks.services import tasks as task_service
from apps.tasks.services import time_entries as te
from apps.tasks.services import templates
from apps.tasks.services.errors import TasksError
from tests import support
from apps.core.widgets import moscow_today
from tests.support_tasks import add_member, make_task, staff_user

pytestmark = pytest.mark.django_db
TODAY = moscow_today()
START = datetime(TODAY.year, TODAY.month, TODAY.day, 9, 0, tzinfo=dt_timezone.utc)


def freeze(monkeypatch, moment):
    monkeypatch.setattr(te, "timezone", SimpleNamespace(now=lambda: moment))




def boot(monkeypatch, moment=START):
    freeze(monkeypatch, moment)
    task = make_task()
    return task, task.author


def test_fresh_tasks_use_checked_under_lock():
    task = make_task()
    actor = staff_user()
    add_member(task, actor, role="observer")
    actor.roles.clear()
    with pytest.raises(TasksError) as error:
        te.start_timer(actor, task.pk, expected_version=0, expected_token=None)
    assert error.value.code == "tasks_forbidden"
    assert not support.model("tasks.TimeEntry").objects.exists()


def test_start_requires_matching_token(monkeypatch):
    task, owner = boot(monkeypatch)
    first = te.start_timer(owner, task.pk, expected_version=0, expected_token=None)
    again = te.start_timer(owner, task.pk, expected_version=1, expected_token=first.token)
    assert again.pk == first.pk
    with pytest.raises(TasksError) as error:
        te.start_timer(owner, task.pk, expected_version=1, expected_token=uuid.uuid4())
    assert error.value.code == "timer_conflict"


def test_stale_start_after_stop_conflicts_by_version(monkeypatch):
    task, owner = boot(monkeypatch)
    first = te.start_timer(owner, task.pk, expected_version=0, expected_token=None)
    te.stop_timer(owner, token=first.token, version=1)
    with pytest.raises(TasksError):
        te.start_timer(owner, task.pk, expected_version=1, expected_token=None)


def test_switch_closes_with_actual_minutes(monkeypatch):
    # Московская полночь: 23:58 МСК = 20:58 UTC, 00:07 МСК = 21:07 UTC следующего дня.
    first_task, owner = boot(monkeypatch, datetime(2026, 12, 1, 20, 58, tzinfo=dt_timezone.utc))
    second_task = make_task(author=owner, assignee=owner)
    first = te.start_timer(owner, first_task.pk, expected_version=0, expected_token=None)
    freeze(monkeypatch, datetime(2026, 12, 1, 21, 7, tzinfo=dt_timezone.utc))
    second = te.switch_timer(owner, from_token=first.token, expected_version=1, task_id=second_task.pk)
    first.refresh_from_db()
    assert first.minutes == 9
    assert first.work_date == date(2026, 12, 1)
    assert second.ended_at is None


def test_short_timer_creates_nothing(monkeypatch):
    task, owner = boot(monkeypatch)
    entry = te.start_timer(owner, task.pk, expected_version=0, expected_token=None)
    freeze(monkeypatch, START + timedelta(seconds=20))
    assert te.stop_timer(owner, token=entry.token, version=1) is None
    assert not support.model("tasks.TimeEntry").objects.filter(pk=entry.pk).exists()


def test_short_timer_stop_repeat_is_noop(monkeypatch):
    task, owner = boot(monkeypatch)
    entry = te.start_timer(owner, task.pk, expected_version=0, expected_token=None)
    freeze(monkeypatch, START + timedelta(seconds=20))
    assert te.stop_timer(owner, token=entry.token, version=1) is None
    assert te.stop_timer(owner, token=entry.token, version=99) is None


def test_repeat_start_noop(monkeypatch):
    task, owner = boot(monkeypatch)
    first = te.start_timer(owner, task.pk, expected_version=0, expected_token=None)
    same = te.start_timer(owner, task.pk, expected_version=1, expected_token=first.token)
    assert same.pk == first.pk
    assert support.model("core.AuditEvent").objects.filter(action="tasks.time_started").count() == 1


def test_stop_requires_token_and_is_idempotent(monkeypatch):
    task, owner = boot(monkeypatch)
    entry = te.start_timer(owner, task.pk, expected_version=0, expected_token=None)
    freeze(monkeypatch, START + timedelta(minutes=30))
    closed = te.stop_timer(owner, token=entry.token, version=1)
    assert closed.minutes == 30
    assert te.stop_timer(owner, token=entry.token, version=1) is None
    assert support.model("core.AuditEvent").objects.filter(action="tasks.time_stopped").count() == 1


def test_stale_stop_with_new_timer_conflicts(monkeypatch):
    task, owner = boot(monkeypatch)
    first = te.start_timer(owner, task.pk, expected_version=0, expected_token=None)
    freeze(monkeypatch, START + timedelta(minutes=10))
    te.stop_timer(owner, token=first.token, version=1)
    second = te.start_timer(owner, task.pk, expected_version=2, expected_token=None)
    with pytest.raises(TasksError):
        te.stop_timer(owner, token=first.token, version=1)
    assert support.model("tasks.TimeEntry").objects.get(pk=second.pk).ended_at is None


def test_manual_limits_and_midnight(monkeypatch):
    task, owner = boot(monkeypatch)
    entry = te.add_manual(owner, task.pk, work_date=TODAY, minutes=60)
    assert entry.work_date == TODAY
    with pytest.raises(TasksError):
        te.add_manual(owner, task.pk, work_date=TODAY + timedelta(days=1), minutes=10)
    for minutes in (0, 1441):
        with pytest.raises(TasksError):
            te.add_manual(owner, task.pk, work_date=TODAY, minutes=minutes)


def test_edit_delete_window_days_7_and_8(monkeypatch):
    task, owner = boot(monkeypatch)
    today = TODAY
    ok = te.add_manual(owner, task.pk, work_date=today - timedelta(days=6), minutes=10)
    te.update_entry(owner, ok.pk, minutes=20)
    te.delete_entry(owner, ok.pk)
    old = te.add_manual(owner, task.pk, work_date=today - timedelta(days=7), minutes=10)
    with pytest.raises(TasksError):
        te.update_entry(owner, old.pk, minutes=20)
    with pytest.raises(TasksError):
        te.delete_entry(owner, old.pk)


def test_edit_delete_hidden_entries_404(monkeypatch):
    task, owner = boot(monkeypatch)
    entry = te.add_manual(owner, task.pk, work_date=TODAY, minutes=10)
    te.set_tracking(owner, task, enabled=False)
    with pytest.raises(TasksError):
        te.update_entry(owner, entry.pk, minutes=20)


def test_foreign_entry_and_manager_cannot_edit(monkeypatch):
    task, owner = boot(monkeypatch)
    entry = te.add_manual(owner, task.pk, work_date=TODAY, minutes=10)
    outsider = staff_user()
    with pytest.raises(TasksError):
        te.update_entry(outsider, entry.pk, minutes=20)


def test_done_closes_all_task_timers(monkeypatch):
    task, owner = boot(monkeypatch)
    second = staff_user()
    add_member(task, second, role="coexecutor")
    one = te.start_timer(owner, task.pk, expected_version=0, expected_token=None)
    two = te.start_timer(second, task.pk, expected_version=0, expected_token=None)
    freeze(monkeypatch, START + timedelta(minutes=15))
    task_service.change_status(owner, task, "done")
    assert support.model("tasks.TimeEntry").objects.filter(task=task, ended_at__isnull=True).count() == 0
    assert support.model("tasks.TimeEntry").objects.get(pk=one.pk).minutes == 15
    assert support.model("tasks.TimeEntry").objects.get(pk=two.pk).minutes == 15


def test_soft_delete_closes_all_task_timers(monkeypatch):
    task, owner = boot(monkeypatch)
    entry = te.start_timer(owner, task.pk, expected_version=0, expected_token=None)
    freeze(monkeypatch, START + timedelta(minutes=5))
    task_service.soft_delete(owner, task)
    entry.refresh_from_db()
    assert entry.ended_at is not None and entry.minutes == 5


def test_member_removal_closes_even_if_still_visible(monkeypatch):
    task, owner = boot(monkeypatch)
    member = staff_user()
    add_member(task, member, role="coexecutor")
    entry = te.start_timer(member, task.pk, expected_version=0, expected_token=None)
    freeze(monkeypatch, START + timedelta(minutes=4))
    task_service.update(owner, task, members=[])
    entry.refresh_from_db()
    assert entry.ended_at is not None and entry.minutes == 4


def test_assignee_change_closes_lost_access(monkeypatch):
    author = staff_user()
    old = staff_user()
    task = make_task(author=author, assignee=old)
    freeze(monkeypatch, START)
    entry = te.start_timer(old, task.pk, expected_version=0, expected_token=None)
    freeze(monkeypatch, START + timedelta(minutes=3))
    task_service.update(author, task, assignee=author)
    entry.refresh_from_db()
    assert entry.ended_at is not None


def test_board_and_automation_paths_close_timers(monkeypatch):
    task, owner = boot(monkeypatch)
    entry = te.start_timer(owner, task.pk, expected_version=0, expected_token=None)
    freeze(monkeypatch, START + timedelta(minutes=2))
    task_service.change_status(owner, task, "done")
    entry.refresh_from_db()
    assert entry.ended_at is not None


def test_plan_and_toggle_audit(monkeypatch):
    task, owner = boot(monkeypatch)
    te.set_plan(owner, task, minutes=120)
    te.set_tracking(owner, task, enabled=False)
    rows = support.model("core.AuditEvent").objects.filter(object_id=str(task.pk)).order_by("pk")
    plan = rows.get(action="tasks.time_plan_changed")
    assert plan.before == {"minutes": None} and plan.after == {"minutes": 120}
    toggle = rows.get(action="tasks.time_tracking_changed")
    assert toggle.before == {"enabled": True} and toggle.after == {"enabled": False}


def test_audit_shape_no_note(monkeypatch):
    task, owner = boot(monkeypatch)
    entry = te.add_manual(owner, task.pk, work_date=TODAY, minutes=10, note="секретный текст")
    te.update_entry(owner, entry.pk, minutes=20, note="новый текст")
    event = support.model("core.AuditEvent").objects.get(action="tasks.time_changed")
    assert event.before == {"minutes": 10, "source": "manual"}
    assert event.after == {"minutes": 20, "source": "manual"}
    assert "текст" not in str(event.before) + str(event.after)


def test_toggle_off_closes_and_hides_in_one_transaction(monkeypatch):
    task, owner = boot(monkeypatch)
    entry = te.start_timer(owner, task.pk, expected_version=0, expected_token=None)
    freeze(monkeypatch, START + timedelta(minutes=7))
    te.set_tracking(owner, task, enabled=False)
    entry.refresh_from_db()
    task.refresh_from_db()
    assert entry.minutes == 7
    data = te.summary(owner, task)
    assert data["hidden"] is True and data["minutes"] == 0


def test_toggle_off_stops_task_timers_only(monkeypatch):
    task, owner = boot(monkeypatch)
    other_task = make_task(author=owner, assignee=owner)
    task_entry = te.start_timer(owner, task.pk, expected_version=0, expected_token=None)
    freeze(monkeypatch, START + timedelta(minutes=2))
    te.te = te
    te.stop_timer(owner, token=task_entry.token, version=1)
    other = te.start_timer(owner, other_task.pk, expected_version=2, expected_token=None)
    freeze(monkeypatch, START + timedelta(minutes=5))
    te.set_tracking(owner, task, enabled=False)
    other.refresh_from_db()
    assert other.ended_at is None


def _member_timer(monkeypatch, moment=START):
    freeze(monkeypatch, moment)
    author = staff_user()
    member = staff_user()
    task = make_task(author=author, assignee=author)
    add_member(task, member, role="coexecutor")
    entry = te.start_timer(member, task.pk, expected_version=0, expected_token=None)
    support.model("tasks.TaskMember").objects.filter(task=task, user=member).delete()
    return task, member, entry


def test_revocation_records_only_actual_loss(monkeypatch):
    task, owner = boot(monkeypatch)
    te.start_timer(owner, task.pk, expected_version=0, expected_token=None)
    te.record_revocation([owner.pk])
    assert not support.model("tasks.TimeClosureRequest").objects.exists()
    _, member, entry = _member_timer(monkeypatch)
    te.record_revocation([member.pk])
    request = support.model("tasks.TimeClosureRequest").objects.get()
    assert request.timer_id == entry.pk and request.token == entry.token


def test_revocation_serializes_with_start_and_stop(monkeypatch):
    _, member, entry = _member_timer(monkeypatch)
    te.record_revocation([member.pk], revoked_at=START + timedelta(minutes=3))
    freeze(monkeypatch, START + timedelta(minutes=11))
    closed = te.stop_timer(member, token=entry.token, version=1)
    assert closed.minutes == 3
    assert not support.model("tasks.TimeClosureRequest").objects.exists()


def test_stop_after_revocation_clamps_to_revoked_at(monkeypatch):
    _, member, entry = _member_timer(monkeypatch)
    te.record_revocation([member.pk], revoked_at=START + timedelta(minutes=3))
    freeze(monkeypatch, START + timedelta(minutes=30))
    closed = te.stop_timer(member, token=entry.token, version=1)
    assert closed.minutes == 3


def test_mass_revocation_covers_users_without_slot(monkeypatch):
    task, owner = boot(monkeypatch)
    support.model("tasks.TimerSlot").objects.filter(user=owner).delete()
    te.record_revocation(None)
    assert support.model("tasks.TimerSlot").objects.filter(user=owner).exists()
    assert not support.model("tasks.TimeClosureRequest").objects.exists()


def test_closure_job_closes_only_matching_token_and_is_idempotent(monkeypatch):
    _, member, entry = _member_timer(monkeypatch)
    revoked = START + timedelta(minutes=6)
    te.record_revocation([member.pk], revoked_at=revoked)
    assert te.run_closures(now=revoked) == 1
    entry.refresh_from_db()
    assert entry.minutes == 6
    assert te.run_closures(now=revoked) == 0


def test_closure_job_restored_access_does_not_skip(monkeypatch):
    task, member, entry = _member_timer(monkeypatch)
    revoked = START + timedelta(minutes=2)
    te.record_revocation([member.pk], revoked_at=revoked)
    add_member(task, member, role="coexecutor")  # доступ вернули после отзыва
    assert te.run_closures(now=revoked) == 1
    assert support.model("tasks.TimeEntry").objects.get(pk=entry.pk).minutes == 2


def test_revocation_survives_subscriber_failure(monkeypatch, django_capture_on_commit_callbacks):
    from apps.core import events
    from apps.core.services import permissions

    _, member, entry = _member_timer(monkeypatch)

    def broken(**kwargs):
        raise RuntimeError("подписчик упал")

    events.subscribe("access.changed", broken)
    try:
        with django_capture_on_commit_callbacks(execute=True):
            permissions.forget_users([member.pk])
    finally:
        events.unsubscribe("access.changed", broken)
    assert support.model("tasks.TimeClosureRequest").objects.filter(timer_id=entry.pk).exists()


def test_extension_point_creates_single_request(monkeypatch):
    from apps.core.services import access_events

    _, member, entry = _member_timer(monkeypatch)
    access_events.revocation([member.pk], at=START + timedelta(minutes=1))
    access_events.revocation([member.pk], at=START + timedelta(minutes=2))
    rows = support.model("tasks.TimeClosureRequest").objects.filter(timer_id=entry.pk)
    assert rows.count() == 1
    assert rows.get().revoked_at == START + timedelta(minutes=1)


def test_revocation_checks_explicit_task_holders(monkeypatch):
    freeze(monkeypatch, START)
    author = staff_user()
    assignee = staff_user()
    manager = staff_user()
    task = make_task(author=author, assignee=assignee)
    add_member(task, manager, role="observer")
    entry = te.start_timer(manager, task.pk, expected_version=0, expected_token=None)
    support.model("tasks.TaskMember").objects.filter(task=task, user=manager).delete()
    te.record_revocation([assignee.pk], task_ids=[task.pk])
    row = support.model("tasks.TimeClosureRequest").objects.get(timer_id=entry.pk)
    assert row.revoked_at == START


def test_lost_access_close_uses_revocation_cutoff(monkeypatch):
    _, member, entry = _member_timer(monkeypatch)
    te.record_revocation([member.pk], revoked_at=START + timedelta(minutes=4))
    freeze(monkeypatch, START + timedelta(minutes=40))
    te.close_lost_access(entry.task, [member.pk])
    entry.refresh_from_db()
    assert entry.minutes == 4


def test_member_exclusion_closes_timer_even_with_access(monkeypatch):
    freeze(monkeypatch, START)
    author = staff_user()
    assignee = staff_user()
    task = make_task(author=author, assignee=assignee)
    add_member(task, assignee, role="coexecutor")
    entry = te.start_timer(assignee, task.pk, expected_version=0, expected_token=None)
    task_service.update(author, task, members=[])
    assert not support.model("tasks.TimeEntry").objects.filter(pk=entry.pk).exists()
    assert not support.model("tasks.TimeClosureRequest").objects.exists()


def test_mass_revocation_creates_missing_slot(monkeypatch):
    task, owner = boot(monkeypatch)
    support.model("tasks.TimerSlot").objects.filter(user=owner).delete()
    te.record_revocation([owner.pk])
    assert support.model("tasks.TimerSlot").objects.filter(user=owner).exists()
