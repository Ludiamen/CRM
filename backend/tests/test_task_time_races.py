"""Гонки учёта времени (T-19010, NFR-763).

Модуль без `pytest.mark.django_db`: уборка строк теста идёт под владельцем схемы
(алиас `migrate`), а pytest-django запрещает его в общем маркере. Порядок
блокировок проверяется на реальных соединениях PostgreSQL.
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


def _competing(call, started, box):
    def work():
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '10s'")
            started.set()
            box["value"] = call()
        except BaseException as exc:  # noqa: BLE001 — ошибку проверяет тест
            box["error"] = exc
        finally:
            connections.close_all()

    return work


def _during(blocker, competing):
    """Выполнить `blocker` в транзакции, запустить конкурента и дождаться фиксации.

    Конкурент сигналит о входе до вызова операции; пока первая транзакция жива,
    он обязан ждать блокировку — это проверяется до фиксации.
    """
    started, box = Event(), {}
    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            value = blocker()
            pending = pool.submit(_competing(competing, started, box))
            assert started.wait(10)
            sleep(0.3)
            assert not pending.done(), "конкурент не ждал блокировку"
        pending.result(timeout=30)
    return value, box


def test_two_starts_same_user_one_timer_one_conflict(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock():
        owner = staff_user()
        task = make_task(author=owner, assignee=owner)
        try:
            _, box = _during(
                lambda: te.start_timer(owner, task.pk, expected_version=0, expected_token=None),
                lambda: te.start_timer(owner, task.pk, expected_version=0, expected_token=None))
            assert isinstance(box["error"], TasksError)
            assert box["error"].code == "timer_conflict"
            assert _active(task).count() == 1
        finally:
            _cleanup([owner])


def test_starts_on_two_tasks_do_not_create_two_timers(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock():
        owner = staff_user()
        first = make_task(author=owner, assignee=owner)
        second = make_task(author=owner, assignee=owner)
        try:
            _, box = _during(
                lambda: te.start_timer(owner, first.pk, expected_version=0, expected_token=None),
                lambda: te.start_timer(owner, second.pk, expected_version=0, expected_token=None))
            assert getattr(box["error"], "code", None) == "timer_conflict"
            assert _active(first).count() + _active(second).count() == 1
        finally:
            _cleanup([owner])


def test_switch_rollback_keeps_previous_timer_and_no_events(monkeypatch, db):
    freeze(monkeypatch, NOW)
    owner = staff_user()
    first = make_task(author=owner, assignee=owner)
    second = make_task(author=owner, assignee=owner)
    try:
        entry = te.start_timer(owner, first.pk, expected_version=0, expected_token=None)
        with pytest.raises(RuntimeError):
            with transaction.atomic():
                te.switch_timer(owner, from_token=entry.token, expected_version=1, task_id=second.pk)
                raise RuntimeError("откат")
        entry.refresh_from_db()
        assert entry.ended_at is None
        assert not support.model("tasks.TimeEntry").objects.filter(task=second).exists()
        assert _audit("tasks.time_started").filter(object_id=str(entry.pk)).count() >= 1
        assert _audit("tasks.time_stopped").count() == 0
    finally:
        _cleanup([owner])


def test_stale_start_and_stop_after_switch_change_nothing(monkeypatch, db):
    freeze(monkeypatch, NOW)
    owner = staff_user()
    first = make_task(author=owner, assignee=owner)
    second = make_task(author=owner, assignee=owner)
    try:
        entry = te.start_timer(owner, first.pk, expected_version=0, expected_token=None)
        freeze(monkeypatch, NOW + timedelta(minutes=10))
        second_entry = te.switch_timer(owner, from_token=entry.token, expected_version=1,
                                       task_id=second.pk)
        with pytest.raises(TasksError) as error:
            te.start_timer(owner, first.pk, expected_version=1, expected_token=entry.token)
        assert error.value.code == "timer_conflict"
        with pytest.raises(TasksError):
            te.stop_timer(owner, token=entry.token, version=1)
        assert _active(second).count() == 1
        assert support.model("tasks.TimeEntry").objects.filter(pk=second_entry.pk).exists()
        assert support.model("tasks.TimeEntry").objects.filter(task=first).count() == 1
    finally:
        _cleanup([owner])


def test_stale_confirmation_after_switch_changes_nothing(monkeypatch, db):
    freeze(monkeypatch, NOW)
    owner = staff_user()
    first = make_task(author=owner, assignee=owner)
    second = make_task(author=owner, assignee=owner)
    try:
        entry = te.start_timer(owner, first.pk, expected_version=0, expected_token=None)
        freeze(monkeypatch, NOW + timedelta(minutes=4))
        active = te.switch_timer(owner, from_token=entry.token, expected_version=1, task_id=second.pk)
        with pytest.raises(TasksError):
            te.switch_timer(owner, from_token=entry.token, expected_version=1, task_id=first.pk)
        assert _active(second).count() == 1
        assert support.model("tasks.TimeEntry").objects.filter(pk=active.pk).exists()
    finally:
        _cleanup([owner])


def test_stop_vs_start_no_double_close(monkeypatch, db):
    freeze(monkeypatch, NOW)
    owner = staff_user()
    task = make_task(author=owner, assignee=owner)
    try:
        entry = te.start_timer(owner, task.pk, expected_version=0, expected_token=None)
        freeze(monkeypatch, NOW + timedelta(minutes=5))
        blocker = lambda: te.start_timer(owner, task.pk, expected_version=1,
                                         expected_token=entry.token)
        closed, box = _during(blocker, lambda: te.stop_timer(owner, token=entry.token, version=1))
        assert "error" not in box
        assert box["value"].pk == entry.pk and box["value"].minutes == 5
        assert _active(task).count() == 0
        assert support.model("tasks.TimeEntry").objects.filter(task=task).count() == 1
        assert _audit("tasks.time_stopped").count() == 1
    finally:
        _cleanup([owner])


@pytest.mark.parametrize("order", ["start_first", "done_first"])
def test_done_vs_start_both_orders(monkeypatch, db, order):
    freeze(monkeypatch, NOW)
    owner = staff_user()
    task = make_task(author=owner, assignee=owner)
    try:
        if order == "start_first":
            entry = te.start_timer(owner, task.pk, expected_version=0, expected_token=None)
            freeze(monkeypatch, NOW + timedelta(minutes=7))
            task_service.change_status(owner, task, "done")
            entry.refresh_from_db()
            assert entry.minutes == 7
            assert _active(task).count() == 0
            assert _audit("tasks.time_stopped").count() == 1
        else:
            task_service.change_status(owner, task, "done")
            entry = te.start_timer(owner, task.pk, expected_version=0, expected_token=None)
            assert entry.ended_at is None
            assert _active(task).count() == 1
    finally:
        _cleanup([owner])


@pytest.mark.parametrize("order", ["start_first", "delete_first"])
def test_delete_vs_start_both_orders(monkeypatch, db, order):
    freeze(monkeypatch, NOW)
    owner = staff_user()
    task = make_task(author=owner, assignee=owner)
    try:
        if order == "start_first":
            entry = te.start_timer(owner, task.pk, expected_version=0, expected_token=None)
            freeze(monkeypatch, NOW + timedelta(minutes=3))
            task_service.soft_delete(owner, task)
            assert _active(task).count() == 0
            assert support.model("tasks.TimeEntry").objects.filter(pk=entry.pk).exists()
            assert _audit("tasks.time_stopped").count() == 1
        else:
            task_service.soft_delete(owner, task)
            with pytest.raises(TasksError):
                te.start_timer(owner, task.pk, expected_version=0, expected_token=None)
            assert not support.model("tasks.TimeEntry").objects.filter(task=task).exists()
            assert _audit("tasks.time_started").count() == 0
    finally:
        _cleanup([owner])


@pytest.mark.parametrize("order", ["start_first", "removal_first"])
def test_member_removal_vs_start_both_orders(monkeypatch, db, order):
    freeze(monkeypatch, NOW)
    author = staff_user()
    member = staff_user()
    task = make_task(author=author, assignee=author)
    add_member(task, member, role="coexecutor")
    try:
        if order == "start_first":
            author_entry = te.start_timer(author, task.pk, expected_version=0, expected_token=None)
            member_entry = te.start_timer(member, task.pk, expected_version=0, expected_token=None)
            freeze(monkeypatch, NOW + timedelta(minutes=2))
            task_service.update(author, task, members=[])
            member_entry.refresh_from_db()
            assert member_entry.ended_at is not None
            author_entry.refresh_from_db()
            assert author_entry.ended_at is None
        else:
            task_service.update(author, task, members=[])
            with pytest.raises(TasksError):
                te.start_timer(member, task.pk, expected_version=0, expected_token=None)
            assert _active(task).count() == 0
    finally:
        _cleanup([author, member])


@pytest.mark.parametrize("order", ["start_first", "off_first"])
def test_toggle_off_vs_start_both_orders(monkeypatch, db, order):
    freeze(monkeypatch, NOW)
    owner = staff_user()
    other = staff_user()
    task = make_task(author=owner, assignee=owner)
    foreign = make_task(author=other, assignee=other)
    try:
        if order == "start_first":
            entry = te.start_timer(owner, task.pk, expected_version=0, expected_token=None)
            te.start_timer(other, foreign.pk, expected_version=0, expected_token=None)
            freeze(monkeypatch, NOW + timedelta(minutes=2))
            te.set_tracking(owner, task, enabled=False)
            entry.refresh_from_db()
            assert entry.ended_at is not None
            assert _active(task).count() == 0
            assert _active(foreign).count() == 1
        else:
            te.set_tracking(owner, task, enabled=False)
            with pytest.raises(TasksError) as error:
                te.start_timer(owner, task.pk, expected_version=0, expected_token=None)
            assert error.value.code == "time_tracking_off"
            assert _active(task).count() == 0
    finally:
        _cleanup([owner, other])


@pytest.mark.parametrize("order", ["entry_first", "delete_first"])
def test_delete_vs_manual_entry_both_orders(monkeypatch, db, order):
    from apps.core.widgets import moscow_today

    owner = staff_user()
    task = make_task(author=owner, assignee=owner)
    try:
        if order == "entry_first":
            entry = te.add_manual(owner, task.pk, work_date=moscow_today(), minutes=30)
            task_service.soft_delete(owner, task)
            assert support.model("tasks.TimeEntry").objects.filter(pk=entry.pk).exists()
            assert te.summary(owner, task) is None
        else:
            task_service.soft_delete(owner, task)
            with pytest.raises(TasksError):
                te.add_manual(owner, task.pk, work_date=moscow_today(), minutes=30)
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
            entry = te.add_manual(owner, task.pk, work_date=moscow_today(), minutes=40)
            te.set_tracking(owner, task, enabled=False)
            task.refresh_from_db()
            assert support.model("tasks.TimeEntry").objects.filter(pk=entry.pk).exists()
            assert te.summary(owner, task)["hidden"] is True
        else:
            te.set_tracking(owner, task, enabled=False)
            with pytest.raises(TasksError):
                te.add_manual(owner, task.pk, work_date=moscow_today(), minutes=40)
            assert not support.model("tasks.TimeEntry").objects.filter(task=task).exists()
    finally:
        _cleanup([owner])


def test_manual_entry_vs_mass_revocation(monkeypatch, db):
    from apps.core.widgets import moscow_today

    author = staff_user()
    member = staff_user()
    task = make_task(author=author, assignee=author)
    add_member(task, member, role="coexecutor")
    try:
        saved = te.add_manual(member, task.pk, work_date=moscow_today(), minutes=15)
        task_service.update(author, task, members=[])
        assert support.model("tasks.TimeEntry").objects.filter(pk=saved.pk).exists()
        with pytest.raises(TasksError):
            te.add_manual(member, task.pk, work_date=moscow_today(), minutes=15)
        assert support.model("tasks.TimeEntry").objects.filter(task=task).count() == 1
    finally:
        _cleanup([author, member])


def _admin_pair():
    from apps.core.services import roles

    admin = roles.admin_role()
    staff = support.role_by_name(support.STAFF_ROLE)
    keeper = support.make_employee(roles=[admin, staff])
    target = support.make_employee(roles=[admin, staff])
    return keeper, target, staff, admin


def test_admin_role_removal_waits_for_timer_lock(django_db_setup, django_db_blocker):
    """Очередь держит ключ и строку User; снятие роли администратора ждёт и не обгоняет."""
    from apps.core.services import roles

    with django_db_blocker.unblock():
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


def test_queue_waits_for_access_change_both_orders(django_db_setup, django_db_blocker):
    """Смена ролей держит ключ; очередь с непустой заявкой ждёт и закрывает после фиксации."""
    from apps.core.services import roles

    with django_db_blocker.unblock():
        author = staff_user()
        member = staff_user()
        actor = staff_user()
        role = support.role_by_name(support.STAFF_ROLE)
        task = make_task(author=author, assignee=author)
        add_member(task, member, role="coexecutor")
        entry = te.start_timer(member, task.pk, expected_version=0, expected_token=None)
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
