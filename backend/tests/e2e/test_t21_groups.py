"""Браузерная приёмка SPEC-021 «Группы и проекты» (T-21015)."""
import re

import pytest
from playwright.sync_api import expect

from tests.e2e import helpers_notify, helpers_org
from tests.e2e.helpers_tasks import create_task, open_card, open_tasks, tasks_cast

pytestmark = pytest.mark.e2e
GROUP_URL = re.compile(r"/groups/(\d+)/$")


@pytest.fixture
def cast(browser, admin_page, mailpit, new_context):
    if not hasattr(browser, "groups_cast"):
        browser.groups_cast = tasks_cast(admin_page, mailpit, new_context)
    return browser.groups_cast


def _open(context, account, path="/groups/"):
    context.clear_cookies()
    helpers_notify.adopt_session(context, account)
    page = context.new_page()
    page.goto(path)
    page.wait_for_load_state()
    return page


def _create(page, title, *, kind="group", privacy="open"):
    page.goto("/groups/new/")
    form = page.locator('form[data-form="group"]')
    expect(form).to_be_visible()
    form.locator('input[name="title"]').fill(title)
    form.locator('select[name="kind"]').select_option(kind)
    form.locator('select[name="privacy"]').select_option(privacy)
    form.locator('button[type="submit"]').click()
    page.wait_for_url(GROUP_URL)
    return int(GROUP_URL.search(page.url).group(1))


def test_create_open_and_closed_group_and_minimal_card(cast, new_context):
    """Приёмка 1–2: создание, открытая в списке, закрытая не видна, краткая карточка."""
    employee = _open(new_context(), cast.employee)
    open_title = helpers_org.unique_name("Открытая команда")
    closed_title = helpers_org.unique_name("Закрытая команда")
    open_id = _create(employee, open_title, privacy="open")
    closed_id = _create(employee, closed_title, privacy="closed")

    outsider = _open(new_context(), cast.outsider)
    body = outsider.content()
    assert open_title in body
    assert closed_title not in body
    closed = _open(new_context(), cast.outsider, f"/groups/{closed_id}/")
    expect(closed.locator("[data-group-description]")).to_have_count(1)
    expect(closed.locator("[data-group-request]")).to_be_visible()
    expect(closed.locator("[data-member-id]")).to_have_count(0)
    assert f"/groups/{open_id}/" in body


def test_request_approved(cast, new_context):
    """Приёмка 2/4: заявка незнакомца и одобрение владельцем."""
    owner = _open(new_context(), cast.employee)
    group_id = _create(owner, helpers_org.unique_name("Заявки"), privacy="closed")
    guest = _open(new_context(), cast.outsider, f"/groups/{group_id}/")
    guest.locator('[data-group-request] input[name="message"]').fill("Хочу в команду")
    guest.locator("[data-group-request] button").click()
    guest.wait_for_load_state()
    expect(guest.locator("[data-request-pending]")).to_be_visible()

    owner = _open(new_context(), cast.employee, f"/groups/{group_id}/")
    row = owner.locator(f'[data-request-user="{cast.outsider.id}"]')
    expect(row).to_be_visible()
    row.locator('form:has(input[value="approve"]) button').click()
    owner.wait_for_load_state()
    expect(owner.locator(f'[data-member-id="{cast.outsider.id}"]')).to_be_visible()
    guest = _open(new_context(), cast.outsider, f"/groups/{group_id}/")
    expect(guest.locator("[data-group-request]")).to_have_count(0)


def test_invite_accept_and_remove(cast, new_context):
    """Приёмка 3/4: приглашение, принятие и исключение участника."""
    owner = _open(new_context(), cast.employee)
    group_id = _create(owner, helpers_org.unique_name("Приглашения"), privacy="open")
    owner = _open(new_context(), cast.employee, f"/groups/{group_id}/")
    owner.locator('[data-group-invite] select[name="user"]').select_option(str(cast.peer.id))
    owner.locator("[data-group-invite] button").click()
    owner.wait_for_load_state()

    peer = _open(new_context(), cast.peer)
    assert "Приглашения" in peer.content()
    peer.locator(f'[data-invite-group="{group_id}"] form:has(input[value="accept"]) button').click()
    peer.wait_for_load_state()

    owner = _open(new_context(), cast.employee, f"/groups/{group_id}/")
    member = owner.locator(f'[data-member-id="{cast.peer.id}"]')
    expect(member).to_be_visible()
    member.locator('form:has(input[value="remove"]) button').click()
    owner.wait_for_load_state()
    expect(owner.locator(f'[data-member-id="{cast.peer.id}"]')).to_have_count(0)


def test_task_in_group_filter_and_archive(cast, new_context):
    """Приёмка 5/6: задача в группе, фильтр и архивная группа."""
    owner = _open(new_context(), cast.employee)
    group_id = _create(owner, helpers_org.unique_name("Задачи группы"), privacy="open")
    page = open_tasks(new_context(), cast.employee)
    task_id = create_task(page, helpers_org.unique_name("Групповая задача"), assignee=cast.employee)
    card = open_card(new_context(), cast.employee, task_id)
    group_form = card.locator('form[data-form="task-group"]')
    group_form.locator('select[name="group"]').select_option(str(group_id))
    group_form.locator('button[type="submit"]').click()
    card.wait_for_load_state()
    page = _open(new_context(), cast.employee, f"/groups/{group_id}/")
    expect(page.locator(f'[data-task-id="{task_id}"]')).to_be_visible()
    listing = _open(new_context(), cast.employee, f"/tasks/?group={group_id}")
    assert "Групповая задача" in listing.content()

    owner = _open(new_context(), cast.employee, f"/groups/{group_id}/")
    owner.locator('form:has(input[value="archive"]) button').click()
    owner.wait_for_load_state()
    expect(owner.locator(".badge", has_text="Архив")).to_be_visible()
