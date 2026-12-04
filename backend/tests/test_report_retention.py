"""Срез 026, этап 3: сроки хранения отчётов и настройки (SPEC-026, FR-1070)."""
from datetime import date, timedelta

import pytest
from django.utils import timezone

from apps.core.models import AuditEvent
from apps.org.models import AnnouncementLog, WorkReport
from apps.org.services import dates, reports
from apps.org.services.errors import OrgError
from apps.org.tasks import purge_reports
from tests import support, support_org

pytestmark = pytest.mark.django_db


def _report(author, week_end, *, text="Текст", plans="Планы", comment="", state="submitted"):
    return WorkReport.objects.create(
        author=author, week_start=week_end - timedelta(days=7), week_end_exclusive=week_end,
        text=text, plans=plans, comment=comment, state=state,
        confirmer=author if state == "confirmed" else None,
        confirmed_at=timezone.now() if state == "confirmed" else None)


def test_text_cleared_including_comment():
    from apps.org.models import WorkReportSettings

    WorkReportSettings.objects.filter(pk=1).update(text_retention_months=12, history_retention_months=36)
    today = dates.moscow_today()
    row = _report(support.make_employee(), dates.add_months(today, -13), comment="Секрет")
    assert purge_reports() == 1
    row.refresh_from_db()
    assert row.text == "" and row.plans == "" and row.comment == ""
    assert row.text_cleared_at is not None
    assert row.version == 2
    assert AuditEvent.objects.filter(action="report.text_cleared").count() == 1


def test_boundary_before_and_on_due():
    from apps.org.models import WorkReportSettings

    WorkReportSettings.objects.filter(pk=1).update(text_retention_months=1, history_retention_months=36)
    today = dates.moscow_today()
    due_end = dates.add_months(today, -1)
    on_due = _report(support.make_employee(), due_end)
    before = _report(support.make_employee(), due_end + timedelta(days=1))
    purge_reports()
    on_due.refresh_from_db()
    before.refresh_from_db()
    assert on_due.text == ""
    assert before.text == "Текст"
    assert dates.add_months(date(2024, 1, 31), 1) == date(2024, 2, 29)


def test_cleared_read_only_and_old_week_rejected():
    from apps.org.models import WorkReportSettings

    WorkReportSettings.objects.filter(pk=1).update(text_retention_months=1, history_retention_months=36)
    author = support.make_employee()
    today = dates.moscow_today()
    week_start = today - timedelta(days=today.weekday() + 70)
    row = _report(author, week_start + timedelta(days=7))
    purge_reports()
    row.refresh_from_db()
    with pytest.raises(OrgError) as error:
        reports.update(row, actor=author, version=row.version, text="Снова", now=timezone.now())
    assert error.value.code == "text_cleared"
    with pytest.raises(OrgError) as error:
        reports.create(author, week_start=row.week_start, text="Новая", now=timezone.now())
    assert error.value.code == "week_expired"


def test_history_delete_and_log_survives():
    from apps.org.models import WorkReportSettings

    WorkReportSettings.objects.filter(pk=1).update(text_retention_months=1, history_retention_months=12)
    author = support.make_employee()
    today = dates.moscow_today()
    row = _report(author, dates.add_months(today, -13))
    AnnouncementLog.objects.create(transition_id="6f1a5f6e-1a1a-4b1a-9b1a-1a1a1a1a1a1a",
                                   event="hire", channel="chat", user=author)
    purge_reports()
    assert not WorkReport.objects.filter(pk=row.pk).exists()
    assert AnnouncementLog.objects.filter(user=author).count() == 1
    assert AuditEvent.objects.filter(action="report.purged").count() == 1


def test_idempotent_and_future_untouched():
    from apps.org.models import WorkReportSettings

    WorkReportSettings.objects.filter(pk=1).update(text_retention_months=1, history_retention_months=36)
    today = dates.moscow_today()
    old = _report(support.make_employee(), dates.add_months(today, -2))
    future = _report(support.make_employee(), today + timedelta(days=7))
    purge_reports()
    old.refresh_from_db()
    version = old.version
    purge_reports()
    old.refresh_from_db()
    future.refresh_from_db()
    assert old.version == version
    assert future.text == "Текст"
    assert AuditEvent.objects.filter(action="report.text_cleared").count() == 1


def test_settings_service_validates_and_audits():
    from apps.org.models import WorkReportSettings

    actor = support.make_admin()
    with pytest.raises(OrgError):
        reports.save_settings(actor, text_retention_months=0, history_retention_months=36)
    with pytest.raises(OrgError):
        reports.save_settings(actor, text_retention_months=12, history_retention_months=11)
    reports.save_settings(actor, text_retention_months=6, history_retention_months=24)
    row = WorkReportSettings.objects.get(pk=1)
    assert (row.text_retention_months, row.history_retention_months, row.updated_by_id) == (6, 24, actor.pk)
    event = AuditEvent.objects.get(action="report.settings_changed")
    assert event.before["text_retention_months"] == 12
    assert event.after["history_retention_months"] == 24

def test_audit_failure_rolls_back_chunk(monkeypatch):
    from apps.org.models import WorkReportSettings

    WorkReportSettings.objects.filter(pk=1).update(text_retention_months=1, history_retention_months=36)
    today = dates.moscow_today()
    row = _report(support.make_employee(), dates.add_months(today, -2))

    def boom(*args, **kwargs):
        raise RuntimeError("audit down")

    monkeypatch.setattr("apps.core.services.audit.record", boom)
    with pytest.raises(RuntimeError):
        purge_reports()
    row.refresh_from_db()
    assert row.text == "Текст"
    assert row.text_cleared_at is None


def test_short_month_actual_cleanup(monkeypatch):
    from apps.org.models import WorkReportSettings

    WorkReportSettings.objects.filter(pk=1).update(text_retention_months=1, history_retention_months=36)
    on_due = _report(support.make_employee(), date(2024, 1, 31))
    before = _report(support.make_employee(), date(2024, 2, 1))
    monkeypatch.setattr("apps.org.tasks.dates.moscow_today", lambda: date(2024, 2, 29))
    purge_reports()
    on_due.refresh_from_db()
    before.refresh_from_db()
    assert on_due.text == ""
    assert before.text == "Текст"


def test_settings_reduction_applies_next_run():
    from apps.org.models import WorkReportSettings

    today = dates.moscow_today()
    row = _report(support.make_employee(), dates.add_months(today, -2))
    WorkReportSettings.objects.filter(pk=1).update(text_retention_months=1)
    purge_reports()
    row.refresh_from_db()
    assert row.text == ""


def test_cron_registration_parameters():
    from pathlib import Path

    source = (Path(__file__).resolve().parents[1] / "config" / "cron.py").read_text(encoding="utf-8")
    assert 'report_reminders' in source and 'cron="0 6 * * *"' in source
    assert 'purge_reports' in source and 'cron="40 21 * * *"' in source
    assert 'queue_name="maintenance"' in source
