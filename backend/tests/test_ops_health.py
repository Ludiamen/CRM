"""T-37004/T-37005: глубокая проверка здоровья (FR-1224…FR-1227, FR-1229).

Проверяется allowlist (IP/CIDR, подделка X-Forwarded-For), пустой список,
ответ view, состав JSON без секретов и адресов служб, отказ при каждой
проверке. Внешние зависимости подменяются: тесты не ходят в БД, Valkey и RQ.
"""
import datetime as dt
import json

import pytest

from apps.core.services import health


@pytest.fixture
def markers(tmp_path, settings):
    settings.BACKUP_STATUS_DIR = tmp_path
    return tmp_path


def marker(folder, name, date, ok=True):
    (folder / name).write_text(
        json.dumps({"date": date.isoformat(), "ok": ok, "files": []}, ensure_ascii=False),
        encoding="utf-8",
    )


def all_checks(monkeypatch, value=True):
    for name in ("_check_db", "_check_valkey", "_check_queues", "_check_workers",
                 "_check_scheduler", "_check_poller", "_check_backup", "_check_backup_today",
                 "_check_export", "_check_verify"):
        monkeypatch.setattr(health, name, lambda value=value: value)
    monkeypatch.setattr(health, "_queue_metrics", lambda: {"mail": 0})
    monkeypatch.setattr(health, "_marker_metrics", lambda: {"last_backup_age_seconds": 3600,
                                                            "last_export_age_seconds": 7200})


def test_allowlist_parses_ip_and_cidr(settings):
    """FR-1226: список IP/CIDR, чужие адреса не проходят."""
    settings.HEALTH_ALLOWED_IPS = ["10.0.0.0/8", "192.168.1.5"]
    assert health.is_allowed("10.1.2.3")
    assert health.is_allowed("192.168.1.5")
    assert not health.is_allowed("192.168.1.6")
    assert not health.is_allowed("203.0.113.10")


def test_empty_allowlist_disables_endpoint(settings):
    """FR-1226: пустой список выключает адрес."""
    settings.HEALTH_ALLOWED_IPS = []
    assert not health.is_allowed("10.1.2.3")


def test_forged_forwarded_for_from_untrusted_is_ignored(settings, client):
    """FR-1226: чужая подделка X-Forwarded-For не дает доступ; адрес — REMOTE_ADDR."""
    settings.HEALTH_ALLOWED_IPS = ["10.0.0.0/8"]
    response = client.get("/health/deep/", REMOTE_ADDR="203.0.113.10",
                          HTTP_X_FORWARDED_FOR="10.1.2.3")
    assert response.status_code == 404


def test_disallowed_address_gets_404_without_details(settings, client):
    """FR-1226: чужой адрес — 404 и ни одной подробности."""
    settings.HEALTH_ALLOWED_IPS = ["10.0.0.0/8"]
    response = client.get("/health/deep/", REMOTE_ADDR="203.0.113.10")
    assert response.status_code == 404
    body = response.content.decode()
    assert "db" not in body and "valkey" not in body.lower()


def test_allowed_address_gets_json(settings, client, monkeypatch):
    """FR-1224, FR-1225: свой адрес получает JSON, no-store, без секретов."""
    settings.HEALTH_ALLOWED_IPS = ["10.0.0.0/8"]
    all_checks(monkeypatch)
    response = client.get("/health/deep/", REMOTE_ADDR="10.1.2.3")
    assert response.status_code == 200
    assert response["Content-Type"].startswith("application/json")
    assert response["Cache-Control"] == "no-store"
    data = response.json()
    assert data["status"] == "ok"
    assert set(data["checks"]) >= {"db", "valkey", "queues", "workers", "scheduler", "notify_poller"}
    body = response.content.decode()
    for secret in ("VALKEY", "DATABASE", "127.0.0.1", "postgres"):
        assert secret not in body


def test_deep_report_fails_when_one_check_fails(monkeypatch):
    """FR-1225: любой отказ — status fail и 503 на уровне view."""
    all_checks(monkeypatch)
    monkeypatch.setattr(health, "_check_db", lambda: False)
    ok, payload = health.deep_report()
    assert ok is False
    assert payload["status"] == "fail"
    assert payload["checks"]["db"] is False


