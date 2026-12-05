"""Срез 027, этап 7: портал и поиск в браузере (SPEC-027, FR-1078…FR-1101, FR-1104)."""
import uuid
from urllib.parse import quote

import pytest
from playwright.sync_api import expect

from tests.e2e import helpers_tasks

pytestmark = pytest.mark.e2e


def _tag() -> str:
    return uuid.uuid4().hex[:8]


def test_t27_favorites_add_and_remove(employee):
    """FR-1078…FR-1082: задача в избранном видна владельцу и убирается."""
    tag = _tag()
    person = employee(full_name=f"Избранный {tag}")
    task_id = helpers_tasks.create_task(person.page, f"Избранная {tag}")
    person.page.locator("[data-task-favorite]").click()
    person.page.wait_for_load_state()
    person.page.goto("/me/favorites/")
    expect(person.page.locator("[data-favorites-list]")).to_contain_text(f"Избранная {tag}")
    person.page.locator("[data-favorite]").first.locator("button", has_text="Убрать").click()
    person.page.wait_for_load_state()
    expect(person.page.locator("[data-favorites-empty]")).to_be_visible()


def test_t27_menu_hide_and_reset(employee):
    """FR-1083…FR-1086: скрытие пункта, раздел «Скрытые», возврат по умолчанию."""
    person = employee(full_name=f"Меню {_tag()}")
    person.page.goto("/me/menu/")
    row = person.page.locator('[data-menu-row][data-url="/kb/"]')
    row.locator("[data-menu-hide]").check()
    person.page.locator("form[data-menu-form] button[type=submit]").click()
    person.page.wait_for_load_state()
    person.page.goto("/me/")
    expect(person.page.locator(".menu-hidden")).to_be_visible()
    person.page.goto("/me/menu/")
    person.page.locator("[data-menu-reset-open]").click()
    expect(person.page.locator("[data-menu-reset-dialog]")).to_be_visible()
    person.page.locator("[data-menu-reset]").click()
    person.page.wait_for_load_state()
    person.page.goto("/me/")
    expect(person.page.locator('.menu-item[href="/kb/"]')).to_be_visible()


def test_t27_stop_list_add_and_remove(admin_page):
    """FR-1087…FR-1089: правило добавляется, показывается и снимается."""
    address = f"203.0.113.{20 + uuid.uuid4().int % 200}"
    admin_page.goto("/settings/security/ip/")
    form = admin_page.locator("form[action='/settings/security/ip/']").first
    form.locator("#id_address").fill(address)
    form.locator("#id_comment").fill("браузерная проверка")
    form.locator("button", has_text="Закрыть адрес").click()
    admin_page.wait_for_load_state()
    expect(admin_page.locator("[data-ip-rules]")).to_contain_text(address)
    try:
        admin_page.locator("[data-ip-rules] tr", has_text=address).locator("button", has_text="Снять").click()
        admin_page.wait_for_load_state()
        expect(admin_page.get_by_text("Стоп-лист пуст")).to_be_visible()
    finally:
        if admin_page.locator("[data-ip-rules] tr", has_text=address).count():
            admin_page.locator("[data-ip-rules] tr", has_text=address).locator("button", has_text="Снять").click()


def test_t27_module_toggle_hides_feed(admin_page):
    """FR-1090…FR-1093: выключенная лента исчезает из меню, её страница — 404; включение возвращает."""
    admin_page.goto("/settings/modules/")
    row = admin_page.locator('[data-module="feed"]')
    try:
        row.locator("button", has_text="Выключить").click()
        admin_page.wait_for_load_state()
        admin_page.goto("/")
        expect(admin_page.locator('.menu-item[title="Лента"]')).to_have_count(0)
        admin_page.goto("/feed/new/")
        expect(admin_page.locator("h1")).to_contain_text("Не найдено")
    finally:
        admin_page.goto("/settings/modules/")
        row = admin_page.locator('[data-module="feed"]')
        if row.locator("button", has_text="Включить").count():
            row.locator("button", has_text="Включить").click()
            admin_page.wait_for_load_state()


def test_t27_custom_field_on_task(admin_page, employee):
    """FR-1094…FR-1097: поле задачи создаётся в настройках и заполняется в карточке."""
    tag = _tag()
    code = f"field_{tag}"
    admin_page.goto("/settings/fields/")
    form = admin_page.locator("form[action='/settings/fields/']").first
    form.locator("#id_entity").select_option("task")
    form.locator("#id_code").fill(code)
    form.locator("#id_title").fill(f"Поле {tag}")
    form.locator("button", has_text="Создать поле").click()
    admin_page.wait_for_load_state()
    row = admin_page.locator(f'[data-field="{code}"]')
    expect(row).to_be_visible()
    assert row.locator('input[name="title"]').input_value() == f"Поле {tag}"
    person = employee(full_name=f"Полевой {tag}")
    task_id = helpers_tasks.create_task(person.page, f"Полевая {tag}")
    person.page.locator(f'[name="{code}"]').fill(f"значение {tag}")
    person.page.locator("form[data-form=task-custom] button[type=submit]").click()
    person.page.wait_for_load_state()
    expect(person.page.locator(f'[data-custom-field="{code}"]')).to_contain_text(f"значение {tag}")


def test_t27_search_stats_zero_result(admin_page, employee):
    """FR-1098…FR-1101: запрос без результата виден в отчёте, без сотрудника."""
    phrase = f"нетответа {_tag()}"
    person = employee(full_name=f"Ищущий {_tag()}")
    person.page.goto(f"/search/?q={quote(phrase)}")
    expect(person.page.locator('[data-empty-state="search"]')).to_be_visible()
    admin_page.goto("/settings/search-stats/?zero=1")
    table = admin_page.locator("[data-search-stats]")
    expect(table).to_contain_text(phrase)
    assert "Сотрудник" not in table.inner_text()
