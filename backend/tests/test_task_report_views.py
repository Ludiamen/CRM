"""Срез 020: страница, CSV и печать отчёта (T-20004…T-20007; FR-969…976, NFR-765, NFR-766)."""
import csv
import datetime
import io
import re
from zoneinfo import ZoneInfo

import pytest

from apps.core.widgets import moscow_today
from tests import support, support_tasks

pytestmark = pytest.mark.django_db
MOSCOW = ZoneInfo("Europe/Moscow")


def _task(title, assignee, *, author=None, completed=None, **extra):
    return support_tasks.make_task(title, author=author or support_tasks.staff_user(), assignee=assignee,
                                   status="done" if completed else extra.pop("status", "new"),
                                   completed_at=completed, **extra)


def _today_at(hour=12):
    today = moscow_today()
    return datetime.datetime.combine(today, datetime.time(hour), tzinfo=MOSCOW)


def _date(value):
    return value.strftime("%d.%m.%Y")


def _page(user, **params):
    params.setdefault("period", "month")
    params.setdefault("date", _date(moscow_today()))
    return support.logged_in(user).get("/tasks/reports/", params)


def _export(user, **params):
    params.setdefault("period", "month")
    params.setdefault("date", _date(moscow_today()))
    return support.logged_in(user).get("/tasks/reports/export.csv", params)


def _numbers(html):
    return {int(pk): int(done) for pk, done in re.findall(
        r'data-user-id="(\d+)"[^>]*data-completed="(\d+)"', html)}


def test_employee_sees_only_own_row():
    """FR-972: сотрудник видит свою строку и не видит чужую."""
    employee = support_tasks.staff_user(full_name="Своя Строка")
    other = support_tasks.staff_user(full_name="Чужая Строка")
    _task("Своя", employee, completed=_today_at())
    _task("Чужая", other, completed=_today_at())
    response = _page(employee)
    assert response.status_code == 200
    assert "Своя Строка" in response.content.decode()
    assert "Чужая Строка" not in response.content.decode()
    assert _numbers(response.content.decode()) == {employee.pk: 1}


def test_manager_and_admin_scope():
    """FR-972: руководитель видит свои узлы, администратор — всех действующих."""
    from tests import support_org

    tree = support_org.make_tree({"Отдел": {}})
    employee = support_tasks.staff_user(full_name="Сотрудник Отдела")
    support_org.make_member(employee, tree["Отдел"])
    boss = support_tasks.head_of(tree["Отдел"])
    foreign = support_tasks.staff_user(full_name="Чужой Отдел")
    for user in (employee, boss, foreign):
        _task("Задача", user, completed=_today_at())

    manager_html = _page(boss).content.decode()
    assert "Сотрудник Отдела" in manager_html
    assert "Чужой Отдел" not in manager_html

    admin = support.make_admin()
    admin_html = _page(admin).content.decode()
    assert "Сотрудник Отдела" in admin_html and "Чужой Отдел" in admin_html
    assert boss.full_name in admin_html


def test_period_form_changes_selection():
    """FR-973: смена даты периода меняет выборку завершённых."""
    employee = support_tasks.staff_user()
    old_date = moscow_today() - datetime.timedelta(days=40)
    _task("Старая", employee, completed=datetime.datetime.combine(
        old_date, datetime.time(12), tzinfo=MOSCOW))
    _task("Новая", employee, completed=_today_at())
    _task("Вторая новая", employee, completed=_today_at(13))

    old = _page(employee, period="day", date=_date(old_date))
    now = _page(employee, period="day", date=_date(moscow_today()))
    assert _numbers(old.content.decode()) == {employee.pk: 1}
    assert _numbers(now.content.decode()) == {employee.pk: 2}


def test_invalid_date_is_400():
    """FR-973/NFR-766: кривая дата — 400 с кодом, без трассировки."""
    response = _page(support_tasks.staff_user(), date="32.13.2026")
    assert response.status_code == 400
    body = response.content.decode()
    assert 'data-code="report_period_date"' in body
    assert "Traceback" not in body


