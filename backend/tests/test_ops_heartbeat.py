"""T-37006: heartbeat планировщика и поллера (FR-1228).

Проверяет, что platform_heartbeat пишет только ключ scheduler, ключ
notify_poller пишет сам поллер, TTL 180 с. Valkey подменяется записывающей
заглушкой.
"""
from apps.core import tasks
from apps.core.services import health
from apps.notify.management.commands import notify_poll


class FakeConnection:
    def __init__(self):
        self.calls = []

    def set(self, key, value, ex=None):
        self.calls.append((key, value, ex))


def test_platform_heartbeat_writes_only_scheduler_key(monkeypatch):
    """FR-1228: задание cron не маскирует зависший notify-poller."""
    connection = FakeConnection()
    monkeypatch.setattr(tasks, "heartbeat_connection", lambda: connection)
    tasks.platform_heartbeat()
    keys = [key for key, _, _ in connection.calls]
    assert keys == ["crm:heartbeat:scheduler"]
    assert all(ex == health.HEARTBEAT_TTL for _, _, ex in connection.calls)


def test_notify_poll_updates_own_heartbeat(monkeypatch):
    """FR-1228: поллер сам пишет ключ на каждом шаге цикла."""
    written = []
    monkeypatch.setattr(health, "touch_heartbeat", lambda name: written.append(name))

    class Stop:
        def __init__(self):
            self.calls = 0

        def is_set(self):
            self.calls += 1
            return self.calls > 1

        def wait(self, pause):
            return None

    monkeypatch.setattr(notify_poll.bots, "active", lambda channel: False)
    monkeypatch.setattr(notify_poll.bots, "PAUSE_IDLE", 0)
    notify_poll.run_loop("telegram", Stop())
    assert written and written[0] == "notify_poller"

def test_notify_poll_survives_heartbeat_failure(monkeypatch):
    """FR-1228: отказ Valkey при heartbeat не убивает опрос ботов."""
    def boom(name):
        raise RuntimeError("valkey down")

    monkeypatch.setattr(health, "touch_heartbeat", boom)

    class Stop:
        def __init__(self):
            self.calls = 0

        def is_set(self):
            self.calls += 1
            return self.calls > 1

        def wait(self, pause):
            return None

    called = []
    monkeypatch.setattr(notify_poll.bots, "active", lambda channel: called.append(channel) or False)
    monkeypatch.setattr(notify_poll.bots, "PAUSE_IDLE", 0)
    notify_poll.run_loop("telegram", Stop())
    assert called == ["telegram"]
