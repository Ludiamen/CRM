"""Браузерная приёмка связей и Ганта SPEC-023 (T-23014)."""
import calendar
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from playwright.sync_api import expect

from tests.e2e import helpers, helpers_notify, helpers_org
from tests.e2e.helpers_tasks import create_task, open_card, open_tasks, tasks_cast

pytestmark = pytest.mark.e2e
GROUP_URL = re.compile(r"/groups/(\d+)/$")


@pytest.fixture
def cast(browser, admin_page, mailpit, new_context):
    if not hasattr(browser, "task_gantt_cast"):
        browser.task_gantt_cast = tasks_cast(admin_page, mailpit, new_context)
    return browser.task_gantt_cast


def _open(new_context, account, path):
    return helpers_notify.open_tab(new_context(), account, url=path, wait_ws=False)


def _create_group(page, *, privacy="open"):
    page.goto("/groups/new/")
    form = page.locator('form[data-form="group"]')
    expect(form).to_be_visible()
    form.locator('[name="title"]').fill(helpers_org.unique_name("Гант группы"))
    form.locator('[name="privacy"]').select_option(privacy)
    form.locator('button[type="submit"]').click()
    page.wait_for_url(GROUP_URL)
    return int(GROUP_URL.search(page.url).group(1))


def _create_task(page, title, *, assignee, group=None, deadline=None):
    """Общий create_task плюс локальное назначение группы через карточку."""
    task_id = create_task(
        page, title, assignee=assignee,
        deadline=deadline.strftime("%d.%m.%Y") if deadline else None,
    )
    if group is not None:
        form = page.locator('form[data-form="task-group"]')
        form.locator('[name="group"]').select_option(str(group))
        with page.expect_response(
            lambda response: response.request.method == "POST"
            and response.url.endswith(f"/tasks/{task_id}/")
        ):
            form.locator('button[type="submit"]').click()
        expect(page.locator(f'[data-task-group] a[href="/groups/{group}/"]')).to_be_visible()
    return task_id


def _month():
    today = datetime.now(ZoneInfo("Europe/Moscow")).date()
    return today.strftime("%Y-%m"), today.replace(day=calendar.monthrange(today.year, today.month)[1])


def _add_link(page, predecessor, *, error=None):
    form = page.locator('[data-form="task-link-create"]')
    expect(form).to_be_visible()
    form.locator('[name="depends_on"]').select_option(str(predecessor))
    expect(form.locator('[name="type"]')).to_have_value("fs")
    with page.expect_response(
        lambda response: response.request.method == "POST" and response.url.endswith("/links/")
    ):
        form.locator('button[type="submit"]').click()
    if error:
        alert = page.locator("[data-task-links] [role=alert]")
        expect(alert).to_have_attribute("data-code", error)
        expect(alert).not_to_be_empty()
    else:
        expect(page.locator(f'[data-task-link] a[href="/tasks/{predecessor}/"]')).to_be_visible()
        expect(page.locator("[data-task-links] [role=alert]")).to_have_count(0)


def _assert_bar(page, task_id, title):
    expect(page.locator(f'[data-gantt-task="{task_id}"]')).to_contain_text(title)
    bar = page.locator(f'.gantt-scale a[href="/tasks/{task_id}/"] .gantt-bar')
    expect(bar).to_have_count(1)
    assert float(bar.get_attribute("width")) > 0


def test_add_link_and_reject_cycle(cast, new_context):
    """Связь у обоих концов, обратная пара и транзитивный цикл запрещены."""
    page = open_tasks(new_context(), cast.employee)
    first_title = helpers_org.unique_name("Предшественник")
    second_title = helpers_org.unique_name("Последователь")
    first = _create_task(page, first_title, assignee=cast.employee)
    second = _create_task(page, second_title, assignee=cast.employee)
    _add_link(page, first)
    expect(page.locator("[data-task-link]")).to_contain_text("Завершение → Начало")
    first_card = open_card(new_context(), cast.employee, first)
    expect(first_card.locator(f'[data-task-link] a[href="/tasks/{second}/"]')).to_contain_text(second_title)
    _add_link(first_card, second, error="link_reverse")
    expect(first_card.locator("[data-task-link]")).to_have_count(1)

    third = _create_task(page, helpers_org.unique_name("Третья в цепи"), assignee=cast.employee)
    _add_link(page, second)
    first_card.goto(f"/tasks/{first}/")
    _add_link(first_card, third, error="link_cycle")
    first_card.reload()
    expect(first_card.locator("[data-task-link]")).to_have_count(1)
    expect(first_card.locator(f'[data-task-link] a[href="/tasks/{third}/"]')).to_have_count(0)
    second_card = open_card(new_context(), cast.employee, second)
    expect(second_card.locator("[data-task-link]")).to_have_count(2)
    expect(second_card.locator(f'[data-task-link] a[href="/tasks/{first}/"]')).to_contain_text(first_title)


