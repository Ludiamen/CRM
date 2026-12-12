"""Глубокая проверка здоровья портала (срез 037, FR-1224…FR-1229, FR-1236).

`/health/` остаётся лёгким и публичным; тяжёлые проверки — здесь. Адрес
`/health/deep/` отдают только адресам из `HEALTH_ALLOWED_IPS` (решение 6
ADR-0037, сравнение с `request.client_ip`). Ответ — JSON без версий,
адресов служб и секретов; `200` при норме, `503` при любом отказе.

Проверки не бросают исключений наружу: каждая ошибка — `False` и запись в
журнал без текста исключения (решение 64, срез 006).
"""
import datetime as dt
import ipaddress
import json
import logging

import django_rq
import redis
import rq
from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

# Ключи heartbeat живут 180 с; поллер и планировщик обновляют их чаще.
HEARTBEAT_TTL = 180
# Рабочий процесс считается живым, если heartbeat моложе 120 с.
WORKER_FRESH = dt.timedelta(seconds=120)
# Копия старше 26 часов — резервная авария (FR-1236).
BACKUP_MAX_AGE = dt.timedelta(hours=26)
# Ночная копия обязана появиться к 02:30 (FR-1236).
BACKUP_DEADLINE = dt.time(2, 30)
# Вывоз обязан быть сделан к 10:00 рабочего дня (FR-1236).
EXPORT_DEADLINE = dt.time(10, 0)

SCHEDULER_KEY = "crm:heartbeat:scheduler"
POLLER_KEY = "crm:heartbeat:notify_poller"


def _now() -> dt.datetime:
    return timezone.localtime()


def is_allowed(ip: str) -> bool:
    """Адрес входит в HEALTH_ALLOWED_IPS (IP или CIDR); пустой список — отказ всем."""
    networks = []
    for item in settings.HEALTH_ALLOWED_IPS:
        try:
            networks.append(ipaddress.ip_network(str(item).strip(), strict=False))
        except ValueError:
            continue
    if not networks or not ip:
        return False
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(address in network for network in networks)


def queue_connection():
    """Соединение Valkey с таймаутами 2 с (NFR-881); у django_rq нет ключа `default`."""
    return redis.Redis.from_url(settings.VALKEY_URL, socket_timeout=2, socket_connect_timeout=2)


def touch_heartbeat(name: str) -> None:
    """Записать ключ heartbeat с TTL; имя — `scheduler` или `notify_poller`."""
    queue_connection().set(
        f"crm:heartbeat:{name}", timezone.now().isoformat(), ex=HEARTBEAT_TTL
    )


# --------------------------------------------------------------------------
# Проверки. Каждая возвращает bool; deep_report ловит исключения.


def _check_db() -> bool:
    from django.db import connections, transaction

    with transaction.atomic():
        with connections["default"].cursor() as cursor:
            cursor.execute("SET LOCAL statement_timeout = 2000")
            cursor.execute("SELECT 1")
            return cursor.fetchone()[0] == 1


def _check_valkey() -> bool:
    return bool(queue_connection().ping())


def _check_queues() -> bool:
    """Очереди доступны: обращение к каждой идёт в Valkey с теми же таймаутами."""
    connection = queue_connection()
    for name in settings.RQ_QUEUES:
        rq.Queue(name, connection=connection).count
    return True


def _check_workers() -> bool:
    """Живой рабочий процесс есть у каждой очереди: смерть службы видна (FR-1228)."""
    connection = queue_connection()
    now = dt.datetime.now(dt.timezone.utc)
    live_queues = set()
    for worker in rq.Worker.all(connection=connection):
        heartbeat = worker.last_heartbeat
        if heartbeat is None:
            continue
        if heartbeat.tzinfo is None:
            heartbeat = heartbeat.replace(tzinfo=dt.timezone.utc)
        if now - heartbeat <= WORKER_FRESH:
            live_queues.update(worker.queue_names())
    return set(settings.RQ_QUEUES) <= live_queues


def _key_fresh(key: str) -> bool:
    return bool(queue_connection().get(key))


def _check_scheduler() -> bool:
    return _key_fresh(SCHEDULER_KEY)


def _check_poller() -> bool:
    return _key_fresh(POLLER_KEY)


def _read_marker(name: str) -> dict:
    path = settings.BACKUP_STATUS_DIR / name
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _marker_date(marker: dict) -> dt.date | None:
    raw = marker.get("date")
    try:
        return dt.date.fromisoformat(str(raw))
    except (TypeError, ValueError):
        return None


def _marker_moment(marker: dict) -> dt.datetime | None:
    """Момент готовности копии: finished, иначе дата в 01:30 по Москве."""
    finished = marker.get("finished")
    if finished:
        try:
            moment = dt.datetime.fromisoformat(str(finished))
            return moment if moment.tzinfo else moment.replace(tzinfo=timezone.get_current_timezone())
        except ValueError:
            pass
    day = _marker_date(marker)
    if day is None:
        return None
    return dt.datetime.combine(day, dt.time(1, 30), tzinfo=timezone.get_current_timezone())


