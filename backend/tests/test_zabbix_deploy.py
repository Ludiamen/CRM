"""T-34013: точные списки среза 034 «Zabbix» (SPEC-034; FR-1212).

После среза: права **37** без изменений, пунктов меню администратора **36 → 37**
(«Настройки Zabbix», order 69, `settings.portal`), заданий cron **46 → 47**
(`zabbix_retention`, очередь `maintenance`, `30 4 * * *`, 600 с); `POINTS` **34**,
виды уведомлений **66** и назначения `StoredFile` **11** не выросли. `apps.integrations.zabbix`
стоит сразу после `apps.integrations.mail`; строки реестра модулей у интеграции нет.
Отдельно проверяются адреса страницы и webhook, шаблон, миграция и данные установки
критичностей: важность события (`Высокая`/`Средняя`/`Низкая`) обязана находиться.
"""
import ast

import pytest
from django.conf import settings
from django.urls import resolve

from tests import support
from tests.support import BACKEND_DIR, model, repo_file

pytestmark = pytest.mark.django_db

APP = "apps.integrations.zabbix"
MAIL = "apps.integrations.mail"


def cron_source() -> str:
    return (BACKEND_DIR / "config" / "cron.py").read_text(encoding="utf-8")


def cron_calls() -> list:
    """Вызовы `register` в `config/cron.py` (модуль не импортируется: он зовёт `django.setup()`)."""
    tree = ast.parse(cron_source())
    return [node for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "register"]


def cron_options(node) -> dict:
    return {kw.arg: ast.literal_eval(kw.value) for kw in node.keywords if isinstance(kw.value, ast.Constant)}


def test_permissions_stay_37_and_admin_keeps_36():
    """FR-1212: всего прав 37 без нового права; у «Администратора портала» по-прежнему 36."""
    Permission, Role = model("core.Permission"), model("core.Role")
    assert Permission.objects.count() == 37
    admin = Role.objects.get(name=support.ADMIN_ROLE, is_builtin=True)
    assert len(admin.permissions.all()) == 36


def test_admin_menu_has_37_items_with_zabbix_settings_order_69():
    """FR-1201, FR-1212: меню администратора 36 → 37; пункт Zabbix — order 69, значок настроек, `settings.portal`."""
    from apps.core import extensions
    from apps.core.services import permissions

    admin = support.make_admin(full_name="Администратор Zabbix")
    items = permissions.menu_for(admin)
    assert len(items) == 37, f"пунктов меню у администратора: {len(items)}"
    assert [item["title"] for item in items].count("Настройки Zabbix") == 1
    described = [item for func in extensions.registered("menu_items") for item in func()]
    zabbix = next(item for item in described if item["url"] == "/settings/zabbix/")
    assert (zabbix["title"], zabbix["order"], tuple(zabbix["permissions"]), zabbix["icon"]) == (
        "Настройки Zabbix", 69, ("settings.portal",), "icons/gear.html")


def test_cron_has_47_registers_and_zabbix_retention():
    """FR-1211, FR-1212: cron 47 → 48; `zabbix_retention` — `maintenance`, `30 4 * * *`, 600 с; срез 037 добавил `platform_heartbeat`."""
    calls = cron_calls()
    assert len(calls) == 48, f"вызовов register {len(calls)}"
    found = [node for node in calls if cron_options(node).get("name") == "zabbix_retention"]
    assert len(found) == 1, "нет ровно одной записи zabbix_retention"
    node = found[0]
    assert isinstance(node.args[0], ast.Name) and node.args[0].id == "zabbix_retention"
    options = cron_options(node)
    assert options == {"queue_name": "maintenance", "cron": "30 4 * * *", "name": "zabbix_retention",
                       "job_timeout": 600}
    assert "from apps.integrations.zabbix.tasks import zabbix_retention" in cron_source()


def test_unchanged_exact_numbers_points_notifications_file_purposes():
    """FR-1212: `POINTS` 34, виды уведомлений 66, назначения `StoredFile` 11 — без изменений."""
    from apps.core import extensions
    from apps.core.models.files import StoredFile
    from apps.notify.services import kinds as notify_kinds

    assert len(extensions.POINTS) == 35
    assert len(notify_kinds.catalog()) == 66
    assert len(tuple(StoredFile.Purpose.values)) == 11


def test_installed_apps_has_zabbix_right_after_mail_and_no_module_row():
    """FR-1201, FR-1212: приложение сразу после `apps.integrations.mail`; строки реестра модулей нет."""
    installed = list(settings.INSTALLED_APPS)
    assert installed.index(APP) == installed.index(MAIL) + 1
    assert installed[installed.index(APP) + 1] == "apps.servicedesk"
    assert not model("core.PortalModule").objects.filter(code="zabbix").exists()


def test_zabbix_urls_template_and_migration_exist():
    """FR-1201: страница `/settings/zabbix/` и `POST /api/zabbix/events/` разворачиваются; шаблон и миграция на месте."""
    assert resolve("/settings/zabbix/").view_name == "zabbix:settings"
    assert resolve("/api/zabbix/events/").view_name == "zabbix:events"
    assert repo_file("backend", "templates", "settings", "zabbix.html").is_file()
    assert (BACKEND_DIR / "apps" / "integrations" / "zabbix" / "migrations" / "0001_initial.py").is_file()


def test_install_data_has_all_priority_names_used_by_severity_mapping():
    """FR-1204, FR-1206: установка даёт активные «Высокая», «Средняя», «Низкая» — отказ `priority_missing` не наступит."""
    Priority = model("servicedesk.Priority")
    for name in ("Высокая", "Средняя", "Низкая"):
        row = Priority.objects.filter(name=name, archived=False).first()
        assert row is not None, f"нет активной критичности «{name}»: важность Zabbix не отобразится"