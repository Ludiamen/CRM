"""T-34009: журнал интеграции Zabbix (PLAN-034; FR-1210, NFR-870, NFR-872, NFR-873).

Действия `zabbix.settings_changed`, `zabbix.event_opened`, `zabbix.event_closed`,
`zabbix.event_duplicate`, `zabbix.event_rejected` и подписи `audit_labels`.
В записи — время, event id, хост, номер заявки, причина и адрес; без токена,
тела, подписи, ссылки с параметрами и персональных данных. Журнал только
дописывается.
"""
import hashlib
import json

import pytest
from django.test import Client

from apps.core.services import crypto
from apps.integrations.zabbix import audit_labels
from apps.integrations.zabbix.models import ZabbixSettings
from apps.integrations.zabbix.services import events as service
from apps.integrations.zabbix.services import settings as settings_service
from tests import support, support_org
from tests import support_servicedesk as sd
from tests.support import model

pytestmark = pytest.mark.django_db

URL = "/api/zabbix/events/"
IP = "10.1.2.3"
ACTIONS = (
    "zabbix.settings_changed", "zabbix.event_opened", "zabbix.event_closed",
    "zabbix.event_duplicate", "zabbix.event_rejected",
)


def _event(**overrides) -> dict:
    payload = {
        "event_id": "evt-1",
        "status": "PROBLEM",
        "host": "srv-01",
        "trigger": "Диск заполнен",
        "severity": "High",
        "occurred_at": "2026-12-08T10:15:00",
        "url": "https://zabbix.example.invalid/tr_events.php?eventid=evt-1&" + "secret" + "=***",
    }
    payload.update(overrides)
    return payload


def _queue(name: str = "Мониторинг", *, selected: bool = True):
    unit = support_org.make_unit(name)
    sd.make_queue(unit=unit)
    if selected:
        ZabbixSettings.objects.filter(pk=1).update(queue=unit)
    return unit


def _ingest(payload: dict | None = None):
    body = _event() if payload is None else payload
    return service.ingest(body, body_hash=hashlib.sha256(b"body").hexdigest(), address=IP)


def _rows(action: str):
    return list(model("core.AuditEvent").objects.filter(action=action).order_by("pk"))


def _dump(action: str) -> str:
    return json.dumps([(row.before, row.after, row.ip) for row in _rows(action)], ensure_ascii=False)


# --- подписи ------------------------------------------------------------------------------------------------------

def test_audit_labels_cover_actions_fields_and_object_types():
    """FR-1210: точка `audit_labels` знает все пять действий, поля и виды объектов."""
    labels = audit_labels.audit_labels()
    assert set(ACTIONS) <= set(labels["actions"])
    assert set(ACTIONS) == {code for code in labels["actions"] if code.startswith("zabbix.")}
    assert {"event_id", "host", "ticket", "reason", "address"} <= set(labels["fields"])
    assert {"zabbix.settings", "zabbix.event"} <= set(labels["object_types"])


def test_settings_changed_is_recorded_without_token():
    """FR-1210, NFR-870: изменение настройки журналируется без токена и хэша."""
    token = settings_service.issue_token(actor=support.make_admin())
    settings_service.update(enabled=False, queue=None, allowed_ips=["10.1.2.0/24"],
                            actor=support.make_admin(), ip=IP)
    rows = _rows("zabbix.settings_changed")
    assert rows
    dumped = _dump("zabbix.settings_changed")
    assert token not in dumped
    assert "token_hash" not in dumped


# --- открытие, повтор, закрытие -----------------------------------------------------------------------------------

def test_open_is_recorded_with_event_host_ticket_and_address():
    """FR-1210: `event_opened` содержит event id, хост, номер заявки и адрес."""
    _queue()
    _, ticket = _ingest()
    rows = _rows("zabbix.event_opened")
    assert len(rows) == 1
    after = rows[0].after
    assert after == {"event_id": "evt-1", "host": "srv-01", "address": IP, "ticket": ticket.number}
    assert rows[0].object_type == "zabbix.event" and rows[0].object_id == "evt-1"


