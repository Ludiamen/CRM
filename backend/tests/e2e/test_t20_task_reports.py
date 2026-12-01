"""Браузерная приёмка SPEC-020 «Отчёт по эффективности» (T-20008)."""
import csv
import datetime
import io
import re
import subprocess
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import pytest
from playwright.sync_api import expect

from tests.e2e import helpers_notify, helpers_org
from tests.e2e.helpers_tasks import create_task, open_card, open_tasks, tasks_cast

pytestmark = pytest.mark.e2e
ROOT = Path(__file__).resolve().parents[3]
MOSCOW = ZoneInfo("Europe/Moscow")


def _shell(code):
    return subprocess.run(
        ["docker", "compose", "-p", "crm", "-f", str(ROOT / "deploy/docker-compose.yml"), "--profile", "dev",
         "exec", "-T", "standtools", "python", "manage.py", "shell", "-c", code],
        check=True, capture_output=True, text=True, timeout=120,
    ).stdout.strip().splitlines()[-1]


@pytest.fixture
def cast(browser, admin_page, mailpit, new_context):
    if not hasattr(browser, "task_report_cast"):
        browser.task_report_cast = tasks_cast(admin_page, mailpit, new_context)
    return browser.task_report_cast


def _date(value):
    return value.strftime("%d.%m.%Y")


def _today():
    return datetime.datetime.now(MOSCOW).date()


def _open(context, account, **params):
    context.clear_cookies()
    helpers_notify.adopt_session(context, account)
    page = context.new_page()
    page.goto("/tasks/reports/?" + urlencode(params))
    page.wait_for_load_state()
    expect(page.locator("[data-task-report]")).to_be_visible()
    return page


def _complete(card, task_id):
    form = card.locator('form[data-form="task-status"]')
    expect(form).to_be_visible()
    form.locator("select").select_option("done")
    form.locator("button[type=submit]").click()
    expect(card.locator("article[data-task-status=done]")).to_be_visible()


def _row(page, user_id):
    return page.locator(f'[data-report-row][data-user-id="{user_id}"]')


def _completed(page, user_id):
    row = _row(page, user_id)
    return int(row.locator("[data-report-completed]").inner_text()) if row.count() else 0


def _cell(page, user_id, name):
    row = _row(page, user_id)
    return row.locator(f"[data-report-{name}]").inner_text() if row.count() else "0"


def _apply_period(page, kind, day):
    """Смена периода и даты через форму отчёта, без прямого URL."""
    page.locator('[data-report-filters] select[name="period"]').select_option(kind)
    page.locator('[data-report-filters] input[name="date"]').fill(_date(day))
    page.locator('[data-report-filters] button[type=submit]').click()
    page.wait_for_load_state()
    expect(page).to_have_url(re.compile(rf"period={kind}"))
    expect(page.locator("[data-report-period]")).to_have_attribute("data-report-period", kind)


def _minutes(text):
    match = re.search(r"(?:(\d+) ч )?(\d+) мин", text)
    return (int(match.group(1) or 0) * 60 + int(match.group(2))) if match else None


def _page_metrics(page):
    """Все строки экрана: имя, счётчики, эффективность, среднее, план и факт."""
    rows = []
    items = page.locator("[data-report-row]")
    for index in range(items.count()):
        row = items.nth(index)
        plan_text = row.locator("[data-report-plan]").inner_text()
        rows.append({
            "name": row.locator("[data-report-name]").inner_text(),
            "completed": row.locator("[data-report-completed]").inner_text(),
            "in_progress": row.locator("[data-report-in-progress]").inner_text(),
            "overdue": row.locator("[data-report-overdue]").inner_text(),
            "efficiency": row.get_attribute("data-efficiency") or "",
            "average": _minutes(row.locator("[data-report-average]").inner_text()),
            "plan": 0 if plan_text == "не задан" else _minutes(plan_text),
            "plan_defined": "нет" if plan_text == "не задан" else "да",
            "fact": _minutes(row.locator("[data-report-fact]").inner_text()),
        })
    return rows


def _csv_metrics(text):
    rows = list(csv.reader(io.StringIO(text), delimiter=";"))[1:]
    result = []
    for name, completed, in_progress, overdue, efficiency, average, plan, fact, plan_defined in rows:
        result.append({
            "name": name, "completed": completed, "in_progress": in_progress, "overdue": overdue,
            "efficiency": efficiency,
            "average": int(average) if average else None,
            "plan": int(plan), "plan_defined": plan_defined, "fact": int(fact),
        })
    return result


def _add_entry(task_id, user_id, minutes, day):
    _shell(
        "from apps.tasks.models import Task, TimeEntry; "
        "from django.utils import timezone; "
        f"Task.objects.filter(pk={task_id}).update(planned_minutes=60); "
        "TimeEntry.objects.create("
        f"task_id={task_id}, user_id={user_id}, source='manual', work_date='{day.isoformat()}', "
        f"minutes={minutes}, ended_at=timezone.now(), started_at=None, token=None); print('ok')")


