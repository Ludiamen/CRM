"""T-34002: служба настроек Zabbix — канонизация адресов, включение, очередь и токен (PLAN-034; FR-1202, NFR-870, NFR-871).

Строка одна (`pk=1`). Токен — 32 случайных байта, в базе только SHA-256, открытое
значение возвращается один раз и не попадает в журнал. Включение требует токена и
непустого списка адресов; очередь должна быть отмечена очередью сервис-деска.
"""
import hashlib

import pytest

from apps.integrations.zabbix.models import ZabbixSettings
from apps.integrations.zabbix.services import settings as service
from apps.core.services import ip_rules
from tests import support
from tests import support_org
from tests import support_servicedesk as sd
from tests.support import model

pytestmark = pytest.mark.django_db


def _row():
    return ZabbixSettings.objects.get(pk=1)


def _admin():
    return support.make_admin()


def _queue(name="Мониторинг"):
    return sd.make_queue(support_org.make_unit(name))


def _audit():
    return list(model("core.AuditEvent").objects.filter(action="zabbix.settings_changed").order_by("pk")
                .values_list("before", "after"))


# --- канонизация адресов ----------------------------------------------------------------------------------------

def test_parse_allowlist_canonicalises_and_deduplicates():
    """NFR-871: одиночный адрес — `/32`/`/128`, сети канонические, дубликаты убраны с сохранением порядка."""
    assert service.parse_allowlist("10.1.2.3") == ["10.1.2.3/32"]
    assert service.parse_allowlist("2001:db8::1") == ["2001:db8::1/128"]
    assert service.parse_allowlist("10.0.0.0/8, 10.1.2.3\n2001:db8::1; 10.1.2.3/32") == [
        "10.0.0.0/8", "10.1.2.3/32", "2001:db8::1/128"]
    assert service.parse_allowlist(["10.1.2.3", "10.1.2.3/32", ""]) == ["10.1.2.3/32"]
    assert service.parse_allowlist(None) == []


def test_parse_allowlist_rejects_bad_address():
    """NFR-871: неверный адрес — отказ `bad_ip` с полем формы, список не сохраняется."""
    with pytest.raises(service.ZabbixSettingsError) as error:
        service.parse_allowlist("не-адрес")
    assert error.value.code == "bad_ip" and error.value.field == "allowed_ips"
    with pytest.raises(ip_rules.IPRuleError):
        ip_rules.parse_address("300.1.1.1")


# --- сохранение настроек ----------------------------------------------------------------------------------------

def test_update_saves_fields_actor_and_audits_changes():
    """FR-1202, NFR-870: сохранение включённости, очереди и адресов; журнал без токена."""
    actor = _admin()
    queue = _queue()
    service.issue_token(actor=actor)
    row = service.update(enabled=True, queue=queue.unit, allowed_ips=["10.1.2.3", "10.0.0.0/8"], actor=actor)
    assert row.enabled is True
    assert row.queue_id == queue.unit_id
    assert row.allowed_ips == ["10.1.2.3/32", "10.0.0.0/8"]
    row.refresh_from_db()
    assert row.updated_by_id == actor.pk
    before, after = _audit()[-1]
    assert after["enabled"] is True and after["queue_id"] == queue.unit_id
    assert after["allowed_ips"] == ["10.1.2.3/32", "10.0.0.0/8"]
    assert "token" not in " ".join(str(part) for part in (before, after)).lower()


def test_update_requires_token_to_enable():
    """FR-1202: без токена включение отклоняется, строка не меняется."""
    with pytest.raises(service.ZabbixSettingsError) as error:
        service.update(enabled=True, queue=None, allowed_ips=["10.1.2.3"], actor=_admin())
    assert error.value.code == "issue_first" and error.value.field == "enabled"
    assert _row().enabled is False