def test_open_record_has_no_body_link_trigger_or_requester():
    """NFR-872, NFR-873: в записи нет тела, триггера, ссылки с параметрами и адреса заявителя."""
    _queue()
    _ingest()
    dumped = _dump("zabbix.event_opened")
    assert "Диск заполнен" not in dumped
    assert "zabbix.example.invalid" not in dumped
    assert "eventid" not in dumped
    assert "zabbix@example.invalid" not in dumped
    assert "***" not in dumped


def test_duplicate_is_recorded_once_per_repeat():
    """FR-1207, FR-1210: повтор даёт `event_duplicate`, заявок по-прежнему одна."""
    _queue()
    _, ticket = _ingest()
    _ingest(_event(trigger="Другой текст"))
    rows = _rows("zabbix.event_duplicate")
    assert len(rows) == 1
    assert rows[0].after["event_id"] == "evt-1"
    assert rows[0].after["ticket"] == ticket.number
    assert model("servicedesk.Ticket").objects.count() == 1


def test_close_is_recorded_after_system_closing():
    """FR-1208, FR-1210: `event_closed` содержит event id, хост и номер закрытой заявки."""
    _queue()
    _, ticket = _ingest()
    _ingest(_event(status="RESOLVED"))
    rows = _rows("zabbix.event_closed")
    assert len(rows) == 1
    assert rows[0].after == {"event_id": "evt-1", "host": "srv-01", "address": IP, "ticket": ticket.number}
    assert model("core.AuditEvent").objects.filter(
        action="ticket.closed", object_type="ticket", object_id=str(ticket.number)).exists()


def test_queue_missing_is_rejected_with_reason():
    """FR-1209, FR-1210: нет очереди — `event_rejected` с причиной `queue_missing`, без заявки."""
    with pytest.raises(service.IngestUnavailable):
        _ingest()
    rows = _rows("zabbix.event_rejected")
    assert len(rows) == 1
    assert rows[0].after["reason"] == "queue_missing"
    assert rows[0].after["event_id"] == "evt-1"
    assert rows[0].after["address"] == IP


def test_bad_request_via_webhook_is_recorded_without_body_or_link():
    """FR-1210, NFR-868: отказ 400 пишет `bad_request` и event id, но не тело и не ссылку."""
    token = settings_service.issue_token(actor=support.make_admin())
    ZabbixSettings.objects.filter(pk=1).update(
        enabled=True, allowed_ips=[f"{IP}/32"], token_hash=crypto.link_token_hash(token))
    payload = _event(trigger="", url="https://zabbix.example.invalid/secret" + "?" + "token" + "=***")
    response = Client(REMOTE_ADDR=IP).post(
        URL, data=json.dumps(payload), content_type="application/json", HTTP_AUTHORIZATION=f"Bearer {token}")
    assert response.status_code == 400
    rows = _rows("zabbix.event_rejected")
    assert len(rows) == 1 and rows[0].after["reason"] == "bad_request"
    assert rows[0].after["event_id"] == "evt-1"
    dumped = json.dumps(rows[0].after, ensure_ascii=False)
    assert "secret" not in dumped and "https://" not in dumped and "token=" not in dumped
    assert token not in dumped


# --- только дописывание -------------------------------------------------------------------------------------------

def test_journal_rows_are_not_rewritten_by_later_events():
    """NFR-872: прежние записи остаются прежними — журнал только пополняется."""
    _queue()
    _ingest()
    before = [(row.pk, row.action, row.after) for row in model("core.AuditEvent").objects.order_by("pk")]
    _ingest(_event(event_id="evt-2"))
    after = [(row.pk, row.action, row.after) for row in model("core.AuditEvent").objects.order_by("pk")]
    assert after[:len(before)] == before