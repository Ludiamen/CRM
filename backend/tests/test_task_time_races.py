"""Гонки учёта времени (T-19010, NFR-763).

Модуль без `pytest.mark.django_db`: уборка строк теста идёт под владельцем схемы
(алиас `migrate`), а pytest-django запрещает его в общем маркере. Каждая пара
«жизненная операция ↔ старт/ввод» проверяется на двух соединениях: конкурент
обязан ждать блокировку до фиксации первой транзакции.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event
from time import sleep
from types import SimpleNamespace

import pytest
from django.db import connection, connections, transaction
from django.utils import timezone

from apps.tasks.services import tasks as task_service
from apps.tasks.services import time_entries as te
from apps.tasks.services.errors import TasksError
from tests import support
from tests.support_tasks import add_member, make_task, staff_user

NOW = timezone.now()


@pytest.fixture
def db(django_db_setup, django_db_blocker):
    """Доступ к реальным таблицам тестовой БД без маркера `django_db`."""
    with django_db_blocker.unblock():
        yield


def freeze(monkeypatch, moment):
    monkeypatch.setattr(te, "timezone", SimpleNamespace(now=lambda: moment))


def _audit(action):
    return support.model("core.AuditEvent").objects.filter(object_type="tasks.time_entry", action=action)


def _active(task):
    return support.model("tasks.TimeEntry").objects.filter(task=task, ended_at__isnull=True)


def _timer(actor, task):
    return te.start_timer(actor, task.pk, expected_version=0, expected_token=None)


def _fail_audit(monkeypatch, only=None):
    real = te.audit.record

    def broken(action, **kwargs):
        if only is None or action in only:
            raise RuntimeError("аудит недоступен")
        return real(action, **kwargs)

    monkeypatch.setattr(te.audit, "record", broken)


def _cleanup(users):
    with transaction.atomic(using="migrate"):
        ids = [user.pk for user in users]
        entries = support.model("tasks.TimeEntry")
        entries.objects.using("migrate").filter(task__author_id__in=ids).delete()
        entries.objects.using("migrate").filter(user_id__in=ids).delete()
        support.model("tasks.TimerSlot").objects.using("migrate").filter(user_id__in=ids).delete()
        support.model("tasks.TaskMember").objects.using("migrate").filter(
            task__author_id__in=ids).delete()
        support.model("tasks.Task").objects.using("migrate").filter(author_id__in=ids).delete()
        support.model("tasks.TimeClosureRequest").objects.using("migrate").filter(user_id__in=ids).delete()
        support.model("core.AuditEvent").objects.using("migrate").filter(actor_id__in=ids).delete()
        support.model("core.User").objects.using("migrate").filter(pk__in=ids).delete()


def _competing(call, entered, box):
    def work():
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '10s'")
            entered.set()
            box["value"] = call()
        except BaseException as exc:  # noqa: BLE001 — ошибку проверяет тест
            box["error"] = exc
        finally:
            connections.close_all()

    return work


def _during(blocker, competing, advance=None):
    """Первая операция в транзакции, затем конкурент; до фиксации он обязан ждать."""
    entered, box = Event(), {}
    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            value = blocker()
            if advance is not None:
                advance()
            pending = pool.submit(_competing(competing, entered, box))
            assert entered.wait(10)
            sleep(0.3)
            assert not pending.done(), "конкурент не ждал блокировку"
        pending.result(timeout=30)
    return value, box


# --- таймер и переключатель ---------------------------------------------------------------------

def test_two_starts_same_user_one_timer_one_conflict(db):
    owner = staff_user()
    task = make_task(author=owner, assignee=owner)
    try:
        _, box = _during(lambda: _timer(owner, task), lambda: _timer(owner, task))
        assert getattr(box["error"], "code", None) == "timer_conflict"
        assert _active(task).count() == 1
    finally:
        _cleanup([owner])


def test_starts_on_two_tasks_do_not_create_two_timers(db):
    owner = staff_user()
    first = make_task(author=owner, assignee=owner)
    second = make_task(author=owner, assignee=owner)
    try:
        _, box = _during(lambda: _timer(owner, first), lambda: _timer(owner, second))
        assert getattr(box["error"], "code", None) == "timer_conflict"
        assert _active(first).count() + _active(second).count() == 1
    finally:
        _cleanup([owner])


def test_stale_start_and_stop_after_switch_change_nothing(monkeypatch, db):
    freeze(monkeypatch, NOW)
    owner = staff_user()
    first = make_task(author=owner, assignee=owner)
    second = make_task(author=owner, assignee=owner)
    try:
        entry = _timer(owner, first)
        freeze(monkeypatch, NOW + timedelta(minutes=10))
        active = te.switch_timer(owner, from_token=entry.token, expected_version=1, task_id=second.pk)
        with pytest.raises(TasksError) as error:
            te.start_timer(owner, first.pk, expected_version=1, expected_token=entry.token)
        assert error.value.code == "timer_conflict"
        with pytest.raises(TasksError):
            te.stop_timer(owner, token=entry.token, version=1)
        assert _active(second).count() == 1
        assert support.model("tasks.TimeEntry").objects.filter(pk=active.pk).exists()
    finally:
        _cleanup([owner])


def test_stale_confirmation_after_switch_changes_nothing(monkeypatch, db):
    freeze(monkeypatch, NOW)
    owner = staff_user()
    first = make_task(author=owner, assignee=owner)
    second = make_task(author=owner, assignee=owner)
    try:
        entry = _timer(owner, first)
        freeze(monkeypatch, NOW + timedelta(minutes=4))
        active = te.switch_timer(owner, from_token=entry.token, expected_version=1, task_id=second.pk)
        with pytest.raises(TasksError):
            te.switch_timer(owner, from_token=entry.token, expected_version=1, task_id=first.pk)
        assert _active(second).count() == 1
        assert support.model("tasks.TimeEntry").objects.filter(pk=active.pk).exists()
    finally:
        _cleanup([owner])


def test_switch_rollback_keeps_previous_timer_and_no_events(monkeypatch, db):
    freeze(monkeypatch, NOW)
    owner = staff_user()
    first = make_task(author=owner, assignee=owner)
    second = make_task(author=owner, assignee=owner)
    try:
        entry = _timer(owner, first)
        freeze(monkeypatch, NOW + timedelta(minutes=10))
        slot_model = support.model("tasks.TimerSlot")
        before = slot_model.objects.get(user=owner)
        events = support.model("core.AuditEvent").objects.count()
        _fail_audit(monkeypatch, only={"tasks.time_started"})
        with pytest.raises(RuntimeError):
            te.switch_timer(owner, from_token=entry.token, expected_version=1, task_id=second.pk)
        entry.refresh_from_db()
        assert entry.ended_at is None and entry.minutes is None
        assert not support.model("tasks.TimeEntry").objects.filter(task=second).exists()
        slot = slot_model.objects.get(pk=before.pk)
        assert slot.active_entry_id == entry.pk and slot.version == before.version
        assert support.model("core.AuditEvent").objects.count() == events
    finally:
        _cleanup([owner])


def test_stop_vs_start_no_double_close(monkeypatch, db):
    freeze(monkeypatch, NOW)
    owner = staff_user()
    task = make_task(author=owner, assignee=owner)
    try:
        entry = _timer(owner, task)
        freeze(monkeypatch, NOW + timedelta(minutes=5))
        _, box = _during(
            lambda: te.start_timer(owner, task.pk, expected_version=1, expected_token=entry.token),
            lambda: te.stop_timer(owner, token=entry.token, version=1))
        assert "error" not in box
        assert box["value"].pk == entry.pk and box["value"].minutes == 5
        assert _active(task).count() == 0
        assert support.model("tasks.TimeEntry").objects.filter(task=task).count() == 1
        assert _audit("tasks.time_stopped").count() == 1
    finally:
        _cleanup([owner])


# --- жизненный цикл: две очередности ------------------------------------------------------------

@pytest.mark.parametrize("order", ["start_first", "done_first"])
def test_done_vs_start_both_orders(monkeypatch, db, order):
    freeze(monkeypatch, NOW)
    owner = staff_user()
    control = staff_user()
    task = make_task(author=owner, assignee=owner)
    foreign = make_task(author=control, assignee=control)
    try:
        control_entry = _timer(control, foreign)
        if order == "start_first":
            entry, box = _during(
                lambda: _timer(owner, task),
                lambda: task_service.change_status(owner, task, "done"),
                advance=lambda: freeze(monkeypatch, NOW + timedelta(minutes=7)))
            assert "error" not in box
            entry.refresh_from_db()
            assert entry.minutes == 7
            assert _active(task).count() == 0
            assert _audit("tasks.time_stopped").count() == 1
        else:
            _, box = _during(
                lambda: task_service.change_status(owner, task, "done"),
                lambda: _timer(owner, task))
            assert "error" not in box and box["value"].ended_at is None
            assert _active(task).count() == 1
        control_entry.refresh_from_db()
        assert control_entry.ended_at is None
    finally:
        _cleanup([owner, control])


@pytest.mark.parametrize("order", ["start_first", "delete_first"])
def test_delete_vs_start_both_orders(monkeypatch, db, order):
    freeze(monkeypatch, NOW)
    owner = staff_user()
    control = staff_user()
    task = make_task(author=owner, assignee=owner)
    foreign = make_task(author=control, assignee=control)
    try:
        control_entry = _timer(control, foreign)
        if order == "start_first":
            entry, box = _during(
                lambda: _timer(owner, task),
                lambda: task_service.soft_delete(owner, task),
                advance=lambda: freeze(monkeypatch, NOW + timedelta(minutes=3)))
            assert "error" not in box
            entry.refresh_from_db()
            assert entry.minutes == 3
            assert _active(task).count() == 0
            assert _audit("tasks.time_stopped").count() == 1
        else:
            _, box = _during(
                lambda: task_service.soft_delete(owner, task),
                lambda: _timer(owner, task))
            assert isinstance(box["error"], TasksError)
            assert not support.model("tasks.TimeEntry").objects.filter(task=task).exists()
            assert _audit("tasks.time_started").filter(actor_id=owner.pk).count() == 0
        control_entry.refresh_from_db()
        assert control_entry.ended_at is None
    finally:
        _cleanup([owner, control])


@pytest.mark.parametrize("order", ["start_first", "removal_first"])
def test_member_removal_vs_start_both_orders(monkeypatch, db, order):
    freeze(monkeypatch, NOW)
    author = staff_user()
    member = staff_user()
    witness = staff_user()
    task = make_task(author=author, assignee=author)
    add_member(task, member, role="coexecutor")
    add_member(task, witness, role="coexecutor")
    try:
        author_entry = _timer(author, task)
        witness_entry = _timer(witness, task)
        if order == "start_first":
            member_entry, box = _during(
                lambda: _timer(member, task),
                lambda: task_service.update(author, task, members=[witness]),
                advance=lambda: freeze(monkeypatch, NOW + timedelta(minutes=2)))
            assert "error" not in box
            member_entry.refresh_from_db()
            assert member_entry.minutes == 2
            assert _audit("tasks.time_stopped").count() == 1
        else:
            _, box = _during(
                lambda: task_service.update(author, task, members=[witness]),
                lambda: _timer(member, task))
            assert isinstance(box["error"], TasksError)
            assert not support.model("tasks.TimeEntry").objects.filter(user=member).exists()
        author_entry.refresh_from_db()
        witness_entry.refresh_from_db()
        assert author_entry.ended_at is None and witness_entry.ended_at is None
    finally:
        _cleanup([author, member, witness])


def test_toggle_off_vs_uncommitted_start(monkeypatch, db):
    """Контрольный таймер уже идёт; второй старт в транзакции, конкурент выключает учёт."""
    freeze(monkeypatch, NOW)
    author = staff_user()
    member = staff_user()
    control = staff_user()
    task = make_task(author=author, assignee=author)
    add_member(task, member, role="coexecutor")
    foreign = make_task(author=control, assignee=control)
    try:
        control_entry = _timer(control, foreign)
        author_entry = _timer(author, task)
        member_entry, box = _during(
            lambda: _timer(member, task),
            lambda: te.set_tracking(author, task, enabled=False),
            advance=lambda: freeze(monkeypatch, NOW + timedelta(minutes=2)))
        assert "error" not in box
        for entry in (author_entry, member_entry):
            entry.refresh_from_db()
            assert entry.minutes == 2
        assert _active(task).count() == 0
        assert _audit("tasks.time_stopped").count() == 2
        control_entry.refresh_from_db()
        assert control_entry.ended_at is None
    finally:
        _cleanup([author, member, control])


def test_toggle_off_before_start(monkeypatch, db):
    freeze(monkeypatch, NOW)
    owner = staff_user()
    task = make_task(author=owner, assignee=owner)
    try:
        _, box = _during(
            lambda: te.set_tracking(owner, task, enabled=False),
            lambda: _timer(owner, task))
        assert getattr(box["error"], "code", None) == "time_tracking_off"
        assert _active(task).count() == 0
        assert _audit("tasks.time_started").count() == 0
    finally:
        _cleanup([owner])


# --- массовый отзыв и ручной ввод ---------------------------------------------------------------

def _member_with_task(monkeypatch):
    freeze(monkeypatch, NOW)
    author = staff_user()
    member = staff_user()
    task = make_task(author=author, assignee=author)
    add_member(task, member, role="coexecutor")
    return author, member, task


def _revoke_access(task, member, at):
    """Изменение доступа и регистрация отзыва в одной транзакции, ключ до строк."""
    from apps.core.services import access_events

    with transaction.atomic():
        access_events.changing()
        support.model("tasks.TaskMember").objects.filter(task=task, user=member).delete()
        te.record_revocation(None, revoked_at=at)


def test_mass_revocation_vs_first_start(monkeypatch, db):
    author, member, task = _member_with_task(monkeypatch)
    try:
        support.model("tasks.TimerSlot").objects.filter(user=member).delete()

        def revoke():
            _revoke_access(task, member, NOW + timedelta(minutes=3))

        entry, box = _during(lambda: _timer(member, task), revoke,
                             advance=lambda: freeze(monkeypatch, NOW + timedelta(minutes=3)))
        assert "error" not in box
        request = support.model("tasks.TimeClosureRequest").objects.get(timer_id=entry.pk)
        assert request.token == entry.token and request.revoked_at == NOW + timedelta(minutes=3)
        assert te.run_closures(now=NOW + timedelta(minutes=3)) == 1
        entry.refresh_from_db()
        assert entry.minutes == 3
        assert _audit("tasks.time_stopped").count() == 1
    finally:
        _cleanup([author, member])


def test_mass_revocation_before_first_start(monkeypatch, db):
    author, member, task = _member_with_task(monkeypatch)
    try:
        support.model("tasks.TimerSlot").objects.filter(user=member).delete()

        def revoke():
            _revoke_access(task, member, NOW)

        _, box = _during(revoke, lambda: _timer(member, task))
        assert isinstance(box["error"], TasksError)
        assert not support.model("tasks.TimeEntry").objects.filter(user=member).exists()
        assert _audit("tasks.time_started").count() == 0
    finally:
        _cleanup([author, member])


def test_manual_entry_vs_mass_revocation(monkeypatch, db):
    from apps.core.widgets import moscow_today

    author, member, task = _member_with_task(monkeypatch)

    def revoke():
        _revoke_access(task, member, NOW)

    try:
        saved, box = _during(
            lambda: te.add_manual(member, task.pk, work_date=moscow_today(), minutes=15),
            revoke)
        assert "error" not in box
        assert support.model("tasks.TimeEntry").objects.filter(pk=saved.pk).exists()
    finally:
        _cleanup([author, member])

    author, member, task = _member_with_task(monkeypatch)
    try:
        _, box = _during(
            revoke,
            lambda: te.add_manual(member, task.pk, work_date=moscow_today(), minutes=15))
        assert isinstance(box["error"], TasksError)
        assert not support.model("tasks.TimeEntry").objects.filter(task=task).exists()
    finally:
        _cleanup([author, member])


@pytest.mark.parametrize("order", ["entry_first", "delete_first"])
def test_delete_vs_manual_entry_both_orders(monkeypatch, db, order):
    from apps.core.widgets import moscow_today

    owner = staff_user()
    task = make_task(author=owner, assignee=owner)
    try:
        if order == "entry_first":
            entry, box = _during(
                lambda: te.add_manual(owner, task.pk, work_date=moscow_today(), minutes=30),
                lambda: task_service.soft_delete(owner, task))
            assert "error" not in box
            assert support.model("tasks.TimeEntry").objects.filter(pk=entry.pk).exists()
            assert te.summary(owner, task) is None
        else:
            _, box = _during(
                lambda: task_service.soft_delete(owner, task),
                lambda: te.add_manual(owner, task.pk, work_date=moscow_today(), minutes=30))
            assert isinstance(box["error"], TasksError)
            assert not support.model("tasks.TimeEntry").objects.filter(task=task).exists()
    finally:
        _cleanup([owner])


@pytest.mark.parametrize("order", ["entry_first", "off_first"])
def test_manual_entry_vs_toggle_off_both_orders(monkeypatch, db, order):
    from apps.core.widgets import moscow_today

    owner = staff_user()
    task = make_task(author=owner, assignee=owner)
    try:
        if order == "entry_first":
            entry, box = _during(
                lambda: te.add_manual(owner, task.pk, work_date=moscow_today(), minutes=40),
                lambda: te.set_tracking(owner, task, enabled=False))
            assert "error" not in box
            task.refresh_from_db()
            assert support.model("tasks.TimeEntry").objects.filter(pk=entry.pk).exists()
            assert te.summary(owner, task)["hidden"] is True
        else:
            _, box = _during(
                lambda: te.set_tracking(owner, task, enabled=False),
                lambda: te.add_manual(owner, task.pk, work_date=moscow_today(), minutes=40))
            assert isinstance(box["error"], TasksError)
            assert not support.model("tasks.TimeEntry").objects.filter(task=task).exists()
    finally:
        _cleanup([owner])


# --- внешние писатели доступа -------------------------------------------------------------------

def _admin_pair():
    from apps.core.services import roles

    admin = roles.admin_role()
    staff = support.role_by_name(support.STAFF_ROLE)
    keeper = support.make_employee(roles=[admin, staff])
    target = support.make_employee(roles=[admin, staff])
    return keeper, target, staff, admin


def test_admin_role_removal_waits_for_timer_lock(db):
    """Очередь держит ключ и строку User; снятие роли администратора ждёт и не обгоняет."""
    from apps.core.services import roles

    keeper, target, staff, _admin = _admin_pair()

    def blocker():
        te._advisory(False)
        support.model("core.User").objects.select_for_update().get(pk=target.pk)

    try:
        _, box = _during(blocker, lambda: roles.set_user_roles(target, [staff], actor=keeper))
        assert "error" not in box
        assert not target.roles.filter(is_builtin=True, name="Администратор портала").exists()
    finally:
        _cleanup([keeper, target])


def test_queue_waits_for_access_change(db):
    """Смена ролей держит ключ; очередь с непустой заявкой ждёт и закрывает после фиксации."""
    from apps.core.services import roles

    author = staff_user()
    member = staff_user()
    actor = staff_user()
    role = support.role_by_name(support.STAFF_ROLE)
    task = make_task(author=author, assignee=author)
    add_member(task, member, role="coexecutor")
    entry = _timer(member, task)
    support.model("tasks.TaskMember").objects.filter(task=task, user=member).delete()
    te.record_revocation([member.pk])
    try:
        _, box = _during(
            lambda: roles.set_user_roles(actor, [role], actor=author),
            lambda: te.run_closures(now=timezone.now()))
        assert "error" not in box and box["value"] == 1
        assert not _active(task).exists()
        assert not support.model("tasks.TimeClosureRequest").objects.filter(timer_id=entry.pk).exists()
    finally:
        _cleanup([author, member, actor])


# --- отказ аудита ------------------------------------------------------------------------------

def test_audit_failure_rolls_back_single_mutation(monkeypatch, db):
    from apps.core.widgets import moscow_today

    owner = staff_user()
    task = make_task(author=owner, assignee=owner)
    try:
        entry = te.add_manual(owner, task.pk, work_date=moscow_today(), minutes=10)
        _fail_audit(monkeypatch)
        with pytest.raises(RuntimeError):
            te.update_entry(owner, entry.pk, minutes=20)
        entry.refresh_from_db()
        assert entry.minutes == 10
        assert not support.model("core.AuditEvent").objects.filter(action="tasks.time_changed").exists()
        with pytest.raises(RuntimeError):
            te.add_manual(owner, task.pk, work_date=moscow_today(), minutes=5)
        assert support.model("tasks.TimeEntry").objects.filter(task=task).count() == 1
    finally:
        _cleanup([owner])


def test_audit_failure_rolls_back_plan_and_toggle(monkeypatch, db):
    author = staff_user()
    member = staff_user()
    task = make_task(author=author, assignee=author)
    add_member(task, member, role="coexecutor")
    try:
        author_entry = _timer(author, task)
        member_entry = _timer(member, task)
        te.set_plan(author, task, minutes=100)
        task.refresh_from_db()
        _fail_audit(monkeypatch)
        with pytest.raises(RuntimeError):
            te.set_plan(author, task, minutes=200)
        task.refresh_from_db()
        assert task.planned_minutes == 100
        with pytest.raises(RuntimeError):
            te.set_tracking(author, task, enabled=False)
        task.refresh_from_db()
        assert task.tracking_enabled is True
        author_entry.refresh_from_db()
        member_entry.refresh_from_db()
        assert author_entry.ended_at is None and member_entry.ended_at is None
        assert _audit("tasks.time_stopped").count() == 0
    finally:
        _cleanup([author, member])


def test_audit_failure_after_closing_all_timers_rolls_back(monkeypatch, db):
    freeze(monkeypatch, NOW)
    author = staff_user()
    member = staff_user()
    task = make_task(author=author, assignee=author)
    add_member(task, member, role="coexecutor")
    try:
        entries = [_timer(author, task), _timer(member, task)]
        freeze(monkeypatch, NOW + timedelta(minutes=4))
        slots = {user.pk: support.model("tasks.TimerSlot").objects.get(user=user)
                 for user in (author, member)}
        events = support.model("core.AuditEvent").objects.count()
        _fail_audit(monkeypatch, only={"tasks.time_tracking_changed"})
        with pytest.raises(RuntimeError):
            te.set_tracking(author, task, enabled=False)
        for entry in entries:
            entry.refresh_from_db()
            assert entry.ended_at is None and entry.minutes is None
        for pk, before in slots.items():
            slot = support.model("tasks.TimerSlot").objects.get(user_id=pk)
            assert slot.active_entry_id == before.active_entry_id and slot.version == before.version
        task.refresh_from_db()
        assert task.tracking_enabled is True
        assert support.model("core.AuditEvent").objects.count() == events
    finally:
        _cleanup([author, member])
