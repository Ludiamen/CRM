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


@pytest.fixture(autouse=True)
def clean_timers(cast):
    """Снять активные таймеры участников круга: состояние не течёт между тестами."""
    _shell("from apps.tasks.models import TimeEntry, TimerSlot; "
           "ids=[%d,%d,%d,%d]; "
           "TimeEntry.objects.filter(user_id__in=ids, ended_at__isnull=True).delete(); "
           "TimerSlot.objects.filter(user_id__in=ids).update(active_entry=None, last_token=None); print('ok')"
           % (_id(cast.employee), _id(cast.peer), _id(cast.head), _id(cast.deputy)))
    yield


def _id(account):
    return int(account.id)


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


def _entry_minutes(row):
    return row.get_attribute("data-time-minutes")


def test_two_employees_independent_timers(cast, new_context):
    first = open_tasks(new_context(), cast.employee)
    create_task(first, helpers_org.unique_name("Таймер сотрудника"))
    _start(first)
    second = open_tasks(new_context(), cast.peer)
    second_id = create_task(second, helpers_org.unique_name("Таймер коллеги"))
    _start(second)
    colleague = open_card(new_context(), cast.peer, second_id)
    expect(_block(colleague).locator("[data-time-running]")).to_be_visible()
    _stop(first)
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
    _shell("import uuid; from datetime import datetime, timedelta, timezone; from zoneinfo import ZoneInfo; "
           "from apps.tasks.models import TimeEntry; from apps.core.models import User; "
           "msk=ZoneInfo('Europe/Moscow'); now=datetime.now(timezone.utc).astimezone(msk); "
           "start=(now-timedelta(days=1)).replace(hour=23, minute=58, second=0, microsecond=0); "
           "end=(start+timedelta(days=1)).replace(hour=0, minute=7); "
           "u=User.objects.get(pk=%d); "
           "e=TimeEntry.objects.create(task_id=%d, user=u, source='timer', token=uuid.uuid4(), "
           "started_at=start.astimezone(timezone.utc), ended_at=end.astimezone(timezone.utc), "
           "work_date=start.date(), minutes=int((end-start).total_seconds()//60)); print(e.minutes)"
           % (_id(cast.employee), task_id))
    page.reload()
    row = _block(page).locator("[data-time-entry]").last
    assert _entry_minutes(row) == "9"

    task_id = create_task(page, helpers_org.unique_name("Девять минут"))
    _start(page)
    expected_date = _shell("from datetime import datetime, timedelta, timezone; "
                           "from zoneinfo import ZoneInfo; from apps.tasks.models import TimeEntry; "
                           "e=TimeEntry.objects.filter(task_id=%d, ended_at__isnull=True).order_by('-pk').first(); "
                           "msk=ZoneInfo('Europe/Moscow'); e.started_at=datetime.now(timezone.utc)-timedelta(minutes=9); "
                           "e.save(); print(e.started_at.astimezone(msk).date().strftime('%%d.%%m.%%Y'))" % task_id)
    page.reload()
    _stop(page)
    live_row = _block(page).locator("[data-time-entry]").last
    assert _entry_minutes(live_row) == "9"
    assert live_row.locator("td").first.inner_text() == expected_date

    create_task(page, helpers_org.unique_name("Короткий стоп"))
    _start(page)
    _stop(page)
    expect(_block(page).locator("[data-time-empty]")).to_be_visible()


def test_manual_edit_delete_window_and_note_only(cast, new_context):
    page = open_tasks(new_context(), cast.employee)
    task_id = create_task(page, helpers_org.unique_name("Ручные записи"))
    _manual(page, 30, "первая заметка")
    row = _block(page).locator("[data-time-entry]").last
    assert _entry_minutes(row) == "30"
    row.locator('input[name="minutes"]').fill("45")
    row.locator('input[name="note"]').fill("уточнённая заметка")
    row.get_by_role("button", name="Сохранить").click()
    row = _block(page).locator("[data-time-entry]").last
    assert _entry_minutes(row) == "45"
    row.get_by_role("button", name="Удалить").click()
    expect(_block(page).locator("[data-time-empty]")).to_be_visible()

    _shell("from datetime import timedelta; from django.utils import timezone; "
           "from apps.core.widgets import moscow_today; "
           "from apps.tasks.models import TimeEntry; from apps.core.models import User; "
           "u=User.objects.get(pk=%d); "
           "TimeEntry.objects.create(task_id=%d, user=u, source='manual', "
           "work_date=moscow_today()-timedelta(days=8), minutes=20, ended_at=timezone.now()); "
           "TimeEntry.objects.create(task_id=%d, user=u, source='manual', "
           "work_date=moscow_today()-timedelta(days=7), minutes=22, ended_at=timezone.now()); "
           "TimeEntry.objects.create(task_id=%d, user=u, source='manual', "
           "work_date=moscow_today()-timedelta(days=6), minutes=25, ended_at=timezone.now()); "
           "print('ok')" % (_id(cast.employee), task_id, task_id, task_id))
    page.reload()
    rows = _block(page).locator("[data-time-entry]")
    old = rows.nth(0)
    old.locator('input[name="minutes"]').fill("60")
    old.get_by_role("button", name="Сохранить").click()
    expect(_block(page).locator("[data-error]")).to_be_visible()
    seventh = rows.nth(1)
    seventh.locator('input[name="minutes"]').fill("35")
    seventh.get_by_role("button", name="Сохранить").click()
    expect(_block(page).locator("[data-error]")).to_be_visible()
    sixth = rows.nth(2)
    sixth.locator('input[name="minutes"]').fill("35")
    sixth.get_by_role("button", name="Сохранить").click()
    expect(_block(page).locator("[data-error]")).to_have_count(0)
    assert _entry_minutes(_block(page).locator("[data-time-entry]").nth(2)) == "35"

    _start(page)
    _shell("from datetime import datetime, timedelta, timezone; "
           "from apps.tasks.models import TimeEntry; "
           "e=TimeEntry.objects.filter(task_id=%d, ended_at__isnull=True).order_by('-pk').first(); "
           "e.started_at=datetime.now(timezone.utc)-timedelta(minutes=5); e.save(); print(e.pk)" % task_id)
    page.reload()
    _stop(page)
    timer_row = _block(page).locator('[data-time-entry][data-source="timer"]').last
    expect(timer_row.locator('input[name="minutes"]')).to_have_count(0)
    timer_row.locator('input[name="note"]').fill("заметка таймера")
    timer_row.get_by_role("button", name="Сохранить").click()
    expect(_block(page).locator("[data-error]")).to_have_count(0)
    expect(_block(page).locator('[data-time-entry][data-source="timer"]').last.locator('input[name="note"]')).to_have_value("заметка таймера")
    expect(timer_row.get_by_role("button", name="Удалить")).to_have_count(0)


