"""T-34005: разбор и проверка тела события Zabbix (PLAN-034; FR-1204, NFR-868, NFR-873).

Объект JSON: обязательные `event_id` 1–128, `status` `PROBLEM`/`RESOLVED`, `host`
1–255, `trigger` 1–1000, `severity` (Disaster/High → «Высокая», Average →
«Средняя», Warning/Information/Info → «Низкая»), `occurred_at` ISO-8601 без
смещения (московское); необязательный `url` только http/https без логина и
пароля. Неизвестные поля игнорируются; `payload_hash` — SHA-256 тела. Отказ — 400
и `zabbix.event_rejected` с причиной `bad_request` и известным event_id, без тела
и ссылки.
"""
import hashlib
import json

import pytest
from django.utils import timezone

from apps.integrations.zabbix.services import events as service
from tests import support
from tests.support import model

pytestmark = pytest.mark.django_db


def _event(**overrides) -> dict:
    payload = {
        "event_id": "evt-1",
        "status": "PROBLEM",
        "host": "srv-01",
        "trigger": "Диск заполнен",
        "severity": "Average",
        "occurred_at": "2026-12-08T10:15:00",
    }
    payload.update(overrides)
    return payload


def _parse(**overrides) -> dict:
    return service.parse(_event(**overrides))


# --- обязательные поля -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["event_id", "status", "host", "trigger", "severity", "occurred_at"])
def test_missing_required_field_is_rejected(name):
    """FR-1204: без обязательного поля — отказ."""
    payload = _event()
    payload.pop(name)
    with pytest.raises(service.ZabbixEventError):
        service.parse(payload)


@pytest.mark.parametrize("name", ["event_id", "status", "host", "trigger", "severity", "occurred_at"])
def test_empty_required_field_is_rejected(name):
    """FR-1204: пустое обязательное значение — отказ."""
    with pytest.raises(service.ZabbixEventError):
        _parse(**{name: ""})


@pytest.mark.parametrize("name,limit", [
    ("event_id", 128), ("host", 255), ("trigger", 1000)])
def test_text_limits(name, limit):
    """FR-1204: границы длин; значение ровно по границе принимается."""
    assert _parse(**{name: "я" * limit})[name] == "я" * limit
    with pytest.raises(service.ZabbixEventError):
        _parse(**{name: "я" * (limit + 1)})


@pytest.mark.parametrize("name,value", [
    ("event_id", 123), ("host", ["srv"]), ("trigger", None), ("status", 1)])
def test_wrong_types_are_rejected(name, value):
    """FR-1204: поля-строки не принимаются числами, списками и `None`."""
    with pytest.raises(service.ZabbixEventError):
        _parse(**{name: value})


@pytest.mark.parametrize("status", ["PROBLEM", "RESOLVED"])
def test_status_values(status):
    """FR-1204: допустимы ровно `PROBLEM` и `RESOLVED`."""
    assert _parse(status=status)["status"] == status


@pytest.mark.parametrize("status", ["problem", "Resolved", "OPEN", "OK", ""])
def test_unknown_status_is_rejected(status):
    """FR-1204: иной статус — отказ."""
    with pytest.raises(service.ZabbixEventError):
        _parse(status=status)


# --- важность ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("value,expected", [
    ("Disaster", "Высокая"), ("High", "Высокая"),
    ("Average", "Средняя"),
    ("Warning", "Низкая"), ("Information", "Низкая"), ("Info", "Низкая"),
    ("disaster", "Высокая"), ("HIGH", "Высокая"), ("average", "Средняя"),
    ("information", "Низкая"), ("info", "Низкая"), (" warning ", "Низкая"),
])
def test_severity_map_and_case(value, expected):
    """FR-1204: карта важности, регистр не важен; результат — по-русски."""
    assert _parse(severity=value)["severity"] == expected


@pytest.mark.parametrize("value", ["Critical", "Ok", "0", "", None, 5])
def test_unknown_severity_is_rejected(value):
    """FR-1204: неизвестная важность — отказ."""
    with pytest.raises(service.ZabbixEventError):
        _parse(severity=value)


# --- occurred_at ------------------------------------------------------------------------------------------------

def test_occurred_at_naive_is_moscow_time():
    """FR-1204: время без смещения считается московским (UTC+3)."""
    moment = _parse(occurred_at="2026-12-08T10:15:00")["occurred_at"]
    assert timezone.is_aware(moment)
    assert moment.utcoffset().total_seconds() == 3 * 3600
    assert (moment.year, moment.month, moment.day, moment.hour, moment.minute) == (2026, 12, 8, 10, 15)


def test_occurred_at_accepts_microseconds():
    """FR-1204: ISO-8601 с долями секунды — допустимо."""
    moment = _parse(occurred_at="2026-12-08T10:15:00.123456")["occurred_at"]
    assert moment.microsecond == 123456


@pytest.mark.parametrize("value", [
    "2026-12-08T10:15:00+03:00", "2026-12-08T10:15:00Z", "2026-12-08T07:15:00-00:00",
    "2026-12-08", "10:15:00", "вчера", "", None, 1700000000])
