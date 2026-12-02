"""Браузерная приёмка потоков SPEC-022 (T-22017), без импорта приложения."""
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from playwright.sync_api import expect

from tests.e2e import helpers, helpers_notify, helpers_org
from tests.e2e.helpers_tasks import TASK_URL, create_task, open_card, open_tasks, tasks_cast

pytestmark = pytest.mark.e2e
GROUP_URL = re.compile(r"/groups/(\d+)/$")


@pytest.fixture
def cast(browser, admin_page, mailpit, new_context):
    if not hasattr(browser, "task_flow_cast"):
        browser.task_flow_cast = tasks_cast(admin_page, mailpit, new_context)
    return browser.task_flow_cast


def _open(new_context, account, path="/groups/"):
    page = helpers_notify.open_tab(new_context(), account, url=path, wait_ws=False)
    expect(page.locator("#top-bar")).to_be_visible()
    return page


def _create_group(page, title):
    page.goto("/groups/new/")
    form = page.locator('form[data-form="group"]')
    expect(form).to_be_visible()
    form.locator('[name="title"]').fill(title)
    form.locator('[name="privacy"]').select_option("open")
    form.locator('button[type="submit"]').click()
    page.wait_for_url(GROUP_URL)
    return int(GROUP_URL.search(page.url).group(1))


def _join(new_context, account, group_id):
    page = _open(new_context, account, f"/groups/{group_id}/")
    with page.expect_navigation():
        page.locator("[data-group-join] button").click()
    expect(page.locator(f'[data-member-id="{account.id}"]')).to_be_visible()
    return page


def _save_flow(page, *, mode="queue", workdays=3, distributor=None):
    form = page.locator("[data-flow-form]")
    expect(form).to_be_visible()
    form.locator('[name="mode"]').select_option(mode)
    form.locator('[name="workdays"]').fill(str(workdays))
    if distributor is not None:
        form.locator('[name="distributor"]').select_option(str(distributor.id))
    with page.expect_navigation():
        form.locator('button[value="save"]').click()
    expect(page.locator("[data-group-flow] [role=alert]")).to_have_count(0)
    expect(page.locator('[data-flow-form] button[value="disable"]')).to_be_visible()
    expect(page.locator('[data-flow-form] [name="mode"]')).to_have_value(mode)
    expect(page.locator('[data-flow-form] [name="workdays"]')).to_have_value(str(workdays))


def _select_task_group(page, group_id):
    """Выбор группы новой задачи с ожиданием реальной HTMX-подстановки."""
    form = page.locator('form[data-form="task-new"]')
    with page.expect_response(
        lambda response: "/tasks/new/" in response.url
        and response.request.headers.get("hx-request") == "true"
        and response.status == 200
    ):
        form.locator('[data-task-field="group"]').select_option(str(group_id))
    expect(form.locator("[data-flow-hint]")).to_have_text("Исполнителя назначит поток")
    expect(form.locator('[data-task-field="assignee"]')).to_have_count(0)


def _create_flow_task(page, group_id, title):
    # create_task не принимает группу; не переносим уже созданную задачу:
    # поток обязан сработать именно при создании.
    page.goto("/tasks/new/")
    form = page.locator('form[data-form="task-new"]')
    expect(form).to_be_visible()
    form.locator('[data-task-field="title"]').fill(title)
    _select_task_group(page, group_id)
    form.locator('button[type="submit"]').first.click()
    page.wait_for_url(TASK_URL)
    return int(TASK_URL.search(page.url).group(1))


def _assert_task(page, account, group_id):
    expect(page.locator("[data-task-assignee]")).to_have_text(account.full_name)
    expect(page.locator(f'[data-task-group] a[href="/groups/{group_id}/"]')).to_be_visible()


def _calendar_deadline(page, start, workdays):
    """Независимый расчёт по видимым дням календаря, без изменения стенда."""
    day, year, kinds = start, None, {}
    remaining = workdays
    for _ in range(5000):
        day += timedelta(days=1)
        if day.year != year:
            year = day.year
            page.goto(f"/calendar/?year={year}")
            calendar = page.locator("[data-calendar-year]")
            expect(calendar).to_have_attribute("data-year", str(year))
            kinds = calendar.locator("td[data-date]").evaluate_all(
                "cells => Object.fromEntries(cells.map(c => [c.dataset.date, c.dataset.dayKind]))"
            )
        kind = kinds[day.isoformat()]
        if kind in ("work", "workday", "short"):
            remaining -= 1
            if remaining == 0:
                return day.isoformat()
    raise AssertionError("В календаре не найден срок за 5000 дней")


