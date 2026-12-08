"""T-34008: жизненный цикл события Zabbix (PLAN-034; FR-1205…FR-1209, NFR-866, NFR-867).

PROBLEM с новым `event_id` в одной транзакции создаёт строку события и заявку;
повтор — `duplicate` без второй заявки; RESOLVED известного события с открытой
заявкой закрывает её решением «Восстановлено Zabbix» в системном режиме;
RESOLVED без события и по закрытой заявке — `ignored` без изменений; новый
PROBLEM после закрытия создаёт новую заявку с `previous`; без очереди — 503
`queue_missing` без строки и заявки; идемпотентность держится на уникальном
`event_id`, откат не оставляет частичных строк.
"""
import hashlib
import json
from zoneinfo import ZoneInfo

import pytest
from django.test import Client

from apps.integrations.zabbix.models import ZabbixEvent, ZabbixSettings
from apps.integrations.zabbix.services import events as service
from apps.integrations.zabbix.services import settings as settings_service
from apps.servicedesk.services import closing, dictionaries
from apps.servicedesk.services.errors import ServiceDeskError
from tests import support, support_org
from tests import support_servicedesk as sd
from tests.support import model
from tests.support_mail import mail_jobs

pytestmark = pytest.mark.django_db

URL = "/api/zabbix/events/"
IP = "10.1.2.3"
RESOLUTION = "Восстановлено Zabbix"


