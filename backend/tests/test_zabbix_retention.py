"""T-34012: ночная очистка событий Zabbix старше года (SPEC-034; FR-1211, NFR-874).

Удаляются только строки `ZabbixEvent` с `created_at` старше 365 дней; заявки, журнал
портала и свежие события не затрагиваются. Повторный запуск идемпотентен. Тело запроса
не хранится, поэтому других персональных данных удалять не требуется.
"""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.integrations.zabbix.models import ZabbixEvent
from apps.integrations.zabbix.tasks import RETENTION_DAYS, zabbix_retention
from apps.core.services import audit
from tests import support_servicedesk as sd

pytestmark = pytest.mark.django_db

NOW = timezone.now()


def _event(event_id: str, *, created_days_ago: float = 0, occurred_days_ago: float | None = None,
           ticket=None) -> ZabbixEvent:
    """Строка события с явным `created_at` (граница срока) и, при желании, связанной заявкой."""
    occurred = NOW - timedelta(days=occurred_days_ago if occurred_days_ago is not None else created_days_ago)
    return ZabbixEvent.objects.create(
        event_id=event_id, state=ZabbixEvent.State.PROBLEM, host="host-34", trigger="trigger-34",
        severity="high", occurred_at=occurred, result=ZabbixEvent.Result.OPENED,
        payload_hash="0" * 64, created_at=NOW - timedelta(days=created_days_ago), ticket=ticket)


def test_retention_deletes_only_events_older_than_one_year():
    """FR-1211: старое событие удалено, свежее и событие ровно на границе остаются."""
    old = _event("old-1", created_days_ago=RETENTION_DAYS + 1)
    fresh = _event("fresh-1", created_days_ago=RETENTION_DAYS - 1)
    boundary = _event("boundary-1", created_days_ago=RETENTION_DAYS)
    deleted = zabbix_retention(now=NOW)
    assert deleted == 1
    assert not ZabbixEvent.objects.filter(pk=old.pk).exists()
    assert ZabbixEvent.objects.filter(pk=fresh.pk).exists()
    assert ZabbixEvent.objects.filter(pk=boundary.pk).exists()


def test_retention_uses_created_at_not_event_time():
    """FR-1211: срок считается по `created_at`; старая авария, записанная недавно, остаётся."""
    recent_row = _event("recent-row", created_days_ago=1, occurred_days_ago=800)
    assert zabbix_retention(now=NOW) == 0
    assert ZabbixEvent.objects.filter(pk=recent_row.pk).exists()


def test_retention_is_idempotent():
    """FR-1211: повторный запуск ничего не находит и не падает."""
    _event("old-2", created_days_ago=RETENTION_DAYS + 30)
    assert zabbix_retention(now=NOW) == 1
    assert zabbix_retention(now=NOW) == 0


def test_retention_does_not_touch_tickets_or_audit():
    """FR-1211, NFR-874: заявка остаётся, журнал портала не меняется; удаляется только техническая строка."""
    queue = sd.make_queue()
    ticket = sd.make_ticket(queue=queue)
    _event("old-3", created_days_ago=RETENTION_DAYS + 10, ticket=ticket)
    audit.record("zabbix.event_opened", object_type="zabbix.event", object_id="old-3",
                 after={"host": "host-34", "ticket": ticket.number})
    from tests.support import model

    AuditEvent = model("core.AuditEvent")
    count_before = AuditEvent.objects.count()
    assert zabbix_retention(now=NOW) == 1
    assert model("servicedesk.Ticket").objects.filter(pk=ticket.pk).exists()
    assert AuditEvent.objects.count() == count_before