def test_queue_assigns_next_and_sets_deadline(cast, new_context):
    """Два новых задания: порядок ФИО, системное назначение и три рабочих дня."""
    title = helpers_org.unique_name("Очередь потока")
    owner = _open(new_context, cast.admin)
    group_id = _create_group(owner, title)
    _join(new_context, cast.peer, group_id)
    employee = _join(new_context, cast.employee, group_id)
    owner.goto(f"/groups/{group_id}/")
    _save_flow(owner)
    expected_queue = sorted((cast.employee, cast.peer), key=lambda person: (person.full_name.lower(), int(person.id)))
    expect(owner.locator(".group-flow-queue li")).to_have_text([person.full_name for person in expected_queue])
    start = datetime.now(ZoneInfo("Europe/Moscow")).date()
    deadline = _calendar_deadline(owner, start, 3)

    for person in expected_queue:
        task_id = _create_flow_task(employee, group_id, helpers_org.unique_name("Задание очереди"))
        card = open_card(new_context(), cast.employee, task_id)
        _assert_task(card, person, group_id)
        expect(card.locator("[data-deadline]")).to_have_attribute("data-deadline", deadline)
    assert datetime.now(ZoneInfo("Europe/Moscow")).date() == start, "прогон пересёк московскую полночь"
    owner.goto(f"/groups/{group_id}/")
    expect(owner.locator(".group-flow-summary")).to_contain_text(expected_queue[-1].full_name)


def test_manual_distributor_and_fallback(cast, new_context):
    """После исключения распределителя новые задачи уходят владельцу."""
    owner = _open(new_context, cast.admin)
    group_id = _create_group(owner, helpers_org.unique_name("Ручной поток"))
    _join(new_context, cast.peer, group_id)
    owner.goto(f"/groups/{group_id}/")
    _save_flow(owner, mode="manual", distributor=cast.peer)
    first_id = _create_flow_task(owner, group_id, helpers_org.unique_name("Распределителю"))
    _assert_task(open_card(new_context(), cast.admin, first_id), cast.peer, group_id)
    owner.goto(f"/groups/{group_id}/")
    with owner.expect_navigation():
        owner.locator(f'[data-member-id="{cast.peer.id}"] form:has(input[value="remove"]) button').click()
    expect(owner.locator(f'[data-member-id="{cast.peer.id}"]')).to_have_count(0)
    second_id = _create_flow_task(owner, group_id, helpers_org.unique_name("Резерв владельца"))
    _assert_task(open_card(new_context(), cast.admin, second_id), cast.admin, group_id)
    _assert_task(open_card(new_context(), cast.admin, first_id), cast.peer, group_id)
    owner.goto(f"/groups/{group_id}/")
    expect(owner.locator('[data-flow-form] [name="mode"]')).to_have_value("manual")


def test_empty_queue_fallback_and_notification(cast, new_context):
    """Пустая очередь: владелец, прежний режим и портальное уведомление."""
    owner = _open(new_context, cast.admin)
    group_id = _create_group(owner, helpers_org.unique_name("Пустая очередь"))
    _save_flow(owner)
    expect(owner.locator(".group-flow-queue")).to_contain_text("Очередь пуста")
    watcher = helpers_notify.open_watcher(new_context, cast.admin, spy=False)
    before = helpers_notify.bell_count(watcher)
    task_id = _create_flow_task(owner, group_id, helpers_org.unique_name("Задание без очередников"))
    _assert_task(open_card(new_context(), cast.admin, task_id), cast.admin, group_id)
    helpers_notify.wait_bell_count(watcher, before + 1)
    watcher.goto("/notifications/")
    note = watcher.locator("[data-notification]").filter(
        has=watcher.locator('[data-field="kind"]', has_text="В потоке некому назначить задачу")
    ).first
    expect(note).to_be_visible()
    note.locator("[data-open]").click()
    watcher.wait_for_url(re.compile(rf"/tasks/{task_id}/$"))
    owner.goto(f"/groups/{group_id}/")
    expect(owner.locator('[data-flow-form] [name="mode"]')).to_have_value("queue")


