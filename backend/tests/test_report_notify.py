"""Срез 026, этап 3: уведомления отчётов и напоминания (SPEC-026, FR-1067/FR-1068)."""
import uuid
from datetime import date, datetime, timedelta

import pytest
from django.utils import timezone

from apps.org.services import reports
from apps.org.tasks import report_reminders
from tests import support, support_org

pytestmark = pytest.mark.django_db

MOSCOW = timezone.get_default_timezone()
START = date(2026, 11, 23)
NOW = datetime(2026, 11, 30, 10, 0, tzinfo=MOSCOW)


def _pair():
    tree = support_org.make_tree({f"Отдел {uuid.uuid4().hex[:6]}": {}})
    unit = next(iter(tree.values()))
    author, head = support.make_employee(), support.make_employee()
    support_org.make_member(author, unit)
    support_org.make_member(head, unit, mark="head")
    return author, head


def _create(author, now=NOW):
    return reports.create(author, week_start=START, text="Текст", plans="Планы", now=now)


def test_submitted_snapshot_recipients(django_capture_on_commit_callbacks):
    from apps.notify.models import Notification

    author, head = _pair()
    with django_capture_on_commit_callbacks(execute=True):
        report = _create(author)
    rows = Notification.objects.filter(kind="org.report_submitted", user=head)
    assert rows.count() == 1
    assert rows.get().object_ref == f"org.report:{report.pk}:submitted:1"
    assert rows.get().url == f"/reports/{report.pk}/"


def test_edit_no_second_submitted_and_reconfirm_new_notification(django_capture_on_commit_callbacks):
    from apps.notify.models import Notification

    author, head = _pair()
    with django_capture_on_commit_callbacks(execute=True):
        report = _create(author)
    with django_capture_on_commit_callbacks(execute=True):
        reports.update(report, actor=author, version=1, text="Правка", now=NOW)
    assert Notification.objects.filter(kind="org.report_submitted", user=head).count() == 1
    with django_capture_on_commit_callbacks(execute=True):
        reports.confirm(report, actor=head, version=2, rating="positive", now=NOW)
    assert Notification.objects.filter(kind="org.report_confirmed", user=author).count() == 1
    with django_capture_on_commit_callbacks(execute=True):
        reports.reopen(report, actor=head, version=3, now=NOW)
        reports.confirm(report, actor=head, version=4, rating="negative", now=NOW)
    assert Notification.objects.filter(kind="org.report_confirmed", user=author).count() == 2


def test_still_relevant_by_kind():
    from apps.org import notify_kinds

    kinds = {kind.code: kind for kind in notify_kinds.notification_kinds()}
    author, head = _pair()
    report = _create(author)
    assert kinds["org.report_submitted"].still_relevant(head.pk, f"org.report:{report.pk}:submitted:1") is True
    assert kinds["org.report_confirmed"].still_relevant(author.pk, f"org.report:{report.pk}:confirmed:1") is False
    assert kinds["org.report_due"].still_relevant(head.pk, f"org.report_due:{head.pk}:{START.isoformat()}") is False


def test_due_without_report_and_window(django_capture_on_commit_callbacks):
    from apps.notify.models import Notification

    author, head = _pair()
    old = datetime(2026, 11, 1, 10, 0, tzinfo=MOSCOW)
    author.activated_at = old
    author.save(update_fields=["activated_at"])
    author.memberships.update(created_at=old)
    head.activated_at = old
    head.save(update_fields=["activated_at"])
    head.memberships.update(created_at=old)

    with django_capture_on_commit_callbacks(execute=True):
        count = report_reminders(now=NOW)
    assert count >= 1
    rows = Notification.objects.filter(kind="org.report_due", user=author)
    assert rows.count() == 1
    assert rows.get().url == f"/reports/new/?week={START.isoformat()}"
    with django_capture_on_commit_callbacks(execute=True):
        report_reminders(now=NOW)
    assert Notification.objects.filter(kind="org.report_due", user=author).count() == 1
    with django_capture_on_commit_callbacks(execute=True):
        _create(author)
    assert Notification.objects.filter(kind="org.report_due", user=author).count() == 1


def test_no_reminder_next_week_or_new_user(django_capture_on_commit_callbacks):
    from apps.notify.models import Notification

    author, _head = _pair()
    old = datetime(2026, 11, 1, 10, 0, tzinfo=MOSCOW)
    author.activated_at = old
    author.save(update_fields=["activated_at"])
    author.memberships.update(created_at=old)
    next_week = datetime(2026, 12, 7, 10, 0, tzinfo=MOSCOW)
    with django_capture_on_commit_callbacks(execute=True):
        report_reminders(now=next_week)
    assert Notification.objects.filter(kind="org.report_due", user=author,
                                       object_ref__endswith=START.isoformat()).count() == 0

    fresh = support.make_employee(activated_at=datetime(2026, 11, 30, 1, 0, tzinfo=MOSCOW))
    support_org.make_member(fresh, author.memberships.get().unit)
    with django_capture_on_commit_callbacks(execute=True):
        report_reminders(now=NOW)
    assert Notification.objects.filter(kind="org.report_due", user=fresh).count() == 0


