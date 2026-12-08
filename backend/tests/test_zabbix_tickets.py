"""T-34007: канал `zabbix` в общей службе заявок (PLAN-034; FR-1206, FR-1210, NFR-873).

Заявка создаётся `tickets.create` с каналом `zabbix`: очередь берётся из настроек,
источник — `Source(system_code="zabbix")`, заявитель — системная запись
`zabbix@example.invalid` / «Zabbix». Тема — `[Zabbix] <host>: <trigger>` (общее
усечение до 255), текст первого элемента — хост, триггер, важность, event id,
время и ссылка. Критичность — по важности. Писем системному заявителю нет,
ссылка оценки не создаётся.
"""
import hashlib

import pytest

from apps.integrations.zabbix.models import ZabbixSettings
from apps.integrations.zabbix.services import events as service
from apps.servicedesk.services import tickets
from tests import support, support_org
from tests import support_servicedesk as sd
from tests.support import model
from tests.support_mail import mail_jobs

pytestmark = pytest.mark.django_db

IP = "10.1.2.3"
REQUESTER_EMAIL = "zabbix@example.invalid"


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
    """Отмеченный очередью узел; при `selected` он же выбран в настройке Zabbix."""
    unit = support_org.make_unit(name)
    sd.make_queue(unit=unit)
    if selected:
        ZabbixSettings.objects.filter(pk=1).update(queue=unit)
    return unit


def _ingest(payload: dict | None = None):
    body = _event() if payload is None else payload
    return service.ingest(body, body_hash=hashlib.sha256(b"body").hexdigest(), address=IP)


def _priority(name: str):
    return model("servicedesk.Priority").objects.get(name=name)


def test_channel_is_registered_and_uses_explicit_queue():
    """FR-1206: канал `zabbix` входит в `CHANNELS`; `queue_id` учитывается и для неслужебного канала."""
    unit = _queue()
    created = tickets.create(
        channel=tickets.ZABBIX, subject="[Zabbix] srv-01: Диск заполнен", text="Текст",
        requester_email=REQUESTER_EMAIL, requester_name="Zabbix", queue_id=unit.pk,
        priority=_priority("Высокая"),
    )
    ticket = created.ticket
    assert tickets.ZABBIX in tickets.CHANNELS
    assert ticket.queue_id == unit.pk
    assert ticket.source.system_code == "zabbix"
    assert ticket.requester_email == REQUESTER_EMAIL
    assert ticket.requester_name == "Zabbix"
    assert ticket.priority.name == "Высокая"


def test_problem_creates_ticket_in_configured_queue_with_system_requester(django_capture_on_commit_callbacks):
    """FR-1206, NFR-873: заявка в очереди «Мониторинг», системный заявитель, писем и оценки нет."""
    unit = _queue()
    with django_capture_on_commit_callbacks(execute=True):
        result, ticket = _ingest()

    assert result == "opened"
    assert ticket is not None and ticket.queue_id == unit.pk
    assert ticket.source.system_code == "zabbix"
    assert ticket.requester_email == REQUESTER_EMAIL
    assert ticket.requester_name == "Zabbix"
    assert ticket.subject == "[Zabbix] srv-01: Диск заполнен"
    assert model("servicedesk.TicketRating").objects.filter(ticket=ticket).count() == 0
    assert sd.ticket_mails(ticket) == []
    assert mail_jobs() == []


def test_first_entry_contains_only_technical_fields():
    """FR-1206: в тексте хост, триггер, важность, event id, время и ссылка; описания и метрик нет."""
    _queue()
    _, ticket = _ingest()
    text = ticket.entries.get(kind="incoming").text
    assert "Хост: srv-01" in text
    assert "Триггер: Диск заполнен" in text
    assert "Важность: Высокая" in text
    assert "Событие: evt-1" in text
    assert "Время: 08.12.2026 10:15" in text
    assert "Ссылка: https://zabbix.example.invalid/tr_events.php?eventid=evt-1" in text
    assert "Описание" not in text and "Метрики" not in text


def test_first_entry_without_url_has_no_link_line():
    """FR-1204: ссылка необязательна — без неё строки ссылки нет."""
    _queue()
    payload = _event()
    payload.pop("url")
    _, ticket = _ingest(payload)
    assert "Ссылка:" not in ticket.entries.get(kind="incoming").text


@pytest.mark.parametrize("severity,priority", [
    ("Disaster", "Высокая"), ("High", "Высокая"), ("Average", "Средняя"),
    ("Warning", "Низкая"), ("Information", "Низкая"), ("Info", "Низкая"),
])
def test_priority_follows_severity(severity, priority):
    """FR-1206: критичность по важности — Высокая/Средняя/Низкая."""
    _queue()
    _, ticket = _ingest(_event(severity=severity))
    assert ticket.priority.name == priority


def test_subject_is_truncated_by_clean_subject():
    """FR-1206: тема `[Zabbix] <host>: <trigger>` усекается общим `clean_subject` до 255 знаков."""
    _queue()
    _, ticket = _ingest(_event(trigger="я" * 400))
    assert ticket.subject.startswith("[Zabbix] srv-01: ")
    assert len(ticket.subject) <= 255
    assert ticket.subject.endswith("я")


def test_settings_queue_wins_and_monitoring_name_is_fallback():
    """FR-1206: очередь из настройки; пусто — отмеченная очередью единица «Мониторинг»."""
    configured = _queue("Дежурная смена")
    _, first = _ingest(_event(event_id="evt-1"))
    assert first.queue_id == configured.pk

    fallback = _queue("Мониторинг", selected=False)
    ZabbixSettings.objects.filter(pk=1).update(queue=None)
    _, second = _ingest(_event(event_id="evt-2"))
    assert second.queue_id == fallback.pk


def test_previous_points_to_last_ticket_of_same_host_and_trigger():
    """FR-1209: новая заявка по той же паре «host + trigger» ссылается на последнюю."""
    _queue()
    _, first = _ingest(_event(event_id="evt-1"))
    _, second = _ingest(_event(event_id="evt-2"))
    _, other = _ingest(_event(event_id="evt-3", trigger="Память заполнена"))
    assert first.previous_id is None
    assert second.previous_id == first.pk
    assert other.previous_id is None