def test_requires_tasks_use():
    """NFR-765: без `tasks.use` страница и выгрузка отвечают 403."""
    outsider = support.make_employee()
    assert support.logged_in(outsider).get("/tasks/reports/").status_code == 403
    assert support.logged_in(outsider).get("/tasks/reports/export.csv").status_code == 403


def test_csv_matches_screen_and_has_no_titles_or_notes():
    """FR-975: CSV повторяет все числа экрана и не содержит названий задач и заметок."""
    employee = support_tasks.staff_user(full_name="Иванов Иван")
    completed = _today_at(13)
    created = completed - datetime.timedelta(minutes=90)
    task = _task("Секретное название", employee, completed=completed, created_at=created,
                 planned_minutes=60)
    support.model("tasks.TimeEntry").objects.create(
        task=task, user=employee, source="manual", work_date=moscow_today(), minutes=45,
        note="секретная заметка", ended_at=datetime.datetime.now(tz=datetime.timezone.utc),
        started_at=None, token=None)

    page = _page(employee).content.decode()
    export = _export(employee)
    assert export.status_code == 200
    assert export["Content-Type"] == "text/csv; charset=utf-8"
    assert 'attachment; filename="task-efficiency-' in export["Content-Disposition"]
    text = export.content.decode()
    assert "Секретное название" not in text and "секретная заметка" not in text
    rows = list(csv.reader(io.StringIO(text), delimiter=";"))
    assert rows[0] == ["Сотрудник", "Завершено", "В работе", "Просрочено", "Эффективность",
                       "Среднее время, мин", "План, мин", "Факт, мин", "План задан"]
    assert rows[1] == ["Иванов Иван", "1", "0", "0", "100", "90", "60", "45", "да"]
    assert 'data-completed="1"' in page
    assert 'data-report-average>1 ч 30 мин<' in page
    assert 'data-report-plan>60 мин<' in page
    assert 'data-report-fact>45 мин<' in page


def test_csv_escapes_formula_prefixes():
    """FR-975: имя с формульным префиксом получает апостроф."""
    employee = support_tasks.staff_user(full_name="=1+1")
    _task("Задача", employee, completed=_today_at())
    text = _export(employee).content.decode()
    assert "'=1+1" in text
    assert "нет данных" not in text
    for prefix in ("+", "-", "@", "\t", "\r"):
        from apps.tasks.services import reports

        assert reports._csv_cell(prefix + "x").startswith("'")


def test_print_styles_hide_controls():
    """FR-975: печатные правила прячут форму и ссылки, оставляя таблицу."""
    from apps.tasks.services import reports  # noqa: F401
    from pathlib import Path

    css = Path("/app/backend/static/tasks/tasks.css")
    if not css.exists():
        css = Path(__file__).resolve().parents[1] / "static/tasks/tasks.css"
    text = css.read_text(encoding="utf-8")
    assert "@media print" in text
    assert "[data-task-report]" in text


def test_page_has_no_task_titles_or_notes():
    """FR-974: названия задач и заметки не попадают на экран."""
    employee = support_tasks.staff_user()
    task = _task("Невидимое название", employee, completed=_today_at())
    support.model("tasks.TimeEntry").objects.create(
        task=task, user=employee, source="manual", work_date=moscow_today(), minutes=10,
        note="невидимая заметка", ended_at=datetime.datetime.now(tz=datetime.timezone.utc),
        started_at=None, token=None)
    response = _page(employee)
    assert response.status_code == 200
    body = response.content.decode()
    assert 'data-report-row' in body
    assert "Невидимое название" not in body and "невидимая заметка" not in body