def test_export_ok_on_weekend(markers, monkeypatch):
    """FR-1236: в выходной достаточно вывоза за последний рабочий день."""
    friday = dt.date(2026, 12, 11)
    saturday = dt.datetime(2026, 12, 12, 11, 0)
    marker(markers, "last-export.json", friday)
    monkeypatch.setattr(health, "_now", lambda: saturday)
    monkeypatch.setattr(health, "_is_working_day", lambda day: day.weekday() < 5)
    assert health._check_export() is True


def test_export_required_after_10_on_working_day(markers, monkeypatch):
    """FR-1236: в рабочий день после 10:00 нужен вывоз за сегодня."""
    monday = dt.datetime(2026, 12, 14, 10, 1)
    marker(markers, "last-export.json", dt.date(2026, 12, 11))
    monkeypatch.setattr(health, "_now", lambda: monday)
    monkeypatch.setattr(health, "_is_working_day", lambda day: day.weekday() < 5)
    assert health._check_export() is False

def test_queue_connection_has_socket_timeouts(monkeypatch, settings):
    """NFR-881: соединение проверок с таймаутами 2 с."""
    used = {}
    monkeypatch.setattr(health.redis.Redis, "from_url", classmethod(
        lambda cls, url, **kwargs: used.setdefault("kwargs", kwargs)))
    health.queue_connection()
    assert used["kwargs"]["socket_timeout"] == 2 and used["kwargs"]["socket_connect_timeout"] == 2


def test_export_before_10_on_working_day_uses_previous_day(markers, monkeypatch):
    """FR-1236: в рабочий день до 10:00 достаточно вывоза за прошлый рабочий день."""
    monday = dt.datetime(2026, 12, 14, 9, 0)
    marker(markers, "last-export.json", dt.date(2026, 12, 11))
    monkeypatch.setattr(health, "_now", lambda: monday)
    monkeypatch.setattr(health, "_is_working_day", lambda day: day.weekday() < 5)
    assert health._check_export() is True


class FakeWorker:
    def __init__(self, queues, heartbeat):
        self._queues = queues
        self.last_heartbeat = heartbeat

    def queue_names(self):
        return self._queues


def test_workers_require_each_queue(monkeypatch, settings):
    """FR-1228: смерть службы одной очереди видна, а не маскируется живым воркером."""
    moment = dt.datetime.now(dt.timezone.utc)
    workers = [FakeWorker(["mail", "maintenance"], moment),
               FakeWorker(["files"], moment),
               FakeWorker(["notify"], moment)]
    monkeypatch.setattr(health.rq.Worker, "all", staticmethod(lambda connection=None: workers))
    monkeypatch.setattr(health, "queue_connection", lambda: object())
    assert health._check_workers() is False, "очередь inbox без живого воркера"
    workers.append(FakeWorker(["inbox"], moment))
    assert health._check_workers() is True


def test_view_returns_503_when_check_fails(settings, client, monkeypatch):
    """FR-1225: отказ проверки даёт 503 на самом адресе."""
    settings.HEALTH_ALLOWED_IPS = ["10.0.0.0/8"]
    all_checks(monkeypatch)
    monkeypatch.setattr(health, "_check_db", lambda: False)
    response = client.get("/health/deep/", REMOTE_ADDR="10.1.2.3")
    assert response.status_code == 503
    assert response.json()["checks"]["db"] is False


def test_verify_marker_is_visible_to_monitoring(markers, monkeypatch):
    """FR-1235, FR-1236: проверка целостности видна мониторингу и не старше 8 дней."""
    today = dt.datetime(2026, 12, 14, 12, 0)
    marker(markers, "last-verify.json", dt.date(2026, 12, 13))
    monkeypatch.setattr(health, "_now", lambda: today)
    assert health._check_verify() is True
    marker(markers, "last-verify.json", dt.date(2026, 12, 1))
    assert health._check_verify() is False