def test_gantt_month_and_group_filter(cast, new_context):
    """Месяц, фильтр, полосы, стрелка и отдельный список без срока."""
    page = open_tasks(new_context(), cast.employee)
    group = _create_group(page)
    month, deadline = _month()
    titles = [helpers_org.unique_name(prefix) for prefix in ("Полоса А", "Полоса Б", "Без срока", "Другая группа")]
    first = _create_task(page, titles[0], assignee=cast.employee, group=group, deadline=deadline)
    second = _create_task(page, titles[1], assignee=cast.employee, group=group, deadline=deadline)
    _add_link(page, first)
    _create_task(page, titles[2], assignee=cast.employee, group=group)
    outside = _create_task(page, titles[3], assignee=cast.employee, deadline=deadline)
    page.goto("/tasks/")
    page.get_by_role("link", name="Диаграмма Ганта", exact=True).click()
    page.wait_for_url(re.compile(r"/tasks/gantt/"))
    expect(page.locator('[data-tasks-page="gantt"]')).to_be_visible()
    _assert_bar(page, outside, titles[3])
    form = page.locator(".gantt-filters")
    form.locator('[name="month"]').fill(month)
    form.locator('[name="group"]').select_option(str(group))
    with page.expect_navigation():
        form.locator('button[type="submit"]').click()
    expect(form.locator('[name="month"]')).to_have_value(month)
    expect(form.locator('[name="group"]')).to_have_value(str(group))
    expect(page.locator("[data-gantt-task]")).to_have_count(2)
    _assert_bar(page, first, titles[0])
    _assert_bar(page, second, titles[1])
    expect(page.locator("[data-gantt-link]")).to_have_count(1)
    expect(page.locator("[data-gantt-link]")).to_contain_text("FS")
    expect(page.locator('section[aria-label="Без срока"]')).to_contain_text(titles[2])
    expect(page.locator('[data-tasks-page="gantt"]')).not_to_contain_text(titles[3])
    next_url = page.locator('[data-gantt-nav="next"]').get_attribute("href")
    page.locator('[data-gantt-nav="next"]').click()
    page.wait_for_url(lambda url: url.endswith(next_url))
    expect(page.locator("[data-empty-state=gantt]")).to_be_visible()
    expect(form.locator('[name="group"]')).to_have_value(str(group))
    page.locator('[data-gantt-nav="prev"]').click()
    page.wait_for_url(re.compile(rf"month={month}"))
    _assert_bar(page, first, titles[0])


def test_invisible_task_not_shown(cast, new_context):
    """Даже существующая связь не раскрывает закрытую задачу участнику другого отдела."""
    owner = open_tasks(new_context(), cast.head)
    group = _create_group(owner, privacy="closed")
    month, deadline = _month()
    hidden_title = helpers_org.unique_name("Скрытая задача")
    hidden = _create_task(owner, hidden_title, assignee=cast.head, group=group, deadline=deadline)
    visible = _create_task(owner, helpers_org.unique_name("Видимая задача"), assignee=cast.employee, deadline=deadline)
    _add_link(owner, hidden)
    viewer = open_card(new_context(), cast.employee, visible)
    expect(viewer.locator("[data-task-link]")).to_have_count(0)
    assert hidden_title not in viewer.content()
    assert f"/tasks/{hidden}/" not in viewer.content()
    expect(viewer.locator(f'[name="depends_on"] option[value="{hidden}"]')).to_have_count(0)
    response = helpers_org.direct_post(viewer, f"/tasks/{visible}/links/", {
        "action": "create", "depends_on": str(hidden), "type": "fs",
    })
    assert response.status == 200
    assert helpers_org.has_alert(response)
    assert 'data-code="link_task_missing"' in response.text()
    assert hidden_title not in response.text()
    assert f"/tasks/{hidden}/" not in response.text()
    denied = helpers_org.direct_get(viewer, f"/tasks/{hidden}/")
    assert denied.status == 404
    assert hidden_title not in denied.text()
    viewer.goto(f"/tasks/gantt/?month={month}")
    expect(viewer.locator(f'[data-gantt-task="{visible}"]')).to_be_visible()
    expect(viewer.locator(f'[data-gantt-task="{hidden}"]')).to_have_count(0)
    assert hidden_title not in viewer.content()
    assert f"/tasks/{hidden}/" not in viewer.content()


