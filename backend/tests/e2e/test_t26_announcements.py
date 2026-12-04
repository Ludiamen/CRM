"""Срез 026, этап 7: автосообщения в браузере (SPEC-026, FR-1074…FR-1076)."""
import re

import pytest
from playwright.sync_api import expect

from tests.e2e import helpers

pytestmark = pytest.mark.e2e


def _dismiss(page, user_id):
    page.goto(f"/staff/{user_id}/")
    card = page.locator(f'[data-card][data-user-id="{user_id}"]')
    card.locator('[data-action="dismiss"]').click()
    dialog = page.locator('#dialog-root [data-dialog="dismiss"]')
    expect(dialog).to_be_visible()
    helpers.submit(dialog.locator('form[data-form="dismiss"]'))
    expect(card.locator("[data-dismissed-badge]")).to_be_visible()


def test_t26_hire_feed_service_entry(employee, admin_page):
    person = employee(full_name="Новый В Ленте")
    admin_page.goto("/")
    expect(admin_page.locator("body")).to_contain_text("Новый В Ленте")
    expect(admin_page.locator("body")).to_contain_text("Служебная запись")


def test_t26_dismiss_chat_message(employee, admin_page):
    person = employee(full_name="Уволенный В Чате")
    _dismiss(admin_page, person.id)
    admin_page.goto("/messenger/")
    expect(admin_page.locator("body")).to_contain_text("Уволенный В Чате")
