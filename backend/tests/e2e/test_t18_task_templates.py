"""Браузерная приёмка SPEC-018 (CAP-47)."""
import secrets
import subprocess
from pathlib import Path

import pytest
from playwright.sync_api import expect

from tests.e2e import helpers_org
from tests.e2e.helpers_tasks import TASK_URL, _dismiss, create_task, open_tasks, tasks_cast

pytestmark = pytest.mark.e2e
ROOT = Path(__file__).resolve().parents[3]


def _shell(code):
    return subprocess.run(
        ["docker", "compose", "-p", "crm", "-f", str(ROOT / "deploy/docker-compose.yml"), "--profile", "dev",
         "exec", "-T", "standtools", "python", "manage.py", "shell", "-c", code],
        check=True, capture_output=True, text=True, timeout=120,
    ).stdout.strip().splitlines()[-1]


def _tick():
    # Плановый проход с управляемым моментом: время передаёт тест, а не часы стенда.
    return _shell("from django.utils import timezone; from apps.tasks.services.template_runs import run_due; "
                  "print(run_due(now=timezone.now()))")


def _make_due():
    # Имитация простоя: ближайший момент расписания уже наступил, тик не выполнялся.
    return _shell("from datetime import timedelta; from django.utils import timezone; "
                  "from apps.tasks.models import TaskTemplateSchedule as S; "
                  "s=S.objects.order_by('-pk').first(); now=timezone.now(); "
                  "s.enabled_since=now-timedelta(days=3); s.processed_at=None; "
                  "s.next_run_at=now-timedelta(days=2); s.state='active'; s.retry_not_before=None; "
                  "s.save(); print(s.pk)")


@pytest.fixture
def cast(browser, admin_page, mailpit, new_context):
    if not hasattr(browser, "task_template_cast"):
        browser.task_template_cast = tasks_cast(admin_page, mailpit, new_context)
    return browser.task_template_cast


def _card_with_checklist(page, person, title):
    task_id = create_task(page, title, assignee=person)
    field = page.get_by_role("textbox", name="Новый чек-лист")
    field.fill("Подготовка")
    field.press("Tab")
    page.keyboard.press("Enter")
    group = page.locator("[data-checklist-id]").first
    group.get_by_role("textbox", name="Новый пункт").fill("Собрать данные")
    group.get_by_role("button", name="Добавить пункт").click()
    expect(group).to_contain_text("Собрать данные")
    return task_id


def test_snapshot_and_independent_copies(cast, new_context):
    page = open_tasks(new_context(), cast.head)
    title = helpers_org.unique_name("Шаблон проверки")
    task_id = _card_with_checklist(page, cast.peer, title)
    page.get_by_role("button", name="Сохранить как шаблон").click()
    expect(page.locator("[data-template-page]")).to_be_visible()
    expect(page.locator("[data-template-page]")).to_contain_text("Собрать данные")
    template_title = page.locator("h1.page-title").inner_text()

    page.get_by_role("button", name="Создать задачу из шаблона").click()
    page.wait_for_url(TASK_URL)
    first_title = page.locator("[data-task-title]").inner_text()
    first_id = int(TASK_URL.search(page.url).group(1))
    item = page.locator("[data-checklist-item-id]").first
    expect(item).to_contain_text("не выполнен")
    page.get_by_role("button", name="Отметить выполненным: Собрать данные").click()
    expect(page.get_by_role("button", name="Снять отметку: Собрать данные")).to_be_visible()

    page.goto(f"/tasks/{task_id}/")
    page.get_by_role("button", name="Сохранить как шаблон").click()
    expect(page.locator("h1.page-title")).to_have_text(template_title)
    page.get_by_role("button", name="Создать задачу из шаблона").click()
    page.wait_for_url(TASK_URL)
    second_id = int(TASK_URL.search(page.url).group(1))
    assert first_id != second_id
    expect(page.locator("[data-checklist-item-id]").first).to_contain_text("не выполнен")
    expect(page.locator("[data-task-title]")).to_have_text(first_title)


def test_schedule_and_latest_catchup(cast, new_context):
    page = open_tasks(new_context(), cast.head)
    _card_with_checklist(page, cast.head, helpers_org.unique_name("По расписанию"))
    page.get_by_role("button", name="Сохранить как шаблон").click()
    page.get_by_role("link", name="Настроить расписание").click()
    form = page.locator("[data-template-schedule-form] form")
    form.get_by_label("Начало").fill("01.01.2020")
    form.get_by_label("Время (Москва)").fill("00:01")
    form.get_by_role("button", name="Сохранить расписание").click()
    expect(page.locator("[data-template-schedule]")).to_contain_text("Следующий запуск")
    _make_due()
    _tick()
    _tick()
    page.reload()
    rows = page.locator("[data-template-runs] li")
    expect(rows).to_have_count(1)
    expect(rows.first).to_contain_text("Создана задача")
    link = rows.first.get_by_role("link")
    link.click()
    page.wait_for_url(TASK_URL)
    expect(page.locator("article[data-task-status=new]")).to_be_visible()


def test_pause_on_denial_and_delete_keeps_task(cast, new_context, admin_page):
    page = open_tasks(new_context(), cast.head)
    _card_with_checklist(page, cast.peer, helpers_org.unique_name("С отказом"))
    page.get_by_role("button", name="Сохранить как шаблон").click()
    template_title = page.locator("h1.page-title").inner_text()
    page.get_by_role("button", name="Создать задачу из шаблона").click()
    page.wait_for_url(TASK_URL)
    kept_id = int(TASK_URL.search(page.url).group(1))

    page.goto("/tasks/templates/")
    page.get_by_role("link", name=template_title).click()
    page.get_by_role("link", name="Настроить расписание").click()
    form = page.locator("[data-template-schedule-form] form")
    form.get_by_label("Начало").fill("01.01.2020")
    form.get_by_label("Время (Москва)").fill("00:01")
    form.get_by_role("button", name="Сохранить расписание").click()
    expect(page.locator("[data-template-schedule]")).to_contain_text("Включено")
    _make_due()

    _dismiss(admin_page, cast.peer.id)
    _tick()
    page.reload()
    expect(page.locator("[data-template-schedule]")).to_contain_text("Приостановлено")
    expect(page.locator("[data-template-schedule]")).to_contain_text("assignee_dismissed")
    expect(page.locator("[data-template-runs] li").first).to_contain_text("Запуск приостановлен")
    assert _tick() == "0"

    page.get_by_role("button", name="Удалить шаблон").click()
    expect(page.locator("[data-templates-page]")).to_be_visible()
    page.goto(f"/tasks/{kept_id}/")
    expect(page.locator("article[data-task-status=new]")).to_be_visible()
