"""Разбор тела события Zabbix (PLAN-034, T-34005; FR-1204, NFR-868, NFR-873).

Только проверка и приведение полей: заявка, строка `ZabbixEvent` и жизненный
цикл — следующий этап. Неизвестные поля игнорируются. Время события — ISO-8601
без смещения, считается московским; ссылка — только `http`/`https` без логина и
пароля. Тело запроса не сохраняется: считается только SHA-256.
"""
import hashlib
from datetime import datetime
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from django.conf import settings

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