def test_occurred_at_with_offset_or_bad_value_is_rejected(value):
    """FR-1204: смещение, дата без времени и мусор — отказ."""
    with pytest.raises(service.ZabbixEventError):
        _parse(occurred_at=value)


# --- url --------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("value", [
    "https://zabbix.example.invalid/tr_events.php?eventid=1",
    "http://zabbix.example.invalid/event/1",
])
def test_url_accepts_http_and_https(value):
    """FR-1204: ссылка только http/https."""
    assert _parse(url=value)["url"] == value


@pytest.mark.parametrize("value", [
    "ftp://zabbix.example.invalid/1", "javascript:alert(1)", "//zabbix.example.invalid/1",
    "https://" + "user" + ":" + "secret" + "@zabbix.example.invalid/1", "https://" + "user" + "@zabbix.example.invalid/1",
    "not a url", "https://" + "a" * 1000])
def test_url_rejects_other_schemes_credentials_and_long_values(value):
    """FR-1204, NFR-873: чужая схема, учётные данные и значение длиннее 1000 — отказ."""
    with pytest.raises(service.ZabbixEventError):
        _parse(url=value)


def test_url_is_optional():
    """FR-1204: без ссылки событие принимается; `None` и пустая строка — нет ссылки."""
    assert _parse()["url"] is None
    assert _parse(url=None)["url"] is None
    assert _parse(url="")["url"] is None


# --- неизвестные поля и хэш -------------------------------------------------------------------------------------

def test_unknown_fields_are_ignored():
    """FR-1204: лишние поля не мешают и не попадают в результат."""
    parsed = _parse(extra="лишнее", description="описание", tags=[{"tag": "env"}])
    assert set(parsed) == {"event_id", "status", "host", "trigger", "severity", "occurred_at", "url"}


def test_payload_hash_is_sha256_of_body():
    """NFR-868: `payload_hash` — SHA-256 исходного тела, иначе не совпадёт."""
    body = json.dumps(_event(), ensure_ascii=False).encode()
    assert service.payload_hash(body) == hashlib.sha256(body).hexdigest()


def test_known_event_id_only_for_usable_string():
    """FR-1210: в журнал попадает только пригодный `event_id`, без прочих полей."""
    assert service.known_event_id({"event_id": "evt-1"}) == "evt-1"
    assert service.known_event_id({"event_id": "я" * 128}) == "я" * 128
    assert service.known_event_id({"event_id": "я" * 129}) is None
    assert service.known_event_id({"event_id": ""}) is None
    assert service.known_event_id({"event_id": 7}) is None
    assert service.known_event_id({}) is None
    assert service.known_event_id(None) is None


# --- журнал отказа через маршрут --------------------------------------------------------------------------------

URL = "/api/zabbix/events/"


def _configure():
    from apps.core.services import crypto
    from apps.integrations.zabbix.models import ZabbixSettings
    from apps.integrations.zabbix.services import settings as settings_service
    from tests import support_org
    from tests import support_servicedesk as sd

    unit = support_org.make_unit("Мониторинг")
    sd.make_queue(unit=unit)
    token = settings_service.issue_token(actor=support.make_admin())
    ZabbixSettings.objects.filter(pk=1).update(enabled=True, allowed_ips=["10.1.2.0/24"],
                                               queue=unit, token_hash=crypto.link_token_hash(token))
    return token


def _post(token, payload, *, raw=None):
    client = support.make_client(ip="10.1.2.3")
    body = raw if raw is not None else json.dumps(payload, ensure_ascii=False)
    return client.post(URL, data=body, content_type="application/json", HTTP_AUTHORIZATION=f"Bearer {token}")


def _rejected():
    return list(model("core.AuditEvent").objects.filter(action="zabbix.event_rejected").values_list("after", flat=True))


def test_rejection_is_audited_with_known_event_id_without_body_or_link():
    """FR-1210, NFR-868: отказ 400 пишет причину и event_id; тела и ссылки в записи нет."""
    token = _configure()
    response = _post(token, _event(trigger="", url="https://zabbix.example.invalid/secret" + "?" + "token" + "=***"))
    assert response.status_code == 400
    rows = _rejected()
    assert len(rows) == 1 and rows[0]["reason"] == "bad_request" and rows[0]["event_id"] == "evt-1"
    dumped = json.dumps(rows[0], ensure_ascii=False)
    assert "secret" not in dumped and "https://" not in dumped and "Диск заполнен" not in dumped


def test_rejection_without_usable_event_id_logs_null():
    """FR-1210: если event_id непригоден, запись всё равно есть, но без значения."""
    token = _configure()
    payload = _event()
    payload.pop("event_id")
    assert _post(token, payload).status_code == 400
    rows = _rejected()
    assert len(rows) == 1 and rows[0]["event_id"] is None


def test_valid_event_writes_no_rejection():
    """FR-1210: принятое событие не пополняет журнал отказов."""
    token = _configure()
    assert _post(token, _event()).status_code == 200
    assert _rejected() == []