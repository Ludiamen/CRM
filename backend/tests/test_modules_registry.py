"""Срез 027: служба реестра модулей и фильтр точек расширения (PLAN-027, T-27003/T-27004/T-27018;
FR-1090…FR-1093)."""
import pytest

from apps.core import extensions
from apps.core.services import modules
from tests import support
from tests.support import model

pytestmark = pytest.mark.django_db


def _fake(module="apps.feed.views"):
    def func():
        return []
    func.__module__ = module
    return func


def test_toggle_and_cache(django_capture_on_commit_callbacks):
    """FR-1090, FR-1092: выключение и включение, кэш сбрасывается после фиксации, журнал."""
    admin = support.make_admin()
    modules.forget()
    assert modules.disabled_codes() == frozenset()
    with django_capture_on_commit_callbacks(execute=True):
        modules.toggle("feed", enabled=False, actor=admin)
    assert modules.disabled_codes() == frozenset({"feed"})
    assert not modules.is_enabled("feed")
    event = model("core.AuditEvent").objects.get(action="module.toggled", object_id="feed")
    assert event.before == {"enabled": True} and event.after == {"enabled": False}
    with django_capture_on_commit_callbacks(execute=True):
        modules.toggle("feed", enabled=True, actor=admin)
    assert modules.disabled_codes() == frozenset()
    assert model("core.PortalModule").objects.get(code="feed").enabled is True


def test_system_and_unknown_modules_refused():
    """FR-1092: системный модуль и неизвестный код не переключаются."""
    admin = support.make_admin()
    for code in ("core", "org", "notify", "search"):
        with pytest.raises(ValueError):
            modules.toggle(code, enabled=False, actor=admin)
    with pytest.raises(ValueError):
        modules.toggle("nope", enabled=False, actor=admin)
    assert modules.is_enabled("core") and modules.is_enabled("org")


def test_registered_skips_disabled_module(django_capture_on_commit_callbacks):
    """FR-1091: функция выключенного модуля не возвращается точкой; функция ядра остаётся."""
    admin = support.make_admin()
    feed_func, core_func = _fake("apps.feed.views"), _fake("apps.core.views")
    with extensions.empty():
        extensions.register("menu_items", feed_func)
        extensions.register("menu_items", core_func)
        assert feed_func in extensions.registered("menu_items") and core_func in extensions.registered("menu_items")
        with django_capture_on_commit_callbacks(execute=True):
            modules.toggle("feed", enabled=False, actor=admin)
        assert feed_func not in extensions.registered("menu_items")
        assert core_func in extensions.registered("menu_items")
        with django_capture_on_commit_callbacks(execute=True):
            modules.toggle("feed", enabled=True, actor=admin)
        assert feed_func in extensions.registered("menu_items")


def test_unknown_module_functions_stay_visible():
    """Функция не из приложения (например, тестовая) не скрывается."""
    func = _fake("tests.some_module")
    with extensions.empty():
        extensions.register("menu_items", func)
        assert extensions.registered("menu_items") == [func]