"""Срез 025, этап 2: гонки создания, решения и отмены (SPEC-025, NFR-794)."""
import threading
from datetime import date, timedelta

import pytest
from django.db import close_old_connections, connections, transaction

from apps.org.services import absences
from apps.org.services.errors import OrgError
from tests import support, support_org

D1 = date(2030, 1, 10)


@pytest.fixture(name="real_db")
def real_db_fixture(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock():
        marks = {}
        for label in ("org.Absence", "org.Membership", "org.UnitRole", "org.Unit", "core.User", "core.AuditEvent"):
            model = support.model(label)
            marks[label] = model.objects.order_by("-pk").values_list("pk", flat=True).first() or 0
        yield
        with transaction.atomic(using="migrate"):
            support.model("org.Absence").objects.using("migrate").filter(pk__gt=marks["org.Absence"]).delete()
            support.model("org.Membership").objects.using("migrate").filter(pk__gt=marks["org.Membership"]).delete()
            support.model("org.UnitRole").objects.using("migrate").filter(pk__gt=marks["org.UnitRole"]).delete()
            support.model("org.Unit").objects.using("migrate").filter(pk__gt=marks["org.Unit"], is_root=False).delete()
            support.model("core.AuditEvent").objects.using("migrate").filter(pk__gt=marks["core.AuditEvent"]).delete()
            support.model("core.User").objects.using("migrate").filter(pk__gt=marks["core.User"]).delete()


def _org():
    tree = support_org.make_tree({"Гонки": {}})
    employee, head = support.make_employee(), support.make_employee()
    support_org.make_member(employee, tree["Гонки"])
    support_org.make_member(head, tree["Гонки"], mark="head")
    return employee, head


def _run(targets):
    results = []
    barrier = threading.Barrier(len(targets))

    def call(func):
        close_old_connections()
        try:
            with connections["default"].cursor() as cursor:
                cursor.execute("SET statement_timeout = '10s'")
                cursor.execute("SET lock_timeout = '10s'")
            barrier.wait(timeout=15)
            results.append(("ok", func()))
        except Exception as exc:  # noqa: BLE001 — исход фиксируется в тесте
            results.append(("error", exc))
        finally:
            connections.close_all()

    threads = [threading.Thread(target=call, args=(func,), daemon=True) for func in targets]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(results) == len(targets)
    return results


def test_concurrent_overlap_one_wins_overlap_error(real_db):
    employee, _ = _org()

    def create():
        return absences.create(employee, user=employee, type_code="sick_leave",
                               start_date=D1, end_date=D1 + timedelta(days=1))

    results = _run([create, create])
    assert sum(1 for kind, _ in results if kind == "ok") == 1
    errors = [value for kind, value in results if kind == "error"]
    assert len(errors) == 1 and isinstance(errors[0], OrgError) and errors[0].code == "overlap"
    assert support.model("org.Absence").objects.using("migrate").filter(user=employee).count() == 1


def test_decision_cancel_race_single_transition(real_db):
    employee, head = _org()
    row = absences.create(employee, user=employee, type_code="vacation", start_date=D1,
                          end_date=D1 + timedelta(days=1))
    version = row.version

    def decide():
        return absences.decide(head, row, version=version, approve=True)

    def cancel():
        return absences.cancel(employee, row, version=version)

    results = _run([decide, cancel])
    assert sum(1 for kind, _ in results if kind == "ok") == 1
    errors = [value for kind, value in results if kind == "error"]
    assert len(errors) == 1 and isinstance(errors[0], OrgError) and errors[0].code == "stale_version"
    row.refresh_from_db()
    assert row.state in ("approved", "cancelled")
    assert support.model("core.AuditEvent").objects.filter(
        object_id=str(row.pk), action__in=("absence.approved", "absence.cancelled")).count() == 1


def test_edit_decision_race_no_lost_update(real_db):
    employee, head = _org()
    row = absences.create(employee, user=employee, type_code="vacation", start_date=D1,
                          end_date=D1 + timedelta(days=1))
    version = row.version

    def edit():
        return absences.update(employee, row, version=version, type_code="vacation",
                               start_date=D1 + timedelta(days=2), end_date=D1 + timedelta(days=3))

    def decide():
        return absences.decide(head, row, version=version, approve=True)

    results = _run([edit, decide])
    assert sum(1 for kind, _ in results if kind == "ok") == 1
    errors = [value for kind, value in results if kind == "error"]
    assert len(errors) == 1 and isinstance(errors[0], OrgError) and errors[0].code == "stale_version"
    assert row.__class__.objects.get(pk=row.pk).version == version + 1
    assert support.model("core.AuditEvent").objects.filter(
        object_id=str(row.pk), action__in=("absence.updated", "absence.approved")).count() == 1
