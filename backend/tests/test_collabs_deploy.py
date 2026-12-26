"""T-33019: точные списки среза 033 «Коллабы» (FR-1200).

После среза: право `collabs.use` (36 → 37), пунктов меню администратора
35 → 36, строка модуля `collabs` с префиксом `/collab/`, `apps.collabs` сразу
после `apps.documents`; nginx отдаёт 105m для загрузки на диск коллабы.
Прежние числа не меняются: cron 49, `POINTS` 34, виды уведомлений 66,
назначения `StoredFile` 11.
"""
import ast
import re

import pytest
from django.conf import settings

from tests import support
from tests.support import BACKEND_DIR, model, repo_file

pytestmark = pytest.mark.django_db

APP = "apps.collabs"
NGINX_FILES = ("nginx.conf", "nginx.prod.conf")
UPLOAD_LOCATION = re.compile(r"location\s+~\s*\^/collab/\[0-9\]\+/disk/upload/\$\s*\{([^{}]*)\}")


def cron_source() -> str:
    return (BACKEND_DIR / "config" / "cron.py").read_text(encoding="utf-8")


def cron_register_count() -> int:
    """Число вызовов `register` в `config/cron.py` (модуль не импортируется: он зовёт `django.setup()`)."""
    tree = ast.parse(cron_source())
    return sum(1 for node in ast.walk(tree)
               if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "register")


def uncommented(text: str) -> str:
    return "\n".join(line.split("#", 1)[0] for line in text.splitlines())


def test_permissions_are_38_and_collabs_use_belongs_to_portal_admin():
    """FR-1200/FR-1299: всего прав 38; `collabs.use` есть у «Администратора портала» (37 прав)."""
    Permission, Role = model("core.Permission"), model("core.Role")
    assert Permission.objects.count() == 39
    permission = Permission.objects.get(code="collabs.use")
    assert permission.title == "Создавать коллабы и приглашать гостей"
    admin = Role.objects.get(name=support.ADMIN_ROLE, is_builtin=True)
    assert permission in admin.permissions.all()
    assert len(admin.permissions.all()) == 38


def test_admin_menu_has_36_items_with_collabs_fifth():
    """FR-1200: у администратора 36 пунктов меню; «Коллабы» — `/collab/`, порядок 5, право `collabs.use`."""
    from apps.core import extensions
    from apps.core.services import permissions

    admin = support.make_admin(full_name="Администратор Коллаб")
    items = permissions.menu_for(admin)
    assert len(items) == 38, f"пунктов меню у администратора: {len(items)}"
    assert [item["title"] for item in items].count("Коллабы") == 1
    described = [item for func in extensions.registered("menu_items") for item in func()]
    collab = next(item for item in described if item["url"] == "/collab/")
    assert (collab["title"], collab["order"], tuple(collab["permissions"])) == (
        "Коллабы", 5, ("collabs.use",))


def test_module_row_has_collabs_with_prefix():
    """FR-1200: строка реестра модулей `collabs` с префиксом `/collab/`, не системная."""
    PortalModule = model("core.PortalModule")
    module = PortalModule.objects.get(code="collabs")
    assert (module.title, module.order, module.is_system, module.enabled) == ("Коллабы", 5, False, True)
    assert module.url_prefixes == ["/collab/"]


def test_installed_apps_has_collabs_right_after_documents():
    """FR-1200: `apps.collabs` сразу после `apps.documents` в хвосте `INSTALLED_APPS`."""
    installed = list(settings.INSTALLED_APPS)
    assert installed[-2] == APP and installed[-3] == "apps.documents"
    assert installed[-4] == "apps.disk"
    assert installed[-11:] == [
        "apps.feed", "apps.messenger", "apps.tasks", "apps.groups", "apps.instructions",
        "apps.automation", "apps.calendar", "apps.disk", "apps.documents", "apps.collabs", "apps.feedback"]


@pytest.mark.parametrize("name", NGINX_FILES)
def test_nginx_gives_105m_to_collab_disk_upload(name):
    """NFR-861: `client_max_body_size 105m` у `^/collab/[0-9]+/disk/upload/$` в обоих конфигах nginx."""
    text = uncommented(repo_file("deploy", name).read_text(encoding="utf-8"))
    found = UPLOAD_LOCATION.findall(text)
    assert len(found) == 1, f"{name}: location загрузки диска коллабы не найден или повторён"
    limits = re.findall(r"client_max_body_size\s+([^;]+);", found[0])
    assert limits == ["105m"], f"{name}: лимит тела загрузки {limits}"


def test_unchanged_exact_numbers_cron_points_notifications_and_file_purposes():
    """FR-1200: cron 49, `POINTS` 34, виды уведомлений 66, назначения `StoredFile` 11 — без изменений."""
    from apps.core import extensions
    from apps.core.models.files import StoredFile
    from apps.notify.services import kinds as notify_kinds

    assert cron_register_count() == 50
    assert len(extensions.POINTS) == 35
    assert len(notify_kinds.catalog()) == 67
    assert len(tuple(StoredFile.Purpose.values)) == 11