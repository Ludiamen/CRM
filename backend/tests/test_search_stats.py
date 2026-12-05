"""Срез 027: обезличенная статистика поиска (PLAN-027, T-27027/T-27029; FR-1098…FR-1101)."""
import datetime

import pytest
from django.utils import timezone

from apps.core.services import search_stats
from tests import support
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

def test_results_page_records_only_full_searches():
    """FR-1098: счётчик растёт на странице результатов, но не на окне, числе и «ещё»."""
    user = support.make_with_permissions("staff.view")
    support.make_employee(full_name="Уникальный Поиск")
    client = support.logged_in(user)
    assert client.get("/search/?q=Уникальный").status_code == 200
    stat = model("core.QueryStat").objects.get(phrase="уникальный")
    assert stat.count == 1 and stat.zero_count == 0
    client.get("/search/popup/?q=Уникальный")
    client.get("/search/count/?q=Уникальный&group=staff")
    client.get("/search/more/?q=Уникальный&group=staff&offset=20")
    assert model("core.QueryStat").objects.get(phrase="уникальный").count == 1
    client.get("/search/?q=нетничего")
    assert model("core.QueryStat").objects.get(phrase="нетничего").zero_count == 1


def test_stats_page_permission_filters_and_csv():
    """FR-1100: страница под settings.portal, фильтр без результата, CSV с защитой от формул и без ПДн."""
    employee = support.make_employee()
    assert support.logged_in(employee).get("/settings/search-stats/").status_code == 403
    search_stats.record("=cmd", zero_result=True)
    search_stats.record("обычный", zero_result=False)
    admin = support.make_admin()
    client = support.logged_in(admin)
    page = client.get("/settings/search-stats/?zero=1")
    assert page.status_code == 200
    html = page.content.decode()
    assert "=cmd" in html and "обычный" not in html
    csv_response = client.get("/settings/search-stats/?format=csv")
    assert csv_response.status_code == 200 and csv_response["Content-Type"].startswith("text/csv")
    text = csv_response.content.decode("utf-8-sig")
    assert "'=cmd" in text and "Сотрудник" not in text


def test_search_stats_days_setting_and_validation():
    """FR-1101: срок меняется на странице портала в границах 30–365 и попадает в журнал."""
    admin = support.make_admin()
    client = support.logged_in(admin)
    response = client.post("/settings/portal/", {"name": "Портал ИТ-отдела", "search_stats_days": "120"})
    assert response.status_code == 302
    assert model("core.PortalSettings").objects.get().search_stats_days == 120
    response = client.post("/settings/portal/", {"name": "Портал ИТ-отдела", "search_stats_days": "20"})
    assert response.status_code == 200 and "от 30 до 365" in response.content.decode()
    assert model("core.PortalSettings").objects.get().search_stats_days == 120



def test_hints_do_not_record():
    """FR-1098: подсказки «коротко/длинно» счётчик не увеличивают."""
    user = support.make_with_permissions("staff.view")
    client = support.logged_in(user)
    client.get("/search/?q=a")
    client.get("/search/?q=" + "я" * 201)
    assert model("core.QueryStat").objects.count() == 0


def test_stats_days_setting_is_audited():
    """FR-1101: изменение срока хранения статистики попадает в журнал."""
    admin = support.make_admin()
    client = support.logged_in(admin)
    client.post("/settings/portal/", {"name": "Портал ИТ-отдела", "search_stats_days": "100"})
    event = model("core.AuditEvent").objects.filter(action="portal_settings.updated").last()
    assert event is not None and event.after["search_stats_days"] == 100

