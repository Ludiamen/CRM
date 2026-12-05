"""Срез 027: личная настройка меню (PLAN-027, T-27011; FR-1083…FR-1086)."""
import pytest

from apps.core.services import menu_settings
from tests import support

pytestmark = pytest.mark.django_db

ITEMS = [
    {"url": "/", "title": "Главная", "order": 0},
    {"url": "/feed/", "title": "Лента", "order": 10},
    {"url": "/tasks/", "title": "Задачи", "order": 20},
    {"url": "/kb/", "title": "База знаний", "order": 30},
]


def test_hide_and_reorder_only_for_owner():
    user, other = support.make_employee(), support.make_employee()
    menu_settings.save(user, hidden=["/kb/"], order=["/tasks/", "/feed/"])
    visible, hidden = menu_settings.apply(user, ITEMS)
    assert [item["url"] for item in visible] == ["/tasks/", "/feed/", "/"]
    assert [item["url"] for item in hidden] == ["/kb/"]
    default, no_hidden = menu_settings.apply(other, ITEMS)
    assert [item["url"] for item in default] == [item["url"] for item in ITEMS] and no_hidden == []


def test_new_item_goes_last_and_reset():
    user = support.make_employee()
    menu_settings.save(user, hidden=[], order=["/kb/", "/tasks/"])
    visible, _ = menu_settings.apply(user, ITEMS)
    assert [item["url"] for item in visible] == ["/kb/", "/tasks/", "/", "/feed/"]
    menu_settings.reset(user)
    visible, _ = menu_settings.apply(user, ITEMS)
    assert [item["url"] for item in visible] == [item["url"] for item in ITEMS]
    assert menu_settings.get(user) is None


def test_empty_save_removes_setting():
    user = support.make_employee()
    assert menu_settings.save(user, hidden=[], order=[]) is None
    assert menu_settings.get(user) is None


def test_menu_page_save_and_reset():
    """FR-1083…FR-1086: страница настройки сохраняет порядок и скрытие, сброс возвращает умолчания."""
    user = support.make_with_permissions("tasks.use")
    client = support.logged_in(user)
    page = client.get("/me/menu/")
    assert page.status_code == 200
    html = page.content.decode()
    assert "Настройка меню" in html and "Задачи" in html
    response = client.post("/me/menu/save/", {"order": ["/tasks/", "/kb/"], "hidden": ["/"]})
    assert response.status_code == 302
    setting = menu_settings.get(user)
    assert setting.order == ["/tasks/", "/kb/"] and setting.hidden == ["/"]
    shell = client.get("/me/").content.decode()
    assert shell.index("Задачи") < shell.index("База знаний")
    assert "Скрытые" in shell
    assert client.post("/me/menu/reset/").status_code == 302
    assert menu_settings.get(user) is None