def _is_working_day(day: dt.date) -> bool:
    """Рабочий день из точки расширения `working_day`; без неё — по дням недели."""
    from apps.core import extensions

    for func in extensions.registered("working_day"):
        return bool(func(day))
    return day.weekday() < 5


def _last_working_day(day: dt.date) -> dt.date:
    for offset in range(0, 15):
        candidate = day - dt.timedelta(days=offset)
        if _is_working_day(candidate):
            return candidate
    return day


def _check_backup() -> bool:
    marker = _read_marker("last-backup.json")
    if not marker or marker.get("ok") is False:
        return False
    moment = _marker_moment(marker)
    return moment is not None and _now() - moment <= BACKUP_MAX_AGE


def _check_backup_today() -> bool:
    marker = _read_marker("last-backup.json")
    day = _marker_date(marker) if marker else None
    if day is None:
        return False
    now = _now()
    required = now.date() if now.time() >= BACKUP_DEADLINE else now.date() - dt.timedelta(days=1)
    return day >= required


def _check_export() -> bool:
    marker = _read_marker("last-export.json")
    day = _marker_date(marker) if marker else None
    if day is None:
        return False
    now = _now()
    today = now.date()
    if day == today:
        # Вывоз за сегодня уже сделан: календарь не нужен
        return True
    if _is_working_day(today):
        # До 10:00 достаточно вывоза за предыдущий рабочий день
        required = today if now.time() >= EXPORT_DEADLINE else _last_working_day(today - dt.timedelta(days=1))
    else:
        required = _last_working_day(today)
    return day >= required


def _check_verify() -> bool:
    """Еженедельная проверка целостности не старше 8 дней (FR-1235, FR-1236)."""
    marker = _read_marker("last-verify.json")
    if not marker or marker.get("ok") is False:
        return False
    day = _marker_date(marker)
    return day is not None and (_now().date() - day).days <= 8


def _queue_metrics() -> dict:
    connection = queue_connection()
    depths, failed = {}, 0
    for name in settings.RQ_QUEUES:
        queue = rq.Queue(name, connection=connection)
        depths[name] = queue.count
        failed += queue.failed_job_registry.count
    return {"queues": depths, "failed_jobs": failed}


def _marker_metrics() -> dict:
    metrics = {}
    backup = _marker_moment(_read_marker("last-backup.json"))
    if backup is not None:
        metrics["last_backup_age_seconds"] = int((_now() - backup).total_seconds())
    export_day = _marker_date(_read_marker("last-export.json"))
    if export_day is not None:
        exported = dt.datetime.combine(export_day, dt.time(0, 0), tzinfo=timezone.get_current_timezone())
        metrics["last_export_age_seconds"] = int((_now() - exported).total_seconds())
    return metrics


CHECKS = (
    ("db", "_check_db"),
    ("valkey", "_check_valkey"),
    ("queues", "_check_queues"),
    ("workers", "_check_workers"),
    ("scheduler", "_check_scheduler"),
    ("notify_poller", "_check_poller"),
    ("backup", "_check_backup"),
    ("backup_today", "_check_backup_today"),
    ("export_ok", "_check_export"),
    ("verify", "_check_verify"),
)

# Ядерный набор для гейта выпуска (срез 038): только то, от чего зависит работа
# портала сейчас. Копии и вывоз остаются в полном наборе для Zabbix.
CORE_CHECKS = CHECKS[:6]


def _checks_for(scope: str) -> tuple:
    if scope == "full":
        return CHECKS
    if scope == "core":
        return CORE_CHECKS
    raise ValueError(f"неизвестный scope: {scope!r}")


def deep_report(scope: str = "full") -> tuple[bool, dict]:
    """(ok, JSON-словарь) для `/health/deep/`; scope — `full` или `core`."""
    selected = _checks_for(scope)
    checks = {}
    for name, attribute in selected:
        try:
            checks[name] = bool(globals()[attribute]())
        except Exception as error:  # noqa: BLE001 — отказ любой проверки значит «не здоров»
            logger.warning("Проверка здоровья %s не выполнена: %s", name, type(error).__name__)
            checks[name] = False
    metrics = {}
    for collect in (_queue_metrics, _marker_metrics):
        try:
            metrics.update(collect())
        except Exception as error:  # noqa: BLE001 — метрики не влияют на статус
            logger.warning("Метрики здоровья не собраны: %s", type(error).__name__)
    ok = all(checks.values())
    return ok, {
        "status": "ok" if ok else "fail",
        "checks": checks,
        "metrics": metrics,
        "time": _now().isoformat(timespec="seconds"),
    }