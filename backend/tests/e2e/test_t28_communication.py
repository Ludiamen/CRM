"""Срез 028, этап 5: реакции, закрепления и «поделиться» в браузере (SPEC-028, FR-1107…FR-1117)."""
import re
import uuid

import pytest
from playwright.sync_api import expect

from tests.e2e import helpers_feed, helpers_messenger

pytestmark = pytest.mark.e2e


def _tag() -> str:
    return uuid.uuid4().hex[:8]


def _dialog(employee, tag):
    first, second = employee(full_name=f"Реактор{tag}"), employee(full_name=f"Читатель{tag}")
    chat_id = helpers_messenger.start_dialog(first.page, second)
    return first, second, chat_id


def test_t28_reaction_on_message(employee):
    """FR-1107…FR-1109: реакция ставится и видна в чате без перезагрузки."""
    tag = _tag()
    first, second, chat_id = _dialog(employee, tag)
    second.page.goto(f"/messenger/chats/{chat_id}/")
    article = second.page.locator("article[data-message-id]").first
    article.locator('[data-reaction="like"]').click()
    expect(second.page.locator('[data-reaction="like"][aria-pressed="true"]')).to_be_visible()
    expect(second.page.locator('[data-reaction-count="like"]')).to_have_text("1")
    first.page.goto(f"/messenger/chats/{chat_id}/")
    expect(first.page.locator('[data-reaction-count="like"]')).to_have_text("1")


def test_t28_pin_dialog_and_message(employee):
    """FR-1110/1111: личный пин чата и полоса закреплённого сообщения."""
    tag = _tag()
    first, second, chat_id = _dialog(employee, tag)
    first.page.goto("/messenger/")
    pin = first.page.locator(f'li[data-chat-id="{chat_id}"] [data-pin-chat]')
    pin.click()
    first.page.wait_for_load_state()
    expect(first.page.locator(f'li[data-chat-id="{chat_id}"][data-pinned="1"]')).to_be_visible()
    first.page.goto(f"/messenger/chats/{chat_id}/")
    first.page.locator("article[data-message-id] summary").first.click()
    first.page.locator('[data-action="pin"]').click()
    first.page.wait_for_load_state()
    expect(first.page.locator("[data-pinned-message]")).to_be_visible()
    first.page.locator("[data-unpin-message]").click()
    first.page.wait_for_load_state()
    expect(first.page.locator("[data-pinned-message]")).to_have_count(0)


def test_t28_share_post_with_colleague(employee, new_context):
    """FR-1113…FR-1116: пересылка записи новому получателю и уведомление."""
    tag = _tag()
    author, peer = employee(full_name=f"Автор{tag}"), employee(full_name=f"Получатель{tag}")
    author.storage_state = author.page.context.storage_state()
    peer.storage_state = peer.page.context.storage_state()
    author_page = helpers_feed.open_feed(new_context(), author)
    post_id = helpers_feed.publish(author_page, f"Запись для пересылки {tag}",
                                   to=[("person", author.full_name)])
    author_page.locator(f'#feed-post-{post_id} [data-action="post-share"]').click()
    author_page.wait_for_url(re.compile(r"/share/$"))
    field = author_page.locator('input[data-feed-picker="to"]')
    field.fill("")
    field.press_sequentially(peer.full_name, delay=30)
    option = author_page.locator(f'[data-feed-pick-list] [data-pick-label="{peer.full_name}"]').first
    expect(option).to_be_visible()
    option.click()
    expect(author_page.locator('form [data-to-pill]')).to_have_count(1)
    author_page.locator("[data-share-submit]").click()
    author_page.wait_for_load_state()
    assert author_page.url.rstrip("/").endswith(f"/feed/{post_id}") and "/share/" not in author_page.url, author_page.url
    peer_page = helpers_feed.open_card(new_context(), peer, post_id)
    expect(peer_page.get_by_text(f"Запись для пересылки {tag}")).to_be_visible()


def test_t28_mobile_360(employee):
    """NFR-823: реакции и закрепление не дают горизонтальной прокрутки на 360 px."""
    tag = _tag()
    first, second, chat_id = _dialog(employee, tag)
    second.page.goto(f"/messenger/chats/{chat_id}/")
    second.page.set_viewport_size({"width": 360, "height": 800})
    assert second.page.evaluate("document.documentElement.scrollWidth") <= 360
    second.page.locator('[data-reaction="like"]').click()
    assert second.page.evaluate("document.documentElement.scrollWidth") <= 360