def _event(**overrides) -> dict:
    payload = {
        "event_id": "evt-1",
        "status": "PROBLEM",
        "host": "srv-01",
        "trigger": "Диск заполнен",
        "severity": "High",
        "occurred_at": "2026-12-08T10:15:00",
        "url": "https://zabbix.example.invalid/tr_events.php?eventid=evt-1",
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


def _events():
    return ZabbixEvent.objects.order_by("pk")


def _audit(action: str):
    return list(model("core.AuditEvent").objects.filter(action=action).order_by("pk").values_list("after", flat=True))


def _member(unit):
    user = support.make_employee()
    support_org.make_member(user, unit)
    return user


# --- PROBLEM ------------------------------------------------------------------------------------------------------

def test_problem_creates_event_and_ticket_in_one_transaction(django_capture_on_commit_callbacks):
    """FR-1205, FR-1207: строка события `problem/opened` и заявка; писем нет."""
    _queue()
    with django_capture_on_commit_callbacks(execute=True):
        result, ticket = _ingest()

    assert result == "opened"
    row = _events().get()
    assert (row.event_id, row.state, row.result) == ("evt-1", "problem", "opened")
    assert row.host == "srv-01" and row.trigger == "Диск заполнен" and row.severity == "high"
    local = row.occurred_at.astimezone(ZoneInfo("Europe/Moscow"))
    assert (local.hour, local.minute) == (10, 15)
    assert row.ticket_id == ticket.pk
    assert row.payload_hash == hashlib.sha256(b"body").hexdigest()
    assert sd.ticket_mails(ticket) == [] and mail_jobs() == []


def test_duplicate_event_id_does_not_create_second_ticket():
    """FR-1207: повтор того же `event_id` — `duplicate`, число заявок и строк не растёт."""
    _queue()
    _, first = _ingest()
    result, ticket = _ingest(_event(trigger="Другой текст", severity="Warning"))

    assert result == "duplicate"
    assert ticket.pk == first.pk
    assert model("servicedesk.Ticket").objects.count() == 1
    assert _events().count() == 1
    assert _events().get().trigger == "Диск заполнен"


# --- RESOLVED -----------------------------------------------------------------------------------------------------

def test_resolved_closes_open_ticket_in_system_mode(django_capture_on_commit_callbacks):
    """FR-1208: системное закрытие — без сотрудника, первый статус формы, цикл SLA автоматический."""
    _queue()
    level = sd.make_level()
    sd.bind_level(level, priority=model("servicedesk.Priority").objects.get(name="Высокая"))
    with django_capture_on_commit_callbacks(execute=True):
        _, ticket = _ingest()

    result, closed = _ingest(_event(status="RESOLVED"))

    assert result == "closed" and closed.pk == ticket.pk
    ticket.refresh_from_db()
    assert ticket.kind == "closed" and ticket.closed_by_id is None
    assert ticket.resolution == RESOLUTION
    assert ticket.status_id == dictionaries.closing_statuses()[0].pk
    cycle = ticket.sla_cycles.get(is_current=True)
    assert cycle.closed_kind == "autoclosed"
    assert ticket.entries.filter(kind="event", event="closed").exists()
    assert ticket.entries.filter(kind="event", event="status_changed").exists()
    assert model("servicedesk.TicketRating").objects.filter(ticket=ticket).count() == 0
    row = _events().get()
    assert (row.state, row.result) == ("resolved", "closed")
    assert sd.ticket_mails(ticket) == [] and mail_jobs() == []


def test_resolved_unknown_event_is_ignored_without_rows():
    """FR-1209: RESOLVED без известного события — `ignored`, строки и заявки нет."""
    _queue()
    result, ticket = _ingest(_event(status="RESOLVED"))
    assert result == "ignored" and ticket is None
    assert _events().count() == 0
    assert model("servicedesk.Ticket").objects.count() == 0


def test_resolved_after_manual_close_is_ignored_and_row_unchanged():
    """FR-1209: вручную закрытая заявка не переоткрывается; строка события не меняется."""
    unit = _queue()
    _, ticket = _ingest()
    closing.close(ticket, dictionaries.closing_statuses()[0], "Сделано", actor=_member(unit))
    before = _events().values("state", "result", "ticket_id").get()

    result, closed = _ingest(_event(status="RESOLVED"))

    assert result == "ignored" and closed is None
    ticket.refresh_from_db()
    assert ticket.kind == "closed" and ticket.resolution == "Сделано"
    assert _events().values("state", "result", "ticket_id").get() == before


def test_new_problem_after_close_creates_new_ticket_with_previous():
    """FR-1209: новый PROBLEM после закрытия — новая заявка, `previous` на последнюю по паре."""
    _queue()
    _, first = _ingest()
    _ingest(_event(status="RESOLVED"))
    result, second = _ingest(_event(event_id="evt-2"))
    assert result == "opened"
    assert second.pk != first.pk
    assert second.previous_id == first.pk
    assert _events().count() == 2


# --- нет очереди --------------------------------------------------------------------------------------------------

def test_missing_queue_is_unavailable_without_rows():
    """FR-1206, FR-1209: нет настройки и очереди «Мониторинг» — `queue_missing`, строки и заявки нет."""
    with pytest.raises(service.IngestUnavailable) as caught:
        _ingest()
    assert caught.value.code == "queue_missing"
    assert _events().count() == 0
    assert model("servicedesk.Ticket").objects.count() == 0
    reasons = [row["reason"] for row in _audit("zabbix.event_rejected")]
    assert reasons == ["queue_missing"]


def test_webhook_returns_503_queue_missing():
    """FR-1209: webhook отвечает 503 `queue_missing`; строка и заявка не появляются."""
    token = settings_service.issue_token(actor=support.make_admin())
    from apps.core.services import crypto

    ZabbixSettings.objects.filter(pk=1).update(
        enabled=True, allowed_ips=[f"{IP}/32"], token_hash=crypto.link_token_hash(token))
    response = Client(REMOTE_ADDR=IP).post(
        URL, data=json.dumps(_event()), content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {token}")
    assert response.status_code == 503
    assert response.json() == {"error": "queue_missing"}
    assert _events().count() == 0
    assert model("servicedesk.Ticket").objects.count() == 0


# --- идемпотентность и откат --------------------------------------------------------------------------------------

def test_rollback_leaves_no_partial_rows(monkeypatch):
    """NFR-866: ошибка при создании заявки откатывает строку события — частичных записей нет."""
    _queue()

    def broken(*args, **kwargs):
        raise RuntimeError("сбой создания заявки")

    monkeypatch.setattr(service.tickets, "create", broken)
    with pytest.raises(RuntimeError):
        _ingest()
    assert _events().count() == 0
    assert model("servicedesk.Ticket").objects.count() == 0


def test_unique_event_id_rejects_second_row():
    """NFR-866: уникальный `event_id` не даёт второй строке появиться даже в обход быстрой проверки."""
    from django.db import IntegrityError, transaction

    _queue()
    _ingest()
    row = _events().get()
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            ZabbixEvent.objects.create(
                event_id=row.event_id, state="problem", host="srv-01", trigger="Диск заполнен",
                severity="high", occurred_at=row.occurred_at, result="opened", payload_hash="x" * 64)
    assert _events().count() == 1


def test_race_loser_gets_duplicate_after_integrity_error():
    """NFR-866: проигравший гонку вставляет событие и получает `duplicate` без второй заявки.

    Стенд проекта не поддерживает `django_db(transaction=True)` (tests/conftest.py), поэтому путь
    «строка уже вставлена победителем» проверяется прямым вызовом шага открытия.
    """
    _queue()
    _, first = _ingest()
    payload = _event()
    parsed = service.parse(payload)
    result, ticket = service._open(payload, parsed, hashlib.sha256(b"body").hexdigest(), IP)
    assert result == "duplicate" and ticket.pk == first.pk
    assert model("servicedesk.Ticket").objects.count() == 1
    assert _events().count() == 1


# --- системное закрытие -------------------------------------------------------------------------------------------

def test_close_system_requires_open_ticket():
    """FR-1208: повторное системное закрытие закрытой заявки — `ticket_closed`."""
    unit = _queue()
    _, ticket = _ingest()
    closing.close_system(ticket)
    with pytest.raises(ServiceDeskError) as caught:
        closing.close_system(ticket)
    assert caught.value.code == "ticket_closed"
    assert ticket.__class__.objects.get(pk=ticket.pk).closed_by_id is None