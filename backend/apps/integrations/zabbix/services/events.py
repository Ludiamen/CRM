"""Разбор и жизненный цикл события Zabbix (PLAN-034, T-34005/T-34008; FR-1204…FR-1210).

`parse` проверяет и приводит поля; `ingest` открывает заявку по PROBLEM, подавляет
повтор по уникальному `event_id` и системно закрывает заявку по RESOLVED. Строка
события и заявка пишутся в одной транзакции, журнал — после фиксации. Неизвестные
поля игнорируются. Время события — ISO-8601 без смещения, считается московским;
ссылка — только `http`/`https` без логина и пароля. Тело запроса не сохраняется:
считается только SHA-256.
"""
import hashlib
from datetime import datetime
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import IntegrityError, transaction

from apps.core.services import audit
from apps.integrations.zabbix.models import ZabbixEvent
from apps.integrations.zabbix.services import settings as settings_service
from apps.servicedesk.models import Priority, Status, Ticket, name_key
from apps.servicedesk.services import closing, tickets
from apps.servicedesk.services.errors import ServiceDeskError

MAX_BODY = 65536
EVENT_ID_MAX = 128
HOST_MAX = 255
TRIGGER_MAX = 1000
URL_MAX = 1000
STATUSES = frozenset({"PROBLEM", "RESOLVED"})
SEVERITIES = {
    "disaster": "Высокая",
    "high": "Высокая",
    "average": "Средняя",
    "warning": "Низкая",
    "information": "Низкая",
    "info": "Низкая",
}


class ZabbixEventError(ValueError):
    """Тело события отклонено: ответ 400 и причина `bad_request` в журнале."""

    reason = "bad_request"


class IngestUnavailable(Exception):
    """Обработка невозможна: ответ 503; `code` — тело ответа, `reason` — причина в журнале."""

    def __init__(self, code: str, reason: str):
        super().__init__(reason)
        self.code = code
        self.reason = reason


def payload_hash(body: bytes) -> str:
    """SHA-256 тела запроса; само тело не хранится (NFR-868)."""
    return hashlib.sha256(body).hexdigest()


def known_event_id(data) -> str | None:
    """`event_id` из уже разобранного объекта, если он пригоден для журнала.

    Возвращается только строка 1–128 знаков: в запись отказа не попадают тело,
    ссылка и прочие поля (FR-1210).
    """
    if not isinstance(data, dict):
        return None
    value = data.get("event_id")
    if isinstance(value, str) and 1 <= len(value) <= EVENT_ID_MAX:
        return value
    return None


def _text(data: dict, name: str, limit: int) -> str:
    """Непустая строка не длиннее `limit`; пустое значение и не строка — отказ."""
    value = data.get(name)
    if not isinstance(value, str):
        raise ZabbixEventError(name)
    if not value or len(value) > limit:
        raise ZabbixEventError(name)
    return value


def _status(value) -> str:
    if not isinstance(value, str) or value not in STATUSES:
        raise ZabbixEventError("status")
    return value


def _severity(value) -> str:
    """Важность Zabbix без учёта регистра; неизвестная — отказ (FR-1204)."""
    if not isinstance(value, str):
        raise ZabbixEventError("severity")
    mapped = SEVERITIES.get(value.strip().lower())
    if mapped is None:
        raise ZabbixEventError("severity")
    return mapped


def _occurred_at(value) -> datetime:
    """ISO-8601 без смещения: наивное время считается московским (FR-1204)."""
    if not isinstance(value, str) or "T" not in value:
        raise ZabbixEventError("occurred_at")
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        raise ZabbixEventError("occurred_at") from None
    if moment.tzinfo is not None:
        raise ZabbixEventError("occurred_at")
    return moment.replace(tzinfo=ZoneInfo(settings.TIME_ZONE))


def _url(value) -> str | None:
    """Необязательная ссылка: только http/https, без логина и пароля, до 1000 знаков."""
    if value is None or value == "":
        return None
    if not isinstance(value, str) or len(value) > URL_MAX:
        raise ZabbixEventError("url")
    parts = urlsplit(value)
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        raise ZabbixEventError("url")
    if parts.username is not None or parts.password is not None:
        raise ZabbixEventError("url")
    return value


def parse(data: dict) -> dict:
    """Проверить и привести тело события; отказ — `ZabbixEventError`.

    Возвращает `event_id`, `status`, `host`, `trigger`, `severity` (по-русски),
    `occurred_at` (с московским поясом) и необязательный `url`.
    """
    if not isinstance(data, dict):
        raise ZabbixEventError("body")
    return {
        "event_id": _text(data, "event_id", EVENT_ID_MAX),
        "status": _status(data.get("status")),
        "host": _text(data, "host", HOST_MAX),
        "trigger": _text(data, "trigger", TRIGGER_MAX),
        "severity": _severity(data.get("severity")),
        "occurred_at": _occurred_at(data.get("occurred_at")),
        "url": _url(data.get("url")),
    }


# --- жизненный цикл события (T-34008; FR-1206…FR-1210) ----------------------------------------------------------
OBJECT_TYPE = "zabbix.event"
REQUESTER_EMAIL = "zabbix@example.invalid"
REQUESTER_NAME = "Zabbix"
RESOLUTION = "Восстановлено Zabbix"


def _source_severity(data: dict) -> str:
    """Исходная важность строчными для `ZabbixEvent.severity`; `parse` уже проверил значение."""
    return str(data.get("severity", "")).strip().lower()


def _priority(severity: str):
    """Критичность заявки по важности события; `None`, если подходящего значения нет."""
    return Priority.objects.filter(name_key=name_key(severity), archived=False).first()