def test_update_requires_non_empty_address_list_to_enable():
    """FR-1202, NFR-871: с токеном, но пустым списком включение отклоняется."""
    actor = _admin()
    service.issue_token(actor=actor)
    with pytest.raises(service.ZabbixSettingsError) as error:
        service.update(enabled=True, queue=None, allowed_ips=[], actor=actor)
    assert error.value.code == "ips_required" and error.value.field == "allowed_ips"
    assert _row().enabled is False


def test_update_rejects_unmarked_queue_and_bad_address():
    """FR-1202: очередь — только отмеченный узел; неверный адрес — `bad_ip`; строка прежняя."""
    actor = _admin()
    unit = support_org.make_unit("Не очередь")
    with pytest.raises(service.ZabbixSettingsError) as error:
        service.update(enabled=False, queue=unit, allowed_ips=[], actor=actor)
    assert error.value.code == "not_queue" and error.value.field == "queue"
    with pytest.raises(service.ZabbixSettingsError) as error:
        service.update(enabled=False, queue=None, allowed_ips=["10.1.2.300"], actor=actor)
    assert error.value.code == "bad_ip"
    assert _row().queue_id is None and _row().allowed_ips == []


def test_update_allows_empty_queue_and_disabled_empty_list():
    """FR-1202: очередь можно не выбирать: тогда действует отмеченная «Мониторинг»."""
    row = service.update(enabled=False, queue=None, allowed_ips=[], actor=_admin())
    assert row.queue_id is None and row.allowed_ips == [] and row.enabled is False


# --- токен ------------------------------------------------------------------------------------------------------

def test_issue_token_returns_once_and_stores_only_sha256():
    """FR-1202, NFR-870: 32 случайных байта, в базе SHA-256; журнал без открытого значения."""
    token = service.issue_token(actor=_admin())
    assert len(token) >= 43, "32 байта secrets.token_urlsafe(32) дают не короче 43 знаков"
    assert _row().token_hash == hashlib.sha256(token.encode()).hexdigest()
    assert token not in str(_audit())
    assert token not in str(_row().__dict__)


def test_issue_token_twice_requires_rotation():
    """FR-1202: повторный выпуск при существующем токене — отказ, нужна смена."""
    actor = _admin()
    service.issue_token(actor=actor)
    with pytest.raises(service.ZabbixSettingsError) as error:
        service.issue_token(actor=actor)
    assert error.value.code == "already_issued"


def test_rotate_token_invalidates_previous_and_revoke_clears_hash():
    """FR-1202, NFR-870: смена сразу гасит прежний токен, отзыв очищает хэш, повторный отзыв безвреден."""
    actor = _admin()
    first = service.issue_token(actor=actor)
    first_hash = _row().token_hash
    second = service.rotate_token(actor=actor)
    assert second != first
    assert _row().token_hash == hashlib.sha256(second.encode()).hexdigest() != first_hash
    assert first not in str(_audit()) and second not in str(_audit())

    service.revoke_token(actor=actor)
    assert _row().token_hash is None
    service.revoke_token(actor=actor)
    assert _row().token_hash is None


def test_is_configured_requires_enabled_token_and_addresses():
    """FR-1202: готова к приёму только включённая настройка с токеном и непустым списком."""
    actor = _admin()
    assert service.is_configured() is False
    service.issue_token(actor=actor)
    assert service.is_configured() is False
    service.update(enabled=True, queue=None, allowed_ips=["10.1.2.3"], actor=actor)
    assert service.is_configured() is True
    service.update(enabled=False, queue=None, allowed_ips=[], actor=actor)
    assert service.is_configured() is False


# --- очередь ----------------------------------------------------------------------------------------------------

def test_queue_unit_id_prefers_setting_then_monitoring_name():
    """FR-1206: очередь из настройки, иначе отмеченный узел «Мониторинг» без учёта регистра."""
    actor = _admin()
    assert service.queue_unit_id() is None

    monitoring = _queue("МОНИТОРИНГ")
    assert service.queue_unit_id() == monitoring.unit_id

    other = _queue("Другая очередь")
    service.update(enabled=False, queue=other.unit, allowed_ips=[], actor=actor)
    assert service.queue_unit_id() == other.unit_id