def test_360_gantt(cast, new_context):
    """На телефоне прокручивается шкала, а не страница или карточка."""
    page = open_tasks(new_context(), cast.employee)
    group = _create_group(page)
    month, deadline = _month()
    title = helpers_org.unique_name("Длинное название задачи для мобильной диаграммы " * 2)
    first = _create_task(page, title, assignee=cast.employee, group=group, deadline=deadline)
    _create_task(page, helpers_org.unique_name("Вторая мобильная"), assignee=cast.employee, group=group, deadline=deadline)
    _add_link(page, first)
    page.set_viewport_size({"width": 360, "height": 800})
    expect(page.locator("[data-task-links]")).to_be_visible()
    assert helpers.no_horizontal_scroll(page), "карточка шире 360 px"
    page.goto(f"/tasks/gantt/?month={month}&group={group}")
    _assert_bar(page, first, title)
    assert helpers.no_horizontal_scroll(page), "страница Ганта шире 360 px"
    scale = page.locator(".gantt-scale")
    expect(scale).to_be_visible()
    assert scale.evaluate("node => node.scrollWidth > node.clientWidth"), "шкала не имеет внутренней прокрутки"
    assert scale.evaluate("node => ['auto', 'scroll'].includes(getComputedStyle(node).overflowX)")
    scale.evaluate("node => { node.scrollLeft = node.scrollWidth; }")
    assert scale.evaluate("node => node.scrollLeft > 0"), "шкалу нельзя прокрутить"
    assert helpers.no_horizontal_scroll(page), "прокрутка шкалы расширила страницу"


def test_archive_read_only(cast, new_context):
    """Архив сохраняет связь, скрывает формы и отклоняет оба вида POST."""
    page = open_tasks(new_context(), cast.employee)
    group = _create_group(page)
    first = _create_task(page, helpers_org.unique_name("Архивный предшественник"), assignee=cast.employee, group=group)
    second = _create_task(page, helpers_org.unique_name("Архивный последователь"), assignee=cast.employee, group=group)
    _add_link(page, first)
    link_id = page.locator("[data-task-link]").get_attribute("data-task-link")
    third = _create_task(page, helpers_org.unique_name("Архивная третья"), assignee=cast.employee, group=group)
    page.goto(f"/groups/{group}/")
    with page.expect_navigation():
        page.locator('form:has(input[value="archive"]) button').click()
    expect(page.locator(".badge", has_text="Архив")).to_be_visible()
    for task_id, other in ((first, second), (second, first)):
        card = open_card(new_context(), cast.employee, task_id)
        expect(card.locator(f'[data-task-link="{link_id}"] a[href="/tasks/{other}/"]')).to_be_visible()
        expect(card.locator("[data-task-links] form")).to_have_count(0)
    for payload in (
        {"action": "create", "depends_on": str(third), "type": "fs"},
        {"action": "delete", "link": link_id},
    ):
        response = helpers_org.direct_post(card, f"/tasks/{second}/links/", payload)
        assert response.status == 200
        assert helpers_org.has_alert(response)
        assert 'data-code="group_archived"' in response.text()
    card.reload()
    expect(card.locator("[data-task-link]")).to_have_count(1)
    expect(card.locator(f'[data-task-link="{link_id}"]')).to_be_visible()
    third_card = open_card(new_context(), cast.employee, third)
    expect(third_card.locator("[data-task-link]")).to_have_count(0)