def test_template_group_task_joins_flow(cast, new_context):
    """Личный шаблон хранит группу; поток важнее сохранённого исполнителя."""
    owner = _open(new_context, cast.admin)
    group_id = _create_group(owner, helpers_org.unique_name("Шаблон и поток"))
    _join(new_context, cast.peer, group_id)
    owner.goto(f"/groups/{group_id}/")
    _save_flow(owner)
    page = open_tasks(new_context(), cast.admin)
    source_id = create_task(page, helpers_org.unique_name("Личный шаблон потока"), assignee=cast.admin)
    page.locator('[data-form="template-from-task"] button').click()
    page.wait_for_url(re.compile(r"/tasks/templates/\d+/$"))
    form = page.locator('[data-form="template-edit"]')
    form.locator('select[name="group"]').select_option(str(group_id))
    with page.expect_navigation():
        form.locator('button[type="submit"]').click()
    expect(form.locator('select[name="group"]')).to_have_value(str(group_id))
    expect(form.locator('select[name="assignee"]')).to_have_value(str(cast.admin.id))
    page.locator('[data-form="template-create"] button').click()
    page.wait_for_url(TASK_URL)
    task_id = int(TASK_URL.search(page.url).group(1))
    assert task_id != source_id
    _assert_task(open_card(new_context(), cast.admin, task_id), cast.peer, group_id)
    owner.goto(f"/groups/{group_id}/")
    expect(owner.locator(f'[data-task-id="{task_id}"]')).to_be_visible()


def test_flow_settings_roles_and_archive(cast, new_context):
    """Владелец и модератор меняют поток; участник и архив — только чтение."""
    owner = _open(new_context, cast.admin)
    group_id = _create_group(owner, helpers_org.unique_name("Права потока"))
    moderator = _join(new_context, cast.peer, group_id)
    member = _join(new_context, cast.employee, group_id)
    owner.goto(f"/groups/{group_id}/")
    _save_flow(owner)
    with owner.expect_navigation():
        owner.locator(f'[data-member-id="{cast.peer.id}"] form:has(input[value="moderator"]) button').click()
    expect(owner.locator(f'[data-member-id="{cast.peer.id}"]')).to_have_attribute("data-role", "moderator")
    moderator.reload()
    _save_flow(moderator, workdays=4)
    member.reload()
    expect(member.locator("[data-group-flow]")).to_be_visible()
    expect(member.locator(".group-flow-summary")).to_contain_text("4")
    expect(member.locator("[data-group-flow] form")).to_have_count(0)
    owner.reload()
    expect(owner.locator('[data-flow-form] [name="workdays"]')).to_have_value("4")
    with owner.expect_navigation():
        owner.locator('form:has(input[value="archive"]) button').click()
    expect(owner.locator(".badge", has_text="Архив")).to_be_visible()
    for page in (owner, moderator, member):
        page.reload()
        expect(page.locator("[data-group-flow]")).to_be_visible()
        expect(page.locator(".group-flow-summary")).to_contain_text("Включён")
        expect(page.locator("[data-group-flow] form")).to_have_count(0)
    with owner.expect_navigation():
        owner.locator('form:has(input[value="restore"]) button').click()
    expect(owner.locator('[data-flow-form] button[value="disable"]')).to_be_visible()
    expect(owner.locator('[data-flow-form] [name="workdays"]')).to_have_value("4")


def test_360_flow_section(cast, new_context):
    """Карточка, очередь и форма потока помещаются в 360 px."""
    owner = _open(new_context, cast.admin)
    group_id = _create_group(owner, helpers_org.unique_name("Мобильный поток"))
    _join(new_context, cast.employee, group_id)
    _join(new_context, cast.peer, group_id)
    owner.goto(f"/groups/{group_id}/")
    _save_flow(owner)
    owner.set_viewport_size({"width": 360, "height": 800})
    flow = owner.locator("[data-group-flow]")
    expect(flow).to_be_visible()
    expect(flow.locator(".group-flow-queue li")).to_have_count(2)
    expect(flow.locator("[data-flow-form]")).to_be_visible()
    assert helpers.no_horizontal_scroll(owner), "карточка потока прокручивается по горизонтали на 360 px"
    assert flow.evaluate("node => node.scrollWidth <= node.clientWidth"), "раздел потока шире 360 px"
