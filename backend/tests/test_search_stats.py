"""Срез 027: обезличенная статистика поиска (PLAN-027, T-27027/T-27029; FR-1098…FR-1101)."""
import datetime

import pytest
from django.utils import timezone

from apps.core.services import search_stats
from tests.support import model

pytestmark = pytest.mark.django_db


def test_normalize_and_record():
    assert search_stats.normalize("  Принтер   X  ") == "принтер x"
    assert len(search_stats.normalize("я" * 300)) == 200
    search_stats.record("Принтер X", zero_result=False)
    search_stats.record(" принтер   x ", zero_result=True)
    stat = model("core.QueryStat").objects.get()
    assert stat.phrase == "принтер x" and stat.count == 2 and stat.zero_count == 1
    search_stats.record("   ", zero_result=True)
    assert model("core.QueryStat").objects.count() == 1


def test_report_filters_and_order():
    search_stats.record("редкий", zero_result=True)
    search_stats.record("частый", zero_result=False)
    search_stats.record("частый", zero_result=False)
    rows = search_stats.report(order="count")
    assert [row.phrase for row in rows] == ["частый", "редкий"]
    zero = search_stats.report(zero_only=True)
    assert [row.phrase for row in zero] == ["редкий"]
    today = timezone.localdate()
    assert search_stats.report(since=today, until=today)
    assert not search_stats.report(since=today + datetime.timedelta(days=1))


def test_purge_is_idempotent():
    search_stats.record("старое", zero_result=False)
    stat = model("core.QueryStat").objects.get()
    stat.last_seen = timezone.now() - datetime.timedelta(days=100)
    stat.save(update_fields=["last_seen"])
    assert search_stats.purge(90) == 1
    assert search_stats.purge(90) == 0
    assert not model("core.QueryStat").objects.exists()