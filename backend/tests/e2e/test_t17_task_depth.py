"""Браузерная приёмка SPEC-017."""
import subprocess
from pathlib import Path

import pytest
from playwright.sync_api import expect

from tests.e2e import helpers_org
from tests.e2e.helpers_tasks import TASK_URL, create_task, open_card, open_tasks, tasks_cast

pytestmark = pytest.mark.e2e


@pytest.fixture
def cast(browser, admin_page, mailpit, new_context):
    if not hasattr(browser, "task_depth_cast"):
        browser.task_depth_cast = tasks_cast(admin_page, mailpit, new_context)
    return browser.task_depth_cast


def _add_observer(task_id, user_id):
    # В обычной форме задач нет настройки наблюдателей: готовим только тестовые данные.
    root = Path(__file__).resolve().parents[3]
    code = (
        "from apps.tasks.models import TaskMember; "
        f"TaskMember.objects.create(task_id={int(task_id)}, user_id={int(user_id)}, role='observer')"
    )
    subprocess.run(
        ["docker", "compose", "-p", "crm", "-f", str(root / "deploy/docker-compose.yml"), "--profile", "dev",
         "exec", "-T", "standtools", "python", "manage.py", "shell", "-c", code],
        check=True, capture_output=True, timeout=60,
    )


def _subtask(page, title, *, assignee):
    page.get_by_role("link", name="Создать подзадачу").click()
    form = page.locator('form[data-form="task-new"]')
    form.get_by_label("Название").fill(title)
    form.get_by_label("Исполнитель").select_option(str(assignee.id))
    form.get_by_role("button", name="Создать", exact=True).click()


def _set_done(page):
    form = page.locator('[data-form="task-status"]')
    form.locator('select[name="status"]').select_option("done")
    form.locator('button[type="submit"]').click()
    expect(page.locator("article[data-task-status=done]")).to_be_visible()


def test_checklists_and_roles(cast, new_context):
    page = open_tasks(new_context(), cast.head)
    task_id = create_task(page, helpers_org.unique_name("Проверки"), assignee=cast.peer)
    _add_observer(task_id, cast.outsider.id)
    for title in ("Подготовка", "Проверка"):
        field = page.get_by_role("textbox", name="Новый чек-лист")
        field.fill(title)
        field.press("Tab")
        expect(page.get_by_role("button", name="Добавить чек-лист")).to_be_focused()
        page.keyboard.press("Enter")
        expect(page.get_by_role("heading", name=title, exact=True)).to_be_visible()
    checklist = page.locator("[data-checklist-id]").filter(has=page.get_by_role("heading", name="Подготовка"))
    for title in ("Ящик", "Акт"):
        checklist.get_by_role("textbox", name="Новый пункт").fill(title)
        checklist.get_by_role("button", name="Добавить пункт").click()
        expect(checklist.locator("[data-checklist-item-id]").filter(has_text=title)).to_be_visible()

    assignee_page = open_card(new_context(), cast.peer, task_id)
    assignee_page.get_by_role("button", name="Отметить выполненным: Ящик").click()
    expect(assignee_page.get_by_role("button", name="Снять отметку: Ящик")).to_be_visible()
    expect(assignee_page.locator("[data-checklist-item-id]").first).to_contain_text("Ящик")
    observer_page = open_card(new_context(), cast.outsider, task_id)
    expect(observer_page.locator("[data-checklist-item-id]").first).to_contain_text("Ящик — выполнен")
    expect(observer_page.locator("[data-task-checklists] button")).to_have_count(0)
    assignee_page.get_by_role("button", name="Снять отметку: Ящик").click()
    expect(assignee_page.get_by_role("button", name="Отметить выполненным: Ящик")).to_be_visible()


def test_subtask_assignment_visibility_and_statuses(cast, new_context):
    page = open_tasks(new_context(), cast.head)
    parent_id = create_task(page, helpers_org.unique_name("Родитель"))
    _add_observer(parent_id, cast.outsider.id)
    child_title = helpers_org.unique_name("Подзадача")
    _subtask(page, child_title, assignee=cast.outsider)
    expect(page.locator('[data-error="assignee"]')).to_be_visible()
    page.get_by_label("Исполнитель").select_option(str(cast.peer.id))
    page.get_by_role("button", name="Создать", exact=True).click()
    page.wait_for_url(TASK_URL)
    expect(page.locator("[data-task-title]")).to_have_text(child_title)
    child_id = int(TASK_URL.search(page.url).group(1))
    expect(page.locator("[data-task-relations]").get_by_role("link", name=f"№{parent_id}", exact=False)).to_be_visible()
    _set_done(page)

    page.goto(f"/tasks/{parent_id}/")
    expect(page.locator("article[data-task-status=new]")).to_be_visible()
    expect(page.get_by_role("link", name=f"№{child_id} — {child_title}")).to_be_visible()
    observer_page = open_card(new_context(), cast.outsider, parent_id)
    expect(observer_page.get_by_role("link", name="Создать подзадачу")).to_have_count(0)
    expect(observer_page.locator(f'a[href="/tasks/{child_id}/"]')).to_have_count(0)


def test_deleted_parent_keeps_child_and_audit(cast, new_context, admin_page):
    page = open_tasks(new_context(), cast.head)
    parent_id = create_task(page, helpers_org.unique_name("Удаляемый родитель"))
    child_title = helpers_org.unique_name("Остающаяся подзадача")
    _subtask(page, child_title, assignee=cast.head)
    page.wait_for_url(TASK_URL)
    child_id = int(TASK_URL.search(page.url).group(1))
    page.goto(f"/tasks/{parent_id}/")
    delete = page.locator('[data-form="task-delete"]')
    delete.locator('button[type="submit"]').click()
    delete.get_by_role("button", name="Подтвердить").click()
    page.wait_for_url("**/tasks/")
    page.goto(f"/tasks/{child_id}/")
    expect(page.locator("[data-task-title]")).to_have_text(child_title)
    expect(page.locator(f'a[href="/tasks/{parent_id}/"]')).to_have_count(0)
    expect(page.get_by_text("tasks.subtask_linked", exact=False)).to_have_count(0)
    expect(page.get_by_text("Подзадача связана с родительской задачей")).to_have_count(0)

    admin_page.goto(f"/audit/?action=tasks.subtask_linked&object_id={child_id}")
    audit_row = admin_page.locator("#audit-results").get_by_role("row").filter(
        has_text="Подзадача связана с родительской задачей",
    )
    expect(audit_row).to_contain_text("tasks.subtask_linked")
    expect(audit_row).to_contain_text(f"связь подзадачи № {child_id}")
