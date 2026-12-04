"""Срез 026, этап 1: модели отчётов, настроек и журнала автосообщений (SPEC-026, FR-1059…FR-1077)."""
from datetime import date, timedelta

import pytest
from django.db import IntegrityError, transaction

from tests import factories

pytestmark = pytest.mark.django_db(databases=["default", "migrate"])


def _report(user, **fields):
    from apps.org.models import WorkReport

    start = fields.pop("week_start", date(2026, 11, 30))
    values = {"author": user, "week_start": start, "week_end_exclusive": start + timedelta(days=7),
              "text": "Сделано за неделю", "plans": "Планы"}
    values.update(fields)
    return WorkReport.objects.create(**values)


def test_work_report_constraints_and_defaults():
    from apps.org.models import WorkReport

    user = factories.make_user()
    row = _report(user)
    assert row.state == WorkReport.State.SUBMITTED
    assert row.rating == WorkReport.Rating.NONE
    assert row.version == 1
    assert row.is_late is False
    assert row.text_cleared_at is None
    with pytest.raises(IntegrityError), transaction.atomic():
        _report(user)
    other = factories.make_user()
    with pytest.raises(IntegrityError), transaction.atomic():
        _report(other, week_end_exclusive=date(2026, 11, 29))
    with pytest.raises(IntegrityError), transaction.atomic():
        _report(other, state="unknown")
    with pytest.raises(IntegrityError), transaction.atomic():
        _report(other, rating="great")
    confirmed = _report(other, state=WorkReport.State.CONFIRMED, confirmer=factories.make_user(), confirmed_at=row.created_at)
    confirmer = confirmed.confirmer
    confirmer.delete()
    confirmed.refresh_from_db()
    assert confirmed.state == WorkReport.State.CONFIRMED
    assert confirmed.confirmer_id is None
    assert confirmed.confirmed_at is not None


def test_recipient_unique_and_basis():
    from apps.org.models import WorkReportRecipient

    author = factories.make_user()
    report = _report(author)
    other = factories.make_user()
    WorkReportRecipient.objects.create(report=report, user=other, basis="head")
    with pytest.raises(IntegrityError), transaction.atomic():
        WorkReportRecipient.objects.create(report=report, user=other, basis="deputy")
    with pytest.raises(IntegrityError), transaction.atomic():
        WorkReportRecipient.objects.create(report=report, user=factories.make_user(), basis="friend")


def test_settings_ranges_and_defaults():
    from apps.org.models import AnnouncementSettings, WorkReportSettings

    settings = WorkReportSettings.objects.get(pk=1)
    assert settings.text_retention_months == 12
    assert settings.history_retention_months == 36
    with pytest.raises(IntegrityError), transaction.atomic():
        WorkReportSettings.objects.create(pk=2)
    for text_value, history_value in ((0, 36), (121, 36), (12, 11), (12, 121)):
        with pytest.raises(IntegrityError), transaction.atomic():
            WorkReportSettings.objects.filter(pk=1).update(
                text_retention_months=text_value, history_retention_months=history_value)
    WorkReportSettings.objects.filter(pk=1).update(text_retention_months=1, history_retention_months=12)
    settings.refresh_from_db()
    assert (settings.text_retention_months, settings.history_retention_months) == (1, 12)
    WorkReportSettings.objects.filter(pk=1).update(text_retention_months=120, history_retention_months=120)
    settings.refresh_from_db()
    assert (settings.text_retention_months, settings.history_retention_months) == (120, 120)
    announcements = AnnouncementSettings.objects.get(pk=1)
    assert (announcements.chat_on_hire, announcements.feed_on_hire, announcements.chat_on_dismiss) == (True, True, True)
    with pytest.raises(IntegrityError), transaction.atomic():
        AnnouncementSettings.objects.create(pk=2)


def test_announcement_log_unique():
    from apps.org.models import AnnouncementLog

    user = factories.make_user()
    transition = "6f1a5f6e-1a1a-4b1a-9b1a-1a1a1a1a1a1a"
    entry = AnnouncementLog.objects.create(transition_id=transition, event="hire", channel="chat", user=user)
    assert entry.status == AnnouncementLog.Status.PENDING
    with pytest.raises(IntegrityError), transaction.atomic():
        AnnouncementLog.objects.create(transition_id=transition, event="hire", channel="chat", user=user)
    with pytest.raises(IntegrityError), transaction.atomic():
        AnnouncementLog.objects.create(transition_id="7f1a5f6e-1a1a-4b1a-9b1a-1a1a1a1a1a1a",
                                       event="raise", channel="chat", user=user)
    with pytest.raises(IntegrityError), transaction.atomic():
        AnnouncementLog.objects.create(transition_id="8f1a5f6e-1a1a-4b1a-9b1a-1a1a1a1a1a1a",
                                       event="hire", channel="mail", user=user)
    with pytest.raises(IntegrityError), transaction.atomic():
        AnnouncementLog.objects.create(transition_id="9f1a5f6e-1a1a-4b1a-9b1a-1a1a1a1a1a1a",
                                       event="hire", channel="chat", status="unknown", user=user)
    AnnouncementLog.objects.create(transition_id=transition, event="hire", channel="feed", user=user)


def test_stand_reset_reports():
    from django.contrib.auth import get_user_model

    from apps.org import stand
    from apps.org.models import (AnnouncementLog, AnnouncementSettings, WorkReport, WorkReportRecipient,
                                 WorkReportSettings)

    user = get_user_model().objects.using("migrate").create(email="stand-report@example.com", full_name="Стенд")
    report = WorkReport.objects.using("migrate").create(
        author=user, week_start=date(2026, 11, 30), week_end_exclusive=date(2026, 12, 7), text="Текст")
    WorkReportRecipient.objects.using("migrate").create(report=report, user=user, basis="head")
    AnnouncementLog.objects.using("migrate").create(
        transition_id="8f1a5f6e-1a1a-4b1a-9b1a-1a1a1a1a1a1a", event="dismiss", channel="chat", user=user)
    WorkReportSettings.objects.using("migrate").filter(pk=1).update(text_retention_months=5)
    stand.stand_reset()
    assert WorkReport.objects.using("migrate").count() == 0
    assert WorkReportRecipient.objects.using("migrate").count() == 0
    assert AnnouncementLog.objects.using("migrate").count() == 0
    assert WorkReportSettings.objects.using("migrate").get(pk=1).text_retention_months == 12
    assert AnnouncementSettings.objects.using("migrate").get(pk=1).chat_on_hire is True
    stand.stand_reset()
    assert WorkReportSettings.objects.using("migrate").filter().count() == 1
    assert AnnouncementSettings.objects.using("migrate").filter().count() == 1