"""Срез 026, этап 2: гонки создания, правки, подтверждения и отмены (SPEC-026, NFR-804)."""
import threading
from datetime import date, datetime

import pytest
from django.db import close_old_connections, connections, transaction
from django.utils import timezone

from apps.core import events
from apps.org.services import reports
from apps.org.services.errors import OrgError
from tests import support, support_org

START = date(2026, 11, 23)
NOW = datetime(2026, 11, 30, 10, 0, tzinfo=timezone.get_default_timezone())


@pytest.fixture(name="real_db")
def real_db_fixture(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock():
        marks = {}
        for label in ("org.WorkReportRecipient", "org.WorkReport", "org.AnnouncementLog",
                      "org.Membership", "org.UnitRole", "org.Unit", "core.User", "core.AuditEvent"):
            model = support.model(label)
            marks[label] = model.objects.order_by("-pk").values_list("pk", flat=True).first() or 0
        yield
        with transaction.atomic(using="migrate"):
            support.model("org.WorkReportRecipient").objects.using("migrate").filter(
                pk__gt=marks["org.WorkReportRecipient"]).delete()
            support.model("org.WorkReport").objects.using("migrate").filter(pk__gt=marks["org.WorkReport"]).delete()
            support.model("org.AnnouncementLog").objects.using("migrate").filter(
                pk__gt=marks["org.AnnouncementLog"]).delete()
            support.model("org.Membership").objects.using("migrate").filter(pk__gt=marks["org.Membership"]).delete()
            support.model("org.UnitRole").objects.using("migrate").filter(pk__gt=marks["org.UnitRole"]).delete()
            support.model("org.Unit").objects.using("migrate").filter(
                pk__gt=marks["org.Unit"], is_root=False).delete()
            support.model("core.AuditEvent").objects.using("migrate").filter(pk__gt=marks["core.AuditEvent"]).delete()
            support.model("core.User").objects.using("migrate").filter(pk__gt=marks["core.User"]).delete()


def _org():
    tree = support_org.make_tree({"Отчёты": {}})
    author, head = support.make_employee(), support.make_employee()
    support_org.make_member(author, tree["Отчёты"])
    support_org.make_member(head, tree["Отчёты"], mark="head")
    return author, head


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


def _capture():
    captured = []
    pairs = []
    for name in ("org.report_submitted", "org.report_updated", "org.report_confirmed", "org.report_reopened"):
        def handler(_name=name, **data):
            captured.append((_name, data))

        events.subscribe(name, handler)
        pairs.append((name, handler))
    return captured, pairs


def _release(pairs):
    for name, handler in pairs:
        events.unsubscribe(name, handler)


def test_duplicate_create_one_row(real_db):
    author, _head = _org()
    captured, pairs = _capture()

    def create(text):
        return reports.create(author, week_start=START, text=text, now=NOW)

    try:
        results = _run([lambda: create("Первый"), lambda: create("Второй")])
    finally:
        _release(pairs)
    ok = [value for kind, value in results if kind == "ok"]
    errors = [value for kind, value in results if kind == "error"]
    assert len(ok) == 1
    assert len(errors) == 1 and isinstance(errors[0], OrgError)
    assert errors[0].code == "already_submitted"
    assert len(captured) == 1
    event_name, event_data = captured[0]
    assert event_name == "org.report_submitted"
    assert event_data["report_id"] == ok[0].pk
    assert event_data["version"] == 1
    from apps.core.models import AuditEvent
    from apps.org.models import WorkReport

    assert WorkReport.objects.filter(author=author, week_start=START).count() == 1
    assert AuditEvent.objects.filter(action="report.submitted").count() == 1


def test_edit_confirm_race_single_transition(real_db):
    author, head = _org()
    report = reports.create(author, week_start=START, text="Исходный", now=NOW)
    captured, pairs = _capture()

    def edit():
        return reports.update(report, actor=author, version=1, text="Правка", now=NOW)

    def confirm():
        return reports.confirm(report, actor=head, version=1, rating="positive", now=NOW)

    try:
        results = _run([edit, confirm])
    finally:
        _release(pairs)
    ok = [value for kind, value in results if kind == "ok"]
    errors = [value for kind, value in results if kind == "error"]
    assert len(ok) == 1
    assert len(errors) == 1 and isinstance(errors[0], OrgError)
    assert errors[0].code in ("stale_version", "already_confirmed")
    assert len(captured) == 1
    event_name, event_data = captured[0]
    assert event_name in ("org.report_updated", "org.report_confirmed")
    assert event_data["report_id"] == report.pk
    assert event_data["version"] == 2
    report.refresh_from_db()
    assert report.version == 2
    if event_name == "org.report_updated":
        assert report.state == "submitted"
        assert report.text == "Правка"
    else:
        assert report.state == "confirmed"
        assert report.rating == "positive"
    from apps.core.models import AuditEvent

    assert AuditEvent.objects.filter(action__in=("report.updated", "report.confirmed")).count() == 1


def test_confirm_reopen_race(real_db):
    author, head = _org()
    report = reports.create(author, week_start=START, text="Исходный", now=NOW)
    captured, pairs = _capture()

    def confirm():
        return reports.confirm(report, actor=head, version=1, rating="positive", now=NOW)

    def reopen():
        return reports.reopen(report, actor=head, version=1, now=NOW)

    try:
        results = _run([confirm, reopen])
    finally:
        _release(pairs)
    ok = [value for kind, value in results if kind == "ok"]
    errors = [value for kind, value in results if kind == "error"]
    assert len(ok) == 1
    assert len(errors) == 1 and isinstance(errors[0], OrgError)
    assert errors[0].code in ("not_confirmed", "stale_version")
    assert len(captured) == 1
    event_name, event_data = captured[0]
    assert event_name == "org.report_confirmed"
    assert event_data["report_id"] == report.pk
    assert event_data["version"] == 2
    report.refresh_from_db()
    assert report.state == "confirmed"
    assert report.version == 2
    assert report.text == "Исходный"
    from apps.core.models import AuditEvent

    assert AuditEvent.objects.filter(action="report.confirmed").count() == 1
    assert AuditEvent.objects.filter(action="report.reopened").count() == 0

def test_purge_stale_candidate_skips(real_db):
    from datetime import timedelta

    from apps.org import tasks
    from apps.org.models import WorkReport, WorkReportSettings
    from apps.org.services import dates

    author, head = _org()
    old = date(2024, 10, 7)
    row = WorkReport.objects.create(author=author, week_start=old, week_end_exclusive=old + timedelta(days=7),
                                    text="Старый", plans="", version=1)
    WorkReportSettings.objects.filter(pk=1).update(text_retention_months=1)
    reports.update(row, actor=author, version=1, text="Новая правка", now=NOW)
    row.refresh_from_db()
    assert row.version == 2
    assert tasks._clear_chunk([(row.pk, 1)], dates.moscow_today(), WorkReportSettings.objects.get(pk=1)) == 0
    row.refresh_from_db()
    assert row.text == "Новая правка" and row.version == 2
    assert tasks._clear_chunk([(row.pk, 2)], dates.moscow_today(), WorkReportSettings.objects.get(pk=1)) == 1
    row.refresh_from_db()
    assert row.text == "" and row.version == 3