def test_access_loss_and_deleted_task_hide_entries(cast, new_context):
    page = open_tasks(new_context(), cast.employee)
    task_id = create_task(page, helpers_org.unique_name("Потеря доступа"))
    _manual(page, 20)
    head = open_card(new_context(), cast.head, task_id)
    expect(_block(head).locator("[data-time-entry]").last).to_have_attribute("data-time-minutes", "20")
    _shell("from apps.org.models import Membership; "
           "Membership.objects.filter(user_id=%d, unit_id=%s).delete(); "
           "from apps.core.services import permissions; permissions.forget_users([%d]); print('ok')"
           % (_id(cast.employee), cast.it_unit, _id(cast.employee)))
    _, lost = _open(new_context(), cast.head, f"/tasks/{task_id}/")
    assert lost.status == 404
    owner = open_card(new_context(), cast.employee, task_id)
    expect(_block(owner).locator("[data-time-entry]").last).to_have_attribute("data-time-minutes", "20")
    owner.locator('form[data-form="task-delete"] button[type=submit]').first.click()
    expect(owner.locator("[data-tasks-confirm]")).to_be_visible()
    owner.locator('[data-tasks-confirm] button[type=submit]').click()
    owner.wait_for_load_state()
    _, gone = _open(new_context(), cast.employee, f"/tasks/{task_id}/")
    assert gone.status == 404
    _shell("from apps.org.models import Membership; from apps.core.models import User; "
           "from apps.org.models import Unit; from apps.core.services import permissions; "
           "u=User.objects.get(pk=%d); unit=Unit.objects.get(pk=%s); "
           "Membership.objects.get_or_create(user=u, unit=unit, defaults={'mark': '', 'created_by': u}); "
           "permissions.forget_users([%d]); print('ok')"
           % (_id(cast.employee), cast.it_unit, _id(cast.employee)))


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
    block = _block(page)
    block.locator('form[data-form="time-plan"] input[name="minutes"]').fill("0")
    block.locator('form[data-form="time-plan"] button[type=submit]').click()
    expect(_block(page).locator("[data-time-overrun]")).to_have_count(0)
    block = _block(page)
    block.locator('form[data-form="time-plan"] input[name="minutes"]').fill("30")
    block.locator('form[data-form="time-plan"] button[type=submit]').click()
    expect(_block(page).locator("[data-time-summary]")).to_contain_text("Остаток: 0 мин")
    block = _block(page)
    block.locator('form[data-form="time-plan"] input[name="minutes"]').fill("60000")
    block.locator('form[data-form="time-plan"] button[type=submit]').click()
    page.reload()
    expect(_block(page).locator('form[data-form="time-plan"] input[name="minutes"]')).to_have_value("60000")
    expect(page.locator("[data-task-title]")).to_contain_text("План и превышение")
    expect(page.locator("[data-deadline]")).to_be_visible()


def test_toggle_hides_fact_stops_task_timers_and_restores(cast, new_context):
    page = open_tasks(new_context(), cast.employee)
    task_id = create_task(page, helpers_org.unique_name("Выключение учёта"))
    _start(page)
    _shell("from datetime import datetime, timedelta, timezone; "
           "from apps.tasks.models import TimeEntry; "
           "e=TimeEntry.objects.filter(task_id=%d, ended_at__isnull=True).order_by('-pk').first(); "
           "e.started_at=datetime.now(timezone.utc)-timedelta(minutes=5); e.save(); print(e.pk)" % task_id)
    page.reload()
    _block(page).locator('form[data-form="time-tracking"] button[type=submit]').click()
    expect(_block(page).locator("[data-time-hidden]")).to_be_visible()
    assert _shell("from apps.tasks.models import TimeEntry; "
                  "print(TimeEntry.objects.filter(task_id=%d, ended_at__isnull=True).count())" % task_id) == "0"
    _block(page).locator('form[data-form="time-tracking"] button[type=submit]').click()
    expect(_block(page).locator("[data-time-summary]")).to_be_visible()
    expect(_block(page).locator("[data-time-entry]").last).to_contain_text("5")
    page.goto("/tasks/list/")
    expect(page.locator(f'[data-task-id="{task_id}"]')).to_be_visible()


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
    assert _entry_minutes(_block(page).locator("[data-time-entry]").last) == "50"
    parent = open_card(new_context(), cast.employee, parent_id)
    expect(_block(parent).locator("[data-time-summary]")).to_contain_text("Факт: 0 мин")
    assert child_id != parent_id
