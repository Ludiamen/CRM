"""Состояние модулей портала (PLAN-027, FR-1090…FR-1093).

Реестр — данные (`core.PortalModule`); выключенный модуль пропадает из точек
расширения, меню, поиска и уведомлений, его страницы закрывает промежуточное
ПО. Данные и фоновые задачи модуля остаются. Системные модули не выключаются.
"""
import logging

from django.core.cache import cache
from django.db import transaction

from apps.core.models import PortalModule

from . import audit

log = logging.getLogger(__name__)

SYSTEM_CODES = frozenset({"core", "org", "notify", "search"})
CACHE_KEY = "mods:v1"
PATHS_KEY = "modpaths:v1"
CACHE_SECONDS = 3600


def _module_code(func) -> str | None:
    """Код модуля по `func.__module__`: `apps.feed.menu` → `feed`; не приложение — `None`."""
    module = getattr(func, "__module__", "") or ""
    parts = module.split(".")
    if len(parts) >= 2 and parts[0] == "apps":
        return parts[1]
    return None


def disabled_codes() -> frozenset[str]:
    """Коды выключенных модулей; ошибка чтения реестра означает «все включены».

    Во время `django.setup()` (`apps.ready` ещё ложно) реестр не читается:
    регистрация подписок уведомлений идёт при старте, до базы и Valkey.
    """
    from django.apps import apps as django_apps

    if not django_apps.ready:
        return frozenset()
    try:
        cached = cache.get(CACHE_KEY)
    except Exception as exc:  # noqa: BLE001 — потеря Valkey не должна ломать портал
        log.warning("module cache unavailable: error=%s", type(exc).__name__)
        cached = None
    if cached is not None:
        return frozenset(cached)
    try:
        codes = frozenset(PortalModule.objects.filter(enabled=False).values_list("code", flat=True))
    except Exception as exc:  # noqa: BLE001 — реестр может ещё не существовать при ранней миграции
        log.warning("module registry unavailable: error=%s", type(exc).__name__)
        return frozenset()
    try:
        cache.set(CACHE_KEY, sorted(codes), CACHE_SECONDS)
    except Exception:  # noqa: BLE001
        pass
    return codes


def forget() -> None:
    """Сбрасывает кэш состояний; вызывается после фиксации изменения."""
    cache.delete(CACHE_KEY)
    cache.delete(PATHS_KEY)


def blocked_prefixes() -> tuple[str, ...]:
    """Префиксы адресов выключенных модулей; ошибка чтения — пусто (портал работает)."""
    from django.apps import apps as django_apps

    if not django_apps.ready:
        return ()
    try:
        cached = cache.get(PATHS_KEY)
    except Exception:  # noqa: BLE001
        cached = None
    if cached is not None:
        return tuple(cached)
    try:
        prefixes = []
        for row in PortalModule.objects.filter(enabled=False, is_system=False).values_list("url_prefixes", flat=True):
            prefixes.extend(row or [])
    except Exception as exc:  # noqa: BLE001
        log.warning("module prefixes unavailable: error=%s", type(exc).__name__)
        return ()
    prefixes = tuple(sorted(set(prefixes)))
    try:
        cache.set(PATHS_KEY, prefixes, CACHE_SECONDS)
    except Exception:  # noqa: BLE001
        pass
    return prefixes


def path_blocked(path: str) -> bool:
    """Путь под префиксом выключенного модуля: точное совпадение или `префикс + "/"`."""
    for prefix in blocked_prefixes():
        base = prefix.rstrip("/") or "/"
        if path == base or path == f"{base}/" or path.startswith(f"{base}/"):
            return True
    return False


def function_enabled(func) -> bool:
    """Показывать ли функцию точки расширения: функция чужого модуля скрывается вместе с модулем."""
    code = _module_code(func)
    if code is None or code in SYSTEM_CODES:
        return True
    return code not in disabled_codes()


def is_enabled(code: str) -> bool:
    return code in SYSTEM_CODES or code not in disabled_codes()


def registry() -> list[PortalModule]:
    return list(PortalModule.objects.order_by("order", "title"))


def toggle(code: str, *, enabled: bool, actor, ip=None) -> PortalModule:
    """Включает или выключает модуль; системный модуль и неизвестный код — отказ."""
    with transaction.atomic():
        module = PortalModule.objects.select_for_update().filter(code=code).first()
        if module is None:
            raise ValueError("Такого модуля нет.")
        if module.is_system and not enabled:
            raise ValueError("Системный модуль выключить нельзя.")
        before = module.enabled
        module.enabled = enabled
        module.save(update_fields=["enabled"])
        if before != enabled:
            audit.record("module.toggled", actor=actor, object_type="portal_module", object_id=module.code,
                         before={"enabled": before}, after={"enabled": enabled}, ip=ip)
            transaction.on_commit(forget)
    return module