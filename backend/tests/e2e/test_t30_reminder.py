"""Срез 030, этап 3: напоминание о сообщении в браузере (SPEC-030, FR-1138…FR-1147)."""
import re
import uuid

import pytest
from playwright.sync_api import expect

from tests.e2e import helpers_messenger, helpers_sd

pytestmark = pytest.mark.e2e


def _tag() -> str:
    return uuid.uuid4().hex[:8]


def _dialog(admin_page, employee, new_context, mailpit):
    """Два сотрудника и личный диалог: возвращает (страница Алисы, страница Бориса, номер чата)."""
    tag = _tag()
    alice = employee(full_name=f"Алиса{tag}")
    bob = employee(full_name=f"Борис{tag}")
    page = helpers_messenger.open_messenger(new_context(), alice)
    chat_id = helpers_messenger.start_dialog(page, bob)
    bob_page = helpers_messenger.open_chat(new_context(), bob, chat_id)
    return page, bob_page, chat_id


def _open_form(page):
    """Открыть меню сообщения и форму напоминания; вернуть форму."""
    article = page.locator("article[data-message-id]").filter(has_text="Здравствуйте").first
    expect(article).to_be_visible()
    article.locator("details[data-message-menu] > summary").click()
    article.locator("details[data-message-reminder] > summary").click()
    form = article.locator("form[action$='/remind/']")
    expect(form).to_be_visible()
    return article, form


def test_t30_reminder_preset_delivered(admin_page, employee, new_context, mailpit):
    """FR-1138…FR-1142: пресет ставит напоминание, обход доставляет его в портал."""
    _, bob_page, _chat_id = _dialog(admin_page, employee, new_context, mailpit)
    article, form = _open_form(bob_page)
    form.locator('input[name="preset"][value="20m"]').check()
    form.get_by_role("button", name="Сохранить").click()
    expect(article.locator("[data-reminder-pending]")).to_be_visible()

    line = helpers_sd._stand_command("e2e_reminder_due")
    assert re.fullmatch(r"reminder_due: shifted=\d+ notified=[1-9]\d*", line), line

    bob_page.reload()
    expect(bob_page.locator("[data-reminder-pending]")).to_have_count(0)
    bob_page.goto("/messenger/notifications/")
    note = bob_page.locator("[data-notification]").filter(has_text="Вы просили напомнить")
    expect(note.first).to_be_visible()


def test_t30_custom_error_and_cancel(admin_page, employee, new_context, mailpit):
    """FR-1139/1140: прошлое время даёт ошибку, ожидающее напоминание отменяется."""
    _, bob_page, _chat_id = _dialog(admin_page, employee, new_context, mailpit)
    article, form = _open_form(bob_page)
    form.locator('input[name="preset"][value="custom"]').check()
    form.locator('input[name="remind_custom"]').fill("2020-01-01T10:00")
    form.get_by_role("button", name="Сохранить").click()
    expect(bob_page.locator('[data-error="remind_at"]')).to_contain_text("должно быть в будущем")

    article, form = _open_form(bob_page)
    form.locator('input[name="preset"][value="20m"]').check()
    form.get_by_role("button", name="Сохранить").click()
    expect(bob_page.locator("[data-reminder-pending]")).to_be_visible()
    bob_page.locator("article:has([data-reminder-pending]) details[data-message-menu] > summary").first.click()
    bob_page.get_by_role("button", name="Отменить напоминание").first.click()
    expect(bob_page.locator("[data-reminder-pending]")).to_have_count(0)


def test_t30_mobile_360(admin_page, employee, new_context, mailpit):
    """FR-1147: форма напоминания не даёт горизонтальной прокрутки на 360 px."""
    _, bob_page, _chat_id = _dialog(admin_page, employee, new_context, mailpit)
    bob_page.set_viewport_size({"width": 360, "height": 800})
    _article, form = _open_form(bob_page)
    assert bob_page.evaluate("document.documentElement.scrollWidth") <= 360
    expect(form.locator('input[name="remind_custom"]')).to_be_visible()