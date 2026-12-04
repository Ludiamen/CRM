"""Срез 026: бюджет списка отчётов (SPEC-026, NFR-802, P27)."""
import time
from datetime import date, datetime, timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.org.models import WorkReport
from apps.org.services import reports
from tests import support

pytestmark = pytest.mark.django_db

START = date(2026, 11, 23)
NOW = datetime(2026, 11, 30, 10, 0, tzinfo=timezone.get_default_timezone())


def test_report_list_1000_under_one_second():
    admin = support.make_admin()
    authors = [support.make_employee() for _ in range(20)]
    WorkReport.objects.bulk_create([
        WorkReport(author=authors[index % len(authors)], week_start=START - timedelta(days=7 * (index // len(authors))),
                   week_end_exclusive=START - timedelta(days=7 * (index // len(authors))) + timedelta(days=7),
                   text=f"Отчёт {index}", version=1, submitted_at=NOW)
        for index in range(1000)
    ])
    started = time.perf_counter()
    with CaptureQueriesContext(connection) as captured:
        rows = list(reports.visible_reports(admin).filter(week_start=START).order_by("author__full_name", "pk"))
    elapsed = time.perf_counter() - started
    assert len(rows) == len(authors)
    assert len(captured.captured_queries) <= 4
    assert elapsed < 1.0, f"список отчётов занял {elapsed:.3f} с"


def test_report_list_constant_queries_small_and_large():
    admin = support.make_admin()

    def measure(count):
        authors = [support.make_employee() for _ in range(max(1, count))]
        WorkReport.objects.bulk_create([
            WorkReport(author=authors[index % len(authors)], week_start=START, week_end_exclusive=START + timedelta(days=7),
                       text=f"Текст {index}", version=1, submitted_at=NOW) for index in range(count)
        ])
        with CaptureQueriesContext(connection) as captured:
            list(reports.visible_reports(admin).filter(week_start=START))
        return len(captured.captured_queries)

    reports.visible_reports(admin).none()  # прогрев прав
    small = measure(5)
    large = measure(100)
    assert small == large