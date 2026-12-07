"""Срез 027: модели, миграция, права и реестр модулей (PLAN-027, T-27001…T-27003; FR-1078, FR-1087,
FR-1090, FR-1094, FR-1098, FR-1102)."""
import pytest

from tests import support
from tests.support import model

pytestmark = pytest.mark.django_db

MODULE_CODES = {
    "core", "org", "notify", "search", "feed", "messenger", "tasks", "calendar", "instructions",
    "approvals", "groups", "knowledge", "lists", "servicedesk", "automation", "announcements", "integrations",
    "disk", "documents", "collabs",
}
SYSTEM = {"core", "org", "notify", "search"}


def test_portal_tables_and_defaults():
    """Модели среза созданы миграцией, уникальности и умолчания на месте."""
    PortalSettings = model("core.PortalSettings")
    row = PortalSettings.objects.get()
    assert row.search_stats_days == 90
    assert model("core.IPRule").objects.count() == 0
    assert model("core.Favorite").objects.count() == 0
    assert model("core.MenuSetting").objects.count() == 0
    assert model("core.CustomField").objects.count() == 0
    assert model("core.CustomFieldValue").objects.count() == 0
    assert model("core.QueryStat").objects.count() == 0


def test_new_permissions_and_admin_role():
    """FR-1102: два права созданы и выданы встроенному администратору идемпотентно."""
    Permission = model("core.Permission")
    Role = model("core.Role")
    for code, title in (("modules.manage", "Включать и отключать модули"),
                        ("fields.manage", "Настраивать пользовательские поля")):
        permission = Permission.objects.get(code=code)
        assert permission.title == title
    admin = Role.objects.get(name=support.ADMIN_ROLE, is_builtin=True)
    assert {"modules.manage", "fields.manage"} <= set(admin.permissions.values_list("code", flat=True))
    manager = Role.objects.get(name=support.MANAGER_ROLE, is_builtin=True)
    assert not {"modules.manage", "fields.manage"} & set(manager.permissions.values_list("code", flat=True))


def test_module_registry_seed_and_system_flags():
    """FR-1090…FR-1092: строка на каждый модуль, системные помечены, префиксы заданы."""
    PortalModule = model("core.PortalModule")
    rows = {row.code: row for row in PortalModule.objects.all()}
    assert set(rows) == MODULE_CODES
    assert {code for code, row in rows.items() if row.is_system} == SYSTEM
    assert all(row.enabled for row in rows.values())
    assert rows["feed"].url_prefixes == ["/feed/", "/settings/feed/"]
    assert rows["servicedesk"].url_prefixes == ["/request/", "/tickets/", "/servicedesk/"]
    assert rows["announcements"].url_prefixes == []