def test_external_text_has_no_content():
    from apps.org import notify_kinds

    kinds = {kind.code: kind for kind in notify_kinds.notification_kinds()}
    for code in ("org.report_submitted", "org.report_confirmed", "org.report_due"):
        text = kinds[code].external_text_of("org.report:1:confirmed:2")
        assert "Текст" not in text and "Планы" not in text
    assert kinds["org.report_due"].external_text_of("org.report_due:1:2026-11-23") == "Нужно сдать рабочий отчёт"

def _ready(user, when):
    user.activated_at = when
    user.save(update_fields=["activated_at"])
    user.memberships.update(created_at=when)
    return user


def test_after_submit_no_reminder(django_capture_on_commit_callbacks):
    from apps.notify.models import Notification

    author, _head = _pair()
    old = datetime(2026, 11, 1, 10, 0, tzinfo=MOSCOW)
    _ready(author, old)
    with django_capture_on_commit_callbacks(execute=True):
        report_reminders(now=NOW)
    Notification.objects.filter(kind="org.report_due", user=author).delete()
    with django_capture_on_commit_callbacks(execute=True):
        _create(author)
        report_reminders(now=NOW)
    assert not Notification.objects.filter(kind="org.report_due", user=author).exists()


def test_tuesday_catchup(django_capture_on_commit_callbacks):
    from apps.notify.models import Notification

    author, _head = _pair()
    old = datetime(2026, 11, 1, 10, 0, tzinfo=MOSCOW)
    _ready(author, old)
    tuesday = datetime(2026, 12, 1, 10, 0, tzinfo=MOSCOW)
    with django_capture_on_commit_callbacks(execute=True):
        report_reminders(now=tuesday)
    assert Notification.objects.filter(kind="org.report_due", user=author).count() == 1


def test_due_stale_and_foreign_refs():
    from apps.org import notify_kinds

    kinds = {kind.code: kind for kind in notify_kinds.notification_kinds()}
    author, head = _pair()
    old = datetime(2026, 11, 1, 10, 0, tzinfo=MOSCOW)
    _ready(author, old)
    report = _create(author)
    assert kinds["org.report_submitted"].still_relevant(head.pk, f"org.report:{report.pk}:submitted:1") is True
    reports.update(report, actor=author, version=1, text="Правка", now=NOW)
    assert kinds["org.report_submitted"].still_relevant(head.pk, f"org.report:{report.pk}:submitted:1") is False
    assert kinds["org.report_submitted"].still_relevant(head.pk, "org.report:bad:submitted:1") is False
    assert kinds["org.report_due"].still_relevant(head.pk, f"org.report_due:{author.pk}:{START.isoformat()}") is False
    assert kinds["org.report_due"].still_relevant(author.pk, "org.report_due:1:not-a-date") is False


def test_due_query_budget():
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    from apps.org.services import reports as report_service

    _pair()
    when = datetime(2026, 11, 1, 10, 0, tzinfo=MOSCOW)
    for _ in range(20):
        person = support.make_employee()
        support_org.make_member(person, support_org.make_unit())
        _ready(person, when)
    with CaptureQueriesContext(connection) as captured:
        report_service.due_user_ids(NOW)
    assert len(captured.captured_queries) <= 8


def test_confirmed_ref_version_and_reopen():
    from apps.org import notify_kinds

    kinds = {kind.code: kind for kind in notify_kinds.notification_kinds()}
    author, head = _pair()
    report = _create(author)
    reports.confirm(report, actor=head, version=1, rating="positive", now=NOW)
    report.refresh_from_db()
    assert kinds["org.report_confirmed"].still_relevant(author.pk,
                                                       f"org.report:{report.pk}:confirmed:{report.version}") is True
    assert kinds["org.report_confirmed"].still_relevant(author.pk,
                                                       f"org.report:{report.pk}:confirmed:1") is False
    reports.reopen(report, actor=head, version=report.version, now=NOW)
    assert kinds["org.report_confirmed"].still_relevant(author.pk,
                                                       f"org.report:{report.pk}:confirmed:{report.version}") is False


def test_notification_failure_after_commit_does_not_break_report(monkeypatch, django_capture_on_commit_callbacks):
    from apps.notify.services import dispatch as notify_dispatch
    from apps.notify.models import Notification

    author, head = _pair()

    def boom(*args, **kwargs):
        raise RuntimeError("notify down")

    monkeypatch.setattr(notify_dispatch, "create_once", boom)
    with django_capture_on_commit_callbacks(execute=True):
        report = _create(author)
    assert report.pk
    assert not Notification.objects.filter(kind="org.report_submitted", user=head).exists()
