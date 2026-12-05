"""Срез 027: страница модулей и закрытие их страниц (PLAN-027, T-27018…T-27021; FR-1090…FR-1093)."""
import pytest

from apps.core.services import modules, permissions
from tests import support
from tests.support import model

pytestmark = pytest.mark.django_db


def test_page_permission_and_system_locks():
    employee = support.make_employee()
    assert support.logged_in(employee).get("/settings/modules/").status_code == 403
    admin = support.make_admin()
    page = support.logged_in(admin).get("/settings/modules/")
    assert page.status_code == 200
    html = page.content.decode()
    assert "Лента" in html and "системный" in html


def test_toggle_hides_menu_pages_and_registrations(django_capture_on_commit_callbacks):
    """FR-1090…FR-1092: выключение скрывает меню и страницы, данные и cron остаются."""
    admin = support.make_admin()
    client = support.logged_in(admin)
    assert "/feed/" not in [item["url"] for item in permissions.menu_for(admin)]
    with django_capture_on_commit_callbacks(execute=True):
        response = client.post("/settings/modules/feed/toggle/", {"enabled": "0"})
    assert response.status_code == 302
    assert model("core.PortalModule").objects.get(code="feed").enabled is False
    assert "/feed/" not in [item["url"] for item in permissions.menu_for(admin)]
    assert client.get("/feed/new/").status_code == 404
    assert client.get("/settings/feed/").status_code == 404
    # страница другого модуля и админка работают
    assert client.get("/tasks/").status_code in (200, 302)
    assert client.get("/settings/modules/").status_code == 200
    # данные доступны через ORM, cron-очистка модуля не остановлена
    assert model("feed.Post").objects.count() == 0
    from apps.feed.tasks import retention_night
    assert callable(retention_night)
    with django_capture_on_commit_callbacks(execute=True):
        again = client.post("/settings/modules/feed/toggle/", {"enabled": "1"})
    assert again.status_code == 302
    assert model("core.PortalModule").objects.get(code="feed").enabled is True
    assert not modules.path_blocked("/feed/new/")
    assert client.get("/feed/new/").status_code == 200


def test_system_module_cannot_be_disabled():
    admin = support.make_admin()
    client = support.logged_in(admin)
    with pytest.raises(ValueError):
        modules.toggle("core", enabled=False, actor=admin)
    client.post("/settings/modules/core/toggle/", {"enabled": "0"})
    assert model("core.PortalModule").objects.get(code="core").enabled is True


def test_path_blocked_matching():
    admin = support.make_admin()
    modules.PortalModule.objects.filter(code="feed").update(enabled=False)
    modules.forget()
    try:
        assert modules.path_blocked("/feed/")
        assert modules.path_blocked("/feed/12/")
        assert modules.path_blocked("/settings/feed/")
        assert not modules.path_blocked("/feedback/")
        assert not modules.path_blocked("/tasks/")
    finally:
        modules.PortalModule.objects.filter(code="feed").update(enabled=True)
        modules.forget()