def test_http_methods_csv_errors_and_employee_param_ignored():
    """HTTP-обвязка: только GET, ошибки периода в CSV, чужой параметр не расширяет область."""
    employee = support_tasks.staff_user()
    outsider = support_tasks.staff_user(full_name="Посторонний")
    _task("Своя", employee, completed=_today_at())
    _task("Чужая", outsider, completed=_today_at())
    client = support.logged_in(employee)
    assert client.post("/tasks/reports/").status_code == 405
    assert client.post("/tasks/reports/export.csv").status_code == 405
    bad_date = client.get("/tasks/reports/export.csv", {"period": "month", "date": "32.13.2026"})
    assert bad_date.status_code == 400
    assert 'data-code="report_period_date"' in bad_date.content.decode()
    bad_kind = client.get("/tasks/reports/export.csv", {"period": "decade"})
    assert bad_kind.status_code == 400
    assert 'data-code="report_period_kind"' in bad_kind.content.decode()
    text = client.get("/tasks/reports/export.csv", {"period": "month", "date": _date(moscow_today()),
                                                    "employee": outsider.pk}).content.decode()
    assert "Посторонний" not in text


def test_manager_scope_in_csv():
    """FR-972/FR-975: выгрузка руководителя повторяет его область и не содержит чужой отдел."""
    from tests import support_org

    tree = support_org.make_tree({"Отдел": {}})
    employee = support_tasks.staff_user(full_name="Свой Сотрудник")
    support_org.make_member(employee, tree["Отдел"])
    boss = support_tasks.head_of(tree["Отдел"])
    foreign = support_tasks.staff_user(full_name="Чужой Сотрудник")
    for user in (employee, foreign, boss):
        _task("Задача", user, completed=_today_at())
    text = _export(boss).content.decode()
    assert "Свой Сотрудник" in text and boss.full_name in text
    assert "Чужой Сотрудник" not in text


def test_empty_selection_and_average_format():
    """FR-969/FR-977: пустая выборка показывает «нет данных», среднее — в часах и минутах."""
    empty = support_tasks.staff_user()
    page = _page(empty)
    assert page.status_code == 200
    assert 'data-empty-state="task-report"' in page.content.decode()

    employee = support_tasks.staff_user()
    completed = _today_at(13)
    _task("Полтора часа", employee, completed=completed,
          created_at=completed - datetime.timedelta(minutes=90))
    body = _page(employee).content.decode()
    assert 'data-report-average>1 ч 30 мин<' in body


def test_report_creates_no_audit_notifications_or_bus_events(monkeypatch):
    """FR-976/NFR-766: чтение и CSV не меняют задачи, время, уведомления и журнал."""
    from apps.core.models import AuditEvent
    from apps.core import events
    from apps.notify.models import Notification

    employee = support_tasks.staff_user()
    task = _task("Задача", employee, completed=_today_at(), planned_minutes=30)
    support.model("tasks.TimeEntry").objects.create(
        task=task, user=employee, source="manual", work_date=moscow_today(), minutes=20,
        ended_at=datetime.datetime.now(tz=datetime.timezone.utc), started_at=None, token=None)
    published = []
    monkeypatch.setattr(events, "publish", lambda *args, **kwargs: published.append((args, kwargs)))
    client = support.logged_in(employee)

    Task = support.model("tasks.Task")
    TimeEntry = support.model("tasks.TimeEntry")

    def snapshot():
        return (
            AuditEvent.objects.count(),
            Notification.objects.count(),
            list(Task.objects.order_by("pk").values_list("pk", "status", "completed_at", "updated_at",
                                                         "planned_minutes", "tracking_enabled")),
            list(TimeEntry.objects.order_by("pk").values_list("pk", "minutes", "ended_at", "note")),
        )

    before = snapshot()
    assert client.get("/tasks/reports/", {"period": "month", "date": _date(moscow_today())}).status_code == 200
    assert client.get("/tasks/reports/export.csv", {"period": "month",
                                                    "date": _date(moscow_today())}).status_code == 200
    assert snapshot() == before
    assert published == []