def _backdate(task_id, day):
    moment = datetime.datetime.combine(day, datetime.time(12), tzinfo=MOSCOW)
    created = datetime.datetime.combine(day, datetime.time(8), tzinfo=MOSCOW)
    _shell(
        "from apps.tasks.models import Task; import datetime; "
        f"Task.objects.filter(pk={task_id}).update("
        f"created_at=datetime.datetime.fromisoformat('{created.isoformat()}'), "
        f"completed_at=datetime.datetime.fromisoformat('{moment.isoformat()}'), status='done'); print('ok')")


def test_manager_sees_own_unit_and_switches_period(cast, new_context):
    """Руководитель видит свой узел, не чужой; числа меняются при смене недели через форму."""
    today = _today()
    previous_week = today - datetime.timedelta(days=7)
    employee = cast.employee
    baseline_today = _completed(_open(new_context(), cast.head, period="week", date=_date(today)), employee.id)
    baseline_previous = _completed(
        _open(new_context(), cast.head, period="week", date=_date(previous_week)), employee.id)
    baseline_open = _cell(_open(new_context(), cast.head, period="week", date=_date(today)),
                          employee.id, "in-progress")

    head = open_tasks(new_context(), cast.head)
    for index in range(2):
        task_id = create_task(head, helpers_org.unique_name(f"Отчёт сегодня {index}"), assignee=employee)
        _complete(open_card(new_context(), cast.head, task_id), task_id)
        _backdate(task_id, today)
    for index in range(3):
        task_id = create_task(head, helpers_org.unique_name(f"Отчёт неделя {index}"), assignee=employee)
        _complete(open_card(new_context(), cast.head, task_id), task_id)
        _backdate(task_id, previous_week)

    outsider = open_tasks(new_context(), cast.outsider)
    foreign = create_task(outsider, helpers_org.unique_name("Чужой отчёт"), assignee=cast.outsider)
    _complete(open_card(new_context(), cast.outsider, foreign), foreign)

    report = _open(new_context(), cast.head, period="week", date=_date(today))
    expect(report.locator(f'[data-report-row][data-user-id="{cast.outsider.id}"]')).to_have_count(0)
    assert _completed(report, employee.id) == baseline_today + 2
    assert _cell(report, employee.id, "in-progress") == baseline_open

    _apply_period(report, "week", previous_week)
    assert _completed(report, employee.id) == baseline_previous + 3


def test_employee_sees_only_self(cast, new_context):
    """Сотрудник видит свою строку и не видит коллегу."""
    page = open_tasks(new_context(), cast.employee)
    own = create_task(page, helpers_org.unique_name("Своя строка"), assignee=cast.employee)
    colleague = open_tasks(new_context(), cast.peer)
    foreign = create_task(colleague, helpers_org.unique_name("Чужая строка"), assignee=cast.peer)
    _complete(open_card(new_context(), cast.employee, own), own)
    _complete(open_card(new_context(), cast.peer, foreign), foreign)

    report = _open(new_context(), cast.employee, period="day", date=_date(_today()))
    expect(report.locator("[data-report-row]")).to_have_count(1)
    expect(_row(report, cast.employee.id)).to_be_visible()
    expect(report.locator(f'[data-report-row][data-user-id="{cast.peer.id}"]')).to_have_count(0)


def test_csv_download_matches_screen(cast, new_context):
    """CSV скачивается и совпадает с экраном по всем строкам и показателям."""
    page = open_tasks(new_context(), cast.employee)
    task_id = create_task(page, helpers_org.unique_name("Выгрузка"), assignee=cast.employee)
    _complete(open_card(new_context(), cast.employee, task_id), task_id)
    _add_entry(task_id, cast.employee.id, 45, _today())
    report = _open(new_context(), cast.employee, period="day", date=_date(_today()))
    screen = _page_metrics(report)

    with report.expect_download() as info:
        report.locator("[data-report-export]").click()
    path = info.value.path()
    assert info.value.suggested_filename.endswith(".csv")
    downloaded = _csv_metrics(Path(path).read_text(encoding="utf-8"))
    assert downloaded == screen
    assert screen and screen[0]["fact"] == 45


def test_print_media_hides_controls_and_keeps_numbers(cast, new_context):
    """Печатный вид скрывает форму и ссылки, оставляя таблицу с числами."""
    page = open_tasks(new_context(), cast.employee)
    task_id = create_task(page, helpers_org.unique_name("Печать"), assignee=cast.employee)
    _complete(open_card(new_context(), cast.employee, task_id), task_id)
    report = _open(new_context(), cast.employee, period="day", date=_date(_today()))
    report.emulate_media(media="print")
    expect(report.locator("#top-bar")).to_be_hidden()
    expect(report.locator("#main-menu")).to_be_hidden()
    expect(report.locator("[data-report-filters]")).to_be_hidden()
    expect(report.locator("[data-report-export]")).to_be_hidden()
    expect(report.locator("[data-report-table]")).to_be_visible()
    assert int(_row(report, cast.employee.id).locator("[data-report-completed]").inner_text()) >= 1