def test_empty_allowlist_view_is_404(settings, client):
    """FR-1226: пустой список выключает адрес."""
    settings.HEALTH_ALLOWED_IPS = []
    assert client.get("/health/deep/", REMOTE_ADDR="10.1.2.3").status_code == 404


# --- Срез 038: ядерный набор scope=core (FR-1244, NFR-887, NFR-888) ---

CORE_NAMES = {"db", "valkey", "queues", "workers", "scheduler", "notify_poller"}
ALL_NAMES = CORE_NAMES | {"backup", "backup_today", "export_ok", "verify"}


def test_default_scope_has_all_ten_checks(settings, client, monkeypatch):
    """FR-1244: без параметра — прежний полный набор из десяти проверок."""
    settings.HEALTH_ALLOWED_IPS = ["10.0.0.0/8"]
    all_checks(monkeypatch)
    data = client.get("/health/deep/", REMOTE_ADDR="10.1.2.3").json()
    assert set(data["checks"]) == ALL_NAMES


def test_scope_core_has_six_checks(settings, client, monkeypatch):
    """FR-1244: scope=core — ровно шесть проверок ядра, no-store."""
    settings.HEALTH_ALLOWED_IPS = ["10.0.0.0/8"]
    all_checks(monkeypatch)
    response = client.get("/health/deep/?scope=core", REMOTE_ADDR="10.1.2.3")
    assert response.status_code == 200
    assert response["Cache-Control"] == "no-store"
    data = response.json()
    assert data["status"] == "ok"
    assert set(data["checks"]) == CORE_NAMES


def test_scope_core_returns_503_when_core_check_fails(settings, client, monkeypatch):
    """FR-1244: отказ одной ядерной проверки — 503, набор всё равно шесть ключей."""
    settings.HEALTH_ALLOWED_IPS = ["10.0.0.0/8"]
    all_checks(monkeypatch)
    monkeypatch.setattr(health, "_check_valkey", lambda: False)
    response = client.get("/health/deep/?scope=core", REMOTE_ADDR="10.1.2.3")
    assert response.status_code == 503
    data = response.json()
    assert data["status"] == "fail"
    assert data["checks"]["valkey"] is False
    assert set(data["checks"]) == CORE_NAMES


def test_scope_full_is_rejected(settings, client):
    """FR-1244: допустимы только отсутствие параметра и core; full — 400."""
    settings.HEALTH_ALLOWED_IPS = ["10.0.0.0/8"]
    response = client.get("/health/deep/?scope=full", REMOTE_ADDR="10.1.2.3")
    assert response.status_code == 400
    assert response["Cache-Control"] == "no-store"
    assert "checks" not in response.json()


def test_scope_unknown_is_400(settings, client):
    """FR-1244: мусор в scope — 400 без подробностей."""
    settings.HEALTH_ALLOWED_IPS = ["10.0.0.0/8"]
    response = client.get("/health/deep/?scope=all", REMOTE_ADDR="10.1.2.3")
    assert response.status_code == 400
    body = response.content.decode()
    assert "db" not in body and "valkey" not in body.lower()


def test_scope_core_disallowed_is_404(settings, client):
    """FR-1244: allowlist проверяется до scope; чужой адрес — 404, не 400."""
    settings.HEALTH_ALLOWED_IPS = ["10.0.0.0/8"]
    response = client.get("/health/deep/?scope=all", REMOTE_ADDR="203.0.113.10")
    assert response.status_code == 404


def test_scope_core_has_no_secrets(settings, client, monkeypatch):
    """NFR-888: в ответе ядерного набора нет секретов и адресов служб."""
    settings.HEALTH_ALLOWED_IPS = ["10.0.0.0/8"]
    all_checks(monkeypatch)
    response = client.get("/health/deep/?scope=core", REMOTE_ADDR="10.1.2.3")
    body = response.content.decode()
    for secret in ("VALKEY", "DATABASE", "127.0.0.1", "postgres"):
        assert secret not in body


def test_deep_report_rejects_unknown_scope(monkeypatch):
    """FR-1244: служба не угадывает scope, неизвестное значение — ошибка."""
    all_checks(monkeypatch)
    with pytest.raises(ValueError):
        health.deep_report("all")
