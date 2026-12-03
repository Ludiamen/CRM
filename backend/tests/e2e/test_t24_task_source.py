"""Браузерная приёмка «задача из источника» SPEC-024 (T-24016)."""
import pytest
from playwright.sync_api import expect

from tests.e2e import helpers_feed as feed
from tests.e2e import helpers_messenger as msg
from tests.e2e import helpers_notify
from tests.e2e import helpers_tasks as tasks

pytestmark = pytest.mark.e2e


@pytest.fixture
def cast(browser, admin_page, mailpit, new_context):
    if not hasattr(browser, "task_source_cast"):
        browser.task_source_cast = tasks.tasks_cast(admin_page, mailpit, new_context)
    return browser.task_source_cast


def _create_from_link(page, link) -> str:
    link.click()
    page.wait_for_url("**/tasks/new/**")
    form = page.locator('form[data-form="task-new"]')
    expect(form).to_be_visible()
    expect(page.locator("[data-task-source]")).to_be_visible()
    expect(form.locator('input[name="source_type"]')).to_have_count(1)
    form.locator('button[type="submit"]').click()
    page.wait_for_url("**/tasks/*/")
    return page.url


def test_task_from_post(cast, new_context):
    page = helpers_notify.open_tab(new_context(), cast.employee, url="/")
    post_id = feed.publish(page, "Задача из записи: проверить доступ к папке")
    link = page.locator(f'#feed-post-{post_id} [data-action="create-task"]').first
    expect(link).to_be_visible()
    card_url = _create_from_link(page, link)
    task_id = int(card_url.rstrip("/").rsplit("/", 1)[-1])
    expect(page.locator("[data-task-source-link]")).to_be_visible()
    expect(page.locator("[data-task-source-link]")).to_have_attribute("href", f"/feed/{post_id}/")
    page.goto(f"/feed/{post_id}/")
    expect(page.locator("[data-feed-service]").first).to_be_visible()
    assert f"№{task_id}" in page.locator("body").inner_text()


def test_task_from_comment(cast, new_context):
    page = helpers_notify.open_tab(new_context(), cast.employee, url="/")
    post_id = feed.publish(page, "Запись с комментарием")
    comment_id = feed.add_comment(page, post_id, "Комментарий как источник задачи")
    link = page.locator(f'#c{comment_id} [data-action="create-task"]').first
    expect(link).to_be_visible()
    _create_from_link(page, link)
    expect(page.locator("[data-task-source-link]")).to_be_visible()


def test_task_from_chat_message(cast, admin_page):
    page = msg.open_messenger(admin_page.context, cast.admin)
    page.goto("/messenger/")
    page.get_by_role("link", name="Общий чат").first.click()
    message_text = "Сообщение для задачи из чата"
    message_id = msg.write(page, message_text)
    menu = page.locator(f'#m{message_id} [data-message-menu]').first
    menu.click()
    link = page.locator(f'#m{message_id} [data-action="create-task"]').first
    expect(link).to_be_visible()
    _create_from_link(page, link)
    expect(page.locator("[data-task-source-link]")).to_be_visible()


def test_source_block_after_source_lost(cast, new_context):
    page = helpers_notify.open_tab(new_context(), cast.employee, url="/")
    post_id = feed.publish(page, "Запись будет удалена")
    link = page.locator(f'#feed-post-{post_id} [data-action="create-task"]').first
    card_url = _create_from_link(page, link)
    page.goto(f"/feed/{post_id}/")
    page.locator(f'#feed-post-{post_id} [data-action="post-delete"]').first.click()
    confirm = page.locator(f'#feed-post-{post_id} form[data-form="feed-post-delete"] button[type="submit"]')
    expect(confirm).to_be_visible()
    confirm.click()
    expect(page.locator(f"#feed-post-{post_id}")).to_have_count(0, timeout=15000)
    page.goto(card_url)
    expect(page.locator("[data-task-source-unavailable]")).to_be_visible()
    page.set_viewport_size({"width": 360, "height": 740})
    expect(page.locator("[data-task-source]")).to_be_visible()
    assert "<style" not in page.content()
