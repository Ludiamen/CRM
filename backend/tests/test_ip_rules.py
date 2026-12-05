"""Срез 027: служба стоп-листа IP (PLAN-027, T-27014/T-27017; FR-1087…FR-1089)."""
import datetime

import pytest
from django.utils import timezone

from apps.core.services import ip_rules
from tests import support
from tests.support import model

pytestmark = pytest.mark.django_db


def test_parse_and_create_normalizes_network():
    admin = support.make_admin()
    rule = ip_rules.create(address="203.0.113.10", comment="перебор", actor=admin)
    assert rule.address == "203.0.113.10/32"
    assert ip_rules.matches("203.0.113.10") and not ip_rules.matches("203.0.113.11")
    assert ip_rules.matches("::1") is False
    with pytest.raises(ip_rules.IPRuleError):
        ip_rules.create(address="не адрес", actor=admin)
    with pytest.raises(ip_rules.IPRuleError):
        ip_rules.create(address="203.0.113.10", actor=admin)
    event = model("core.AuditEvent").objects.get(action="ip_rule.created")
    assert event.after["address"] == "203.0.113.10/32" and "перебор" in str(event.after)


def test_cidr_ipv6_expiry_and_purge(django_capture_on_commit_callbacks):
    admin = support.make_admin()
    with django_capture_on_commit_callbacks(execute=True):
        ip_rules.create(address="10.0.0.0/8", actor=admin)
        ip_rules.create(address="2001:db8::/32", actor=admin,
                        expires_at=timezone.now() - datetime.timedelta(minutes=1))
    assert ip_rules.matches("10.5.6.7") and ip_rules.matches("2001:db8::1") is False
    assert ip_rules.purge_expired() == 1
    assert ip_rules.matches("10.5.6.7")


def test_self_matches_warns_about_own_address():
    assert ip_rules.self_matches("10.0.0.0/8", "10.1.2.3")
    assert not ip_rules.self_matches("10.0.0.0/8", "192.0.2.1")
    assert not ip_rules.self_matches("10.0.0.0/8", "")


def test_middleware_blocks_portal_before_views(django_capture_on_commit_callbacks):
    """FR-1088: закрытый адрес получает 403 на входе и на странице, причина не раскрывается."""
    admin = support.make_admin()
    with django_capture_on_commit_callbacks(execute=True):
        ip_rules.create(address="203.0.113.77", comment="секретная причина", actor=admin)
    blocked = support.make_client(ip="203.0.113.77")
    for path in ("/login/", "/me/", "/"):
        response = blocked.get(path)
        assert response.status_code == 403 and "секретная причина" not in response.content.decode()
    open_client = support.make_client(ip="203.0.113.78")
    assert open_client.get("/login/").status_code != 403


def test_stop_list_page_and_self_warning(django_capture_on_commit_callbacks):
    """FR-1087, FR-1089: страница под правом, добавление, предупреждение о своём адресе, удаление, журнал."""
    admin = support.make_admin()
    client = support.logged_in(admin, ip="10.9.8.7")
    assert client.get("/settings/security/ip/").status_code == 200
    with django_capture_on_commit_callbacks(execute=True):
        response = client.post("/settings/security/ip/", {"action": "add", "address": "203.0.113.90",
                                                          "comment": "перебор"})
    assert response.status_code == 302
    rule = model("core.IPRule").objects.get(address="203.0.113.90/32")
    assert rule.comment == "перебор"
    assert model("core.AuditEvent").objects.filter(action="ip_rule.created").exists()
    # свой адрес без подтверждения не закрывается
    response = client.post("/settings/security/ip/", {"action": "add", "address": "10.9.8.0/24"})
    assert response.status_code == 200 and "накрывает ваш текущий адрес" in response.content.decode()
    assert not model("core.IPRule").objects.filter(address="10.9.8.0/24").exists()
    with django_capture_on_commit_callbacks(execute=True):
        client.post("/settings/security/ip/", {"action": "add", "address": "10.9.8.0/24", "confirm": "1"})
    assert model("core.IPRule").objects.filter(address="10.9.8.0/24").exists()
    # свой адрес закрыт: с него страница уже недоступна, снимаем правило с другого адреса
    assert client.get("/settings/security/ip/").status_code == 403
    outside = support.logged_in(admin, ip="192.0.2.5")
    with django_capture_on_commit_callbacks(execute=True):
        outside.post("/settings/security/ip/", {"action": "remove", "rule_id": rule.pk})
    assert not model("core.IPRule").objects.filter(pk=rule.pk).exists()


def test_employee_cannot_open_stop_list():
    employee = support.make_employee()
    assert support.logged_in(employee).get("/settings/security/ip/").status_code == 403