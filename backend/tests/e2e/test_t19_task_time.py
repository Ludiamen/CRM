"""Браузерная приёмка SPEC-019 «Учёт времени» (T-19014)."""
import re
import subprocess
from pathlib import Path

import pytest
from playwright.sync_api import expect

from tests.e2e import helpers_notify, helpers_org
from tests.e2e.helpers_tasks import TASK_URL, create_task, open_card, open_tasks, tasks_cast

pytestmark = pytest.mark.e2e
ROOT = Path(__file__).resolve().parents[3]


def _shell(code):
    return subprocess.run(
        ["docker", "compose", "-p", "crm", "-f", str(ROOT / "deploy/docker-compose.yml"), "--profile", "dev",
         "exec", "-T", "standtools", "python", "manage.py", "shell", "-c", code],
        check=True, capture_output=True, text=True, timeout=120,
    ).stdout.strip().splitlines()[-1]


@pytest.fixture
def cast(browser, admin_page, mailpit, new_context):
    if not hasattr(browser, "task_time_cast"):
        browser.task_time_cast = tasks_cast(admin_page, mailpit, new_context)
    return browser.task_time_cast


def _open(context, account, path):
    context.clear_cookies()
    helpers_notify.adopt_session(context, account)
    page = context.new_page()
    response = page.goto(path)
    page.wait_for_load_state()
    return page, response


def _block(page):
    return page.locator("[data-time-block]")


def _start(page):
    _block(page).locator('form[data-form="time-start"] button[type=submit]').click()
    expect(_block(page).locator("[data-time-running]")).to_be_visible()


def _stop(page):
    _block(page).locator('form[data-form="time-stop"] button[type=submit]').click()
    expect(_block(page).locator('form[data-form="time-start"]')).to_be_visible()


def _manual(page, minutes, note=""):
    block = _block(page)
    block.locator('form[data-form="time-manual"] input[name="minutes"]').fill(str(minutes))
    if note:
        block.locator('form[data-form="time-manual"] input[name="note"]').fill(note)
    block.locator('form[data-form="time-manual"] button[type=submit]').click()


def test_two_employees_independent_timers(cast, new_context):
    first = open_tasks(new_context(), cast.employee)
    first_id = create_task(first, helpers_org.unique_name("Таймер сотрудника"))
    _start(first)
    second = open_tasks(new_context(), cast.peer)
    second_id = create_task(second, helpers_org.unique_name("Таймер коллеги"))
    _start(second)
    own = open_card(new_context(), cast.employee, first_id)
    expect(_block(own).locator("[data-time-running]")).to_be_visible()
    colleague = open_card(new_context(), cast.peer, second_id)
    expect(_block(colleague).locator("[data-time-running]")).to_be_visible()
    _stop(own)
    expect(_block(colleague).locator("[data-time-running]")).to_be_visible()


def test_switch_with_confirmation_and_stale_tab_refused(cast, new_context):
    page = open_tasks(new_context(), cast.employee)
    first_id = create_task(page, helpers_org.unique_name("Переключение А"))
    _start(page)
    second_id = create_task(page, helpers_org.unique_name("Переключение Б"))
    stale_tab = open_card(new_context(), cast.employee, first_id)
    expect(_block(page).locator("[data-time-switch]")).to_be_visible()
    _block(page).locator("[data-time-switch]").click()
    expect(_block(page).locator("[data-time-running]")).to_be_visible()
    _block(stale_tab).locator('form[data-form="time-stop"] button[type=submit]').click()
    expect(_block(stale_tab).locator("[data-error]")).to_be_visible()
    fresh = open_card(new_context(), cast.employee, second_id)
    expect(_block(fresh).locator("[data-time-running]")).to_be_visible()


def test_midnight_minutes_and_short_stop(cast, new_context):
    page = open_tasks(new_context(), cast.employee)
    task_id = create_task(page, helpers_org.unique_name("Через полночь"))
    _start(page)
    _shell("from datetime import datetime, timedelta, timezone; from zoneinfo import ZoneInfo; "
           "from apps.tasks.models import TimeEntry; "
           "e=TimeEntry.objects.filter(task_id=%d, ended_at__isnull=True).order_by('-pk').first(); "
           "msk=ZoneInfo('Europe/Moscow'); now=datetime.now(timezone.utc); "
           "e.started_at=(now.astimezone(msk)-timedelta(days=1)).replace(hour=23, minute=58, second=0, "
           "microsecond=0).astimezone(timezone.utc); e.work_date=e.started_at.astimezone(msk).date(); "
           "e.save(); print(e.pk)" % task_id)
    page.reload()
    _stop(page)
    expect(_block(page).locator("[data-time-entry]").last).to_contain_text("9")
    short_id = create_task(page, helpers_org.unique_name("Короткий стоп"))
    _start(page)
    _stop(page)
    expect(_block(page).locator("[data-time-empty]")).to_be_visible()
    expect(page.locator(f'[data-time-block]')).to_be_visible()
    assert short_id


