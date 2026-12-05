"""Срез 027: задачи cron стоп-листа и статистики (PLAN-027, T-27017/T-27029).

Проверка регистраций — разбором `config/cron.py` без запуска модуля; повторный запуск
самих задач идемпотентен.
"""
import ast
import datetime
from pathlib import Path

import pytest
from django.utils import timezone

from apps.core.tasks import purge_ip_rules, purge_search_stats
from tests import support
from tests.support import model

pytestmark = pytest.mark.django_db

CRON = Path(__file__).resolve().parent.parent / "config" / "cron.py"


def _names() -> set[str]:
    tree = ast.parse(CRON.read_text(encoding="utf-8"))
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "register":
            for keyword in node.keywords:
                if keyword.arg == "name" and isinstance(keyword.value, ast.Constant):
                    found.add(keyword.value.value)
    return found


def test_cron_registrations_present():
    names = _names()
    assert "purge_ip_rules" in names
    assert "purge_search_stats" in names


def test_purge_ip_rules_idempotent():
    admin = support.make_admin()
    model("core.IPRule").objects.create(address="203.0.113.1/32", created_by=admin,
                                       expires_at=timezone.now() - datetime.timedelta(minutes=1))
    assert purge_ip_rules() == 1
    assert purge_ip_rules() == 0


def test_purge_search_stats_uses_setting():
    settings = model("core.PortalSettings").objects.get()
    settings.search_stats_days = 30
    settings.save(update_fields=["search_stats_days"])
    stat = model("core.QueryStat").objects.create(phrase="старое", count=1,
                                                  last_seen=timezone.now() - datetime.timedelta(days=31))
    fresh = model("core.QueryStat").objects.create(phrase="новое", count=1, last_seen=timezone.now())
    assert purge_search_stats() == 1
    assert not model("core.QueryStat").objects.filter(pk=stat.pk).exists()
    assert model("core.QueryStat").objects.filter(pk=fresh.pk).exists()