def _subject(parsed: dict) -> str:
    """`[Zabbix] <host>: <trigger>`; `tickets.create` усечёт общим `clean_subject` до 255."""
    return f"[Zabbix] {parsed['host']}: {parsed['trigger']}"


def _entry_text(parsed: dict) -> str:
    """Текст первого элемента: только технические поля события, без метрик и описания."""
    moment = parsed["occurred_at"].astimezone(ZoneInfo(settings.TIME_ZONE))
    lines = [
        f"Хост: {parsed['host']}",
        f"Триггер: {parsed['trigger']}",
        f"Важность: {parsed['severity']}",
        f"Событие: {parsed['event_id']}",
        f"Время: {moment:%d.%m.%Y %H:%M}",
    ]
    if parsed["url"]:
        lines.append(f"Ссылка: {parsed['url']}")
    return "\n".join(lines)


def _previous_ticket(host: str, trigger: str):
    """Последняя заявка по паре «host + trigger» среди событий с непустой заявкой."""
    ticket_id = (ZabbixEvent.objects.filter(host=host, trigger=trigger, ticket__isnull=False)
                 .order_by("-occurred_at", "-id").values_list("ticket_id", flat=True).first())
    return Ticket.objects.filter(pk=ticket_id).first() if ticket_id is not None else None


def _journal(action: str, parsed: dict, address: str, **after) -> None:
    """Запись журнала после фиксации: без токена, тела, подписи и ссылки с параметрами (FR-1210)."""
    data = {"event_id": parsed["event_id"], "host": parsed["host"], "address": address}
    data.update(after)
    audit.record(action, object_type=OBJECT_TYPE, object_id=parsed["event_id"], after=data, ip=address)


def _reject(reason: str, parsed: dict, address: str) -> None:
    """Причина отказа в журнале: `queue_missing` и подобные, без строки события и заявки."""
    _journal("zabbix.event_rejected", parsed, address, reason=reason)


def _duplicate(parsed: dict, address: str):
    """Повтор `event_id`: второй заявки нет, в журнале — `event_duplicate` с номером известной заявки."""
    row = (ZabbixEvent.objects.select_related("ticket")
           .filter(event_id=parsed["event_id"]).first())
    ticket = row.ticket if row is not None else None
    _journal("zabbix.event_duplicate", parsed, address, ticket=ticket.number if ticket is not None else None)
    return "duplicate", ticket


def _open(data: dict, parsed: dict, body_hash: str, address: str):
    """PROBLEM: строка события и заявка в одной транзакции; проигравший гонку получает `duplicate`."""
    queue_id = settings_service.queue_unit_id()
    if queue_id is None:
        _reject("queue_missing", parsed, address)
        raise IngestUnavailable("queue_missing", "queue_missing")
    priority = _priority(parsed["severity"])
    if priority is None:
        _reject("priority_missing", parsed, address)
        raise IngestUnavailable("unavailable", "priority_missing")

    try:
        with transaction.atomic():
            row = ZabbixEvent.objects.create(
                event_id=parsed["event_id"], state=ZabbixEvent.State.PROBLEM, host=parsed["host"],
                trigger=parsed["trigger"], severity=_source_severity(data),
                occurred_at=parsed["occurred_at"], result=ZabbixEvent.Result.OPENED,
                payload_hash=body_hash,
            )
            created = tickets.create(
                channel=tickets.ZABBIX, subject=_subject(parsed), text=_entry_text(parsed),
                requester_email=REQUESTER_EMAIL, requester_name=REQUESTER_NAME, queue_id=queue_id,
                priority=priority, previous=_previous_ticket(parsed["host"], parsed["trigger"]),
                at=parsed["occurred_at"], ip=address,
            )
            row.ticket = created.ticket
            row.save(update_fields=["ticket"])
    except IntegrityError:
        return _duplicate(parsed, address)
    except ServiceDeskError:
        # заявка не создалась: транзакция откатилась, частичных строк нет
        _reject("ticket_failed", parsed, address)
        raise IngestUnavailable("unavailable", "ticket_failed") from None

    _journal("zabbix.event_opened", parsed, address, ticket=row.ticket.number)
    return "opened", row.ticket


def _resolve(parsed: dict, address: str):
    """RESOLVED: известное событие с открытой заявкой закрывается системно, иначе `ignored` без изменений."""
    with transaction.atomic():
        row = (ZabbixEvent.objects.select_for_update(of=("self",)).select_related("ticket")
               .filter(event_id=parsed["event_id"]).first())
        if (row is None or row.ticket_id is None or row.state == ZabbixEvent.State.RESOLVED
                or row.ticket.kind == Status.Kind.CLOSED):
            return "ignored", None
        try:
            closing.close_system(row.ticket, resolution=RESOLUTION, ip=address)
        except ServiceDeskError as error:
            if error.code == "ticket_closed":
                return "ignored", None
            raise
        row.state = ZabbixEvent.State.RESOLVED
        row.result = ZabbixEvent.Result.CLOSED
        row.save(update_fields=["state", "result"])

    _journal("zabbix.event_closed", parsed, address, ticket=row.ticket.number)
    return "closed", row.ticket


def ingest(data: dict, *, body_hash: str, address: str = ""):
    """Один вход для PROBLEM и RESOLVED; итог — `("opened"|"duplicate"|"closed"|"ignored", ticket|None)`.

    Тело не сохраняется: в строку события попадает только `body_hash`. Очередь берётся из настройки,
    иначе из отмеченной «Мониторинг»; без очереди — `IngestUnavailable("queue_missing")` без строки и заявки.
    """
    parsed = parse(data)
    if parsed["status"] == "RESOLVED":
        return _resolve(parsed, address)
    if ZabbixEvent.objects.filter(event_id=parsed["event_id"]).exists():
        return _duplicate(parsed, address)
    return _open(data, parsed, body_hash, address)