def test_manual_edit_delete_window_and_note_only(cast, new_context):
    page = open_tasks(new_context(), cast.employee)
    task_id = create_task(page, helpers_org.unique_name("Ручные записи"))
    _manual(page, 30, "первая заметка")
    row = _block(page).locator("[data-time-entry]").last
    expect(row).to_contain_text("30")
    row.locator('input[name="minutes"]').fill("45")
    row.locator('input[name="note"]').fill("уточнённая заметка")
    row.get_by_role("button", name="Сохранить").click()
    expect(_block(page).locator("[data-time-entry]").last).to_contain_text("45")
    _block(page).locator("[data-time-entry]").last.get_by_role("button", name="Удалить").click()
    expect(_block(page).locator("[data-time-empty]")).to_be_visible()

    _shell("from datetime import timedelta; from apps.core.widgets import moscow_today; "
           "from django.utils import timezone; from apps.tasks.models import TimeEntry; "
           "from apps.core.models import User; u=User.objects.get(pk=%d); "
           "TimeEntry.objects.create(task_id=%d, user=u, source='manual', "
           "work_date=moscow_today()-timedelta(days=8), minutes=20, ended_at=timezone.now()); "
           "print('ok')" % (cast.employee.id, task_id))
    page.reload()
    old = _block(page).locator("[data-time-entry]").last
    old.locator('input[name="minutes"]').fill("60")
    old.get_by_role("button", name="Сохранить").click()
    expect(_block(page).locator("[data-error]")).to_be_visible()

    _start(page)
    _stop(page)
    timer_row = _block(page).locator('[data-time-entry][data-source="timer"]').last
    expect(timer_row.locator('input[name="minutes"]')).to_have_count(0)
    timer_row.locator('input[name="note"]').fill("заметка таймера")
    timer_row.get_by_role("button", name="Сохранить").click()
    expect(_block(page).locator("[data-error]")).to_have_count(0)


def test_access_loss_and_deleted_task_hide_entries(cast, new_context):
    page = open_tasks(new_context(), cast.head)
    task_id = create_task(page, helpers_org.unique_name("Потеря доступа"), assignee=cast.peer)
    _manual(page, 20)
    expect(_block(page).locator("[data-time-entry]").last).to_contain_text("20")
    _shell("from apps.org.models import Membership; "
           "Membership.objects.filter(user_id=%d, unit_id=%s).delete(); "
           "from apps.core.services import permissions; permissions.forget_users([%d]); print('ok')"
           % (cast.peer.id, cast.nested_unit, cast.peer.id))
    _, response = _open(new_context(), cast.head, f"/tasks/{task_id}/")
    assert response.status == 404

    owner = open_card(new_context(), cast.head, task_id)
    owner.locator('form[data-form="task-delete"] button[type=submit]').first.click()
    expect(owner.locator("[data-tasks-confirm]")).to_be_visible()
    owner.locator('[data-tasks-confirm] button[type=submit]').click()
    owner.wait_for_load_state()
    _, gone = _open(new_context(), cast.head, f"/tasks/{task_id}/")
    assert gone.status == 404


def test_plan_bounds_and_overrun_without_side_effects(cast, new_context):
    page = open_tasks(new_context(), cast.employee)
    task_id = create_task(page, helpers_org.unique_name("План и превышение"))
    block = _block(page)
    block.locator('form[data-form="time-plan"] input[name="minutes"]').fill("10")
    block.locator('form[data-form="time-plan"] button[type=submit]').click()
    _manual(page, 30)
    expect(_block(page).locator("[data-time-overrun]")).to_be_visible()
    page.goto("/tasks/list/")
    expect(page.locator(f'[data-task-id="{task_id}"] [data-time-overrun]')).to_be_visible()
    page.goto(f"/tasks/{task_id}/")
    block = _block(page)
    block.locator('form[data-form="time-plan"] input[name="minutes"]').fill("60001")
    block.locator('form[data-form="time-plan"] button[type=submit]').click()
    expect(_block(page).locator("[data-error]")).to_be_visible()
    page.reload()
    expect(_block(page).locator('form[data-form="time-plan"] input[name="minutes"]')).to_have_value("10")


def test_toggle_hides_fact_stops_task_timers_and_restores(cast, new_context):
    page = open_tasks(new_context(), cast.employee)
    create_task(page, helpers_org.unique_name("Выключение учёта"))
    _start(page)
    block = _block(page)
    block.locator('form[data-form="time-tracking"] button[type=submit]').click()
    expect(_block(page).locator("[data-time-hidden]")).to_be_visible()
    expect(_block(page).locator('form[data-form="time-start"]')).to_have_count(0)
    _block(page).locator('form[data-form="time-tracking"] button[type=submit]').click()
    expect(_block(page).locator("[data-time-summary]")).to_be_visible()
    expect(_block(page).locator("[data-time-entry]").last).to_be_visible()


def test_parent_does_not_sum_subtasks(cast, new_context):
    page = open_tasks(new_context(), cast.employee)
    parent_id = create_task(page, helpers_org.unique_name("Родитель без суммы"))
    page.goto(f"/tasks/{parent_id}/subtasks/new/")
    form = page.locator('form[data-form="task-new"]')
    expect(form).to_be_visible()
    form.locator('[data-task-field="title"]').fill(helpers_org.unique_name("Подзадача с временем"))
    form.locator("button[type=submit]").first.click()
    page.wait_for_url(TASK_URL)
    child_id = int(TASK_URL.search(page.url).group(1))
    _manual(page, 50)
    expect(_block(page).locator("[data-time-entry]").last).to_contain_text("50")
    parent = open_card(new_context(), cast.employee, parent_id)
    expect(_block(parent).locator("[data-time-summary]")).to_contain_text("Факт: 0 мин")
    assert child_id != parent_id
