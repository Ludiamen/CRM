"""Срез 029, этап 4: опросы в браузере (SPEC-029, FR-1124…FR-1131, FR-1134)."""
import re
import uuid

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e


def _tag() -> str:
    return uuid.uuid4().hex[:8]


def _create_poll(admin_page, title, *, anonymous=False, multi=True):
    admin_page.goto("/polls/new/")
    admin_page.locator("#id_title").fill(title)
    admin_page.locator("#id_anonymity").select_option("anonymous" if anonymous else "named")
    admin_page.locator("[data-add-question]").click()
    first = admin_page.locator('[data-question][data-index="0"]')
    second = admin_page.locator('[data-question][data-index="1"]')
    first.locator('input[name$="_text"]').fill("Первый вопрос")
    while first.locator("[data-option] input").count() < 2:
        first.locator("[data-add-option]").click()
    first.locator("[data-option] input").nth(0).fill("Да")
    first.locator("[data-option] input").nth(1).fill("Нет")
    second.locator('input[name$="_text"]').fill("Второй вопрос")
    while second.locator("[data-option] input").count() < 2:
        second.locator("[data-add-option]").click()
    if multi:
        second.locator('input[name$="_multiple"]').check()
    second.locator("[data-option] input").nth(0).fill("Раз")
    second.locator("[data-option] input").nth(1).fill("Два")
    admin_page.locator("[data-poll-submit]").click()
    admin_page.wait_for_url(re.compile(r"/polls/\d+/$"))
    return int(re.search(r"/polls/(\d+)/", admin_page.url).group(1))


def test_t29_create_and_vote(admin_page, employee):
    """FR-1124…FR-1130: модератор создаёт, сотрудник голосует и видит результаты."""
    tag = _tag()
    poll_id = _create_poll(admin_page, f"Опрос {tag}")
    voter = employee(full_name=f"Избиратель{tag}")
    voter.page.goto(f"/polls/{poll_id}/")
    questions = voter.page.locator("[data-poll-question]")
    questions.nth(0).locator("input").first.check()
    questions.nth(1).locator("input").nth(0).check()
    voter.page.locator('[data-poll-vote] button[type=submit]').click()
    voter.page.wait_for_load_state()
    expect(voter.page.locator("[data-poll-results]")).to_be_visible()
    expect(voter.page.locator("[data-poll-results]")).to_contain_text("1 · 100%")


def test_t29_anonymous_hides_names(admin_page, employee):
    """FR-1129/1131: в анонимном опросе имён нет в результатах."""
    tag = _tag()
    poll_id = _create_poll(admin_page, f"Анонимный {tag}", anonymous=True)
    voter = employee(full_name=f"Тайный{tag}")
    voter.page.goto(f"/polls/{poll_id}/")
    questions = voter.page.locator("[data-poll-question]")
    questions.nth(0).locator("input").first.check()
    questions.nth(1).locator("input").first.check()
    voter.page.locator("[data-poll-vote] button[type=submit]").click()
    voter.page.wait_for_load_state()
    section = voter.page.locator("[data-poll-results]")
    expect(section).to_be_visible()
    assert voter.full_name not in section.inner_text()


def test_t29_mobile_360(admin_page, employee):
    """FR-1135: список и опрос без горизонтальной прокрутки на 360 px."""
    tag = _tag()
    poll_id = _create_poll(admin_page, f"Мобильный {tag}")
    voter = employee(full_name=f"Мобильный{tag}")
    voter.page.set_viewport_size({"width": 360, "height": 800})
    voter.page.goto(f"/polls/{poll_id}/")
    assert voter.page.evaluate("document.documentElement.scrollWidth") <= 360
    voter.page.goto("/polls/")
    assert voter.page.evaluate("document.documentElement.scrollWidth") <= 360