"""Совместимый реэкспорт: доставка автосообщений живёт в `apps.announcements` (границы модулей)."""
from apps.announcements.services import (  # noqa: F401
    _deliver, _send, _skip_reason, on_activated, on_dismissed, save_settings, settings_row)
