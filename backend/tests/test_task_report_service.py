"""Срез 020: период, область и агрегаты отчёта (T-20001, T-20002; FR-969…974, FR-977, FR-978, NFR-764)."""
import csv
import datetime
import io
from zoneinfo import ZoneInfo

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from tests import support, support_org, support_tasks

pytestmark = pytest.mark.django_db

MOSCOW = ZoneInfo("Europe/Moscow")
NOW = datetime.datetime(2026, 12, 15, 12, 0, tzinfo=MOSCOW)


def reports():
    from apps.tasks.services import reports as module
    return module


def _task(title, assignee, *, author=None, **extra):
    return support_tasks.make_task(title, author=author or support_tasks.staff_user(), assignee=assignee, **extra)


def _entry(task, user, minutes, *, work_date=None):
    return support.model("tasks.TimeEntry").objects.create(
        task=task, user=user, source="manual", work_date=work_date or task.completed_at.astimezone(MOSCOW).date(),
        minutes=minutes, ended_at=timezone.now(), started_at=None, token=None)


def _row(result, user):
    return next(row for row in result["rows"] if row["user_id"] == user.pk)


def _period(**params):
    return reports().period_from_params(params, now=NOW)


def test_period_day_week_month_moscow_boundaries():
    """FR-973: день, неделя с понедельника и месяц дают московские границы [start, end)."""
    day = _period(period="day", date="15.12.2026")
    assert (day.date_from, day.date_to) == (datetime.date(2026, 12, 15), datetime.date(2026, 12, 15))
    assert day.start.isoformat() == "2026-12-15T00:00:00+03:00"
    assert day.end.isoformat() == "2026-12-16T00:00:00+03:00"

    week = _period(period="week", date="15.12.2026")
    assert (week.date_from, week.date_to) == (datetime.date(2026, 12, 14), datetime.date(2026, 12, 20))

    month = _period(period="month", date="15.12.2026")
    assert (month.date_from, month.date_to) == (datetime.date(2026, 12, 1), datetime.date(2026, 12, 31))

    default = reports().period_from_params({"period": "day"}, now=NOW)
    assert default.date_from == datetime.date(2026, 12, 15)


def test_invalid_period_date_rejected():
    """FR-973: кривая дата, переполнение границ и неизвестный период дают `ReportError`."""
    with pytest.raises(reports().ReportError) as bad_date:
        _period(period="day", date="32.13.2026")
    assert bad_date.value.code == "report_period_date"
    for kind, date in (("day", "31.12.9999"), ("week", "31.12.9999"), ("month", "01.12.9999")):
        with pytest.raises(reports().ReportError) as overflow:
            _period(period=kind, date=date)
        assert overflow.value.code == "report_period_date"
    with pytest.raises(reports().ReportError) as bad_kind:
        _period(period="decade", date="15.12.2026")
    assert bad_kind.value.code == "report_period_kind"


def test_completed_by_completion_date_only():
    """FR-971: завершённые — по `completed_at` внутри периода, а не по сроку или созданию."""
    user = support_tasks.staff_user()
    author = support_tasks.staff_user()
    in_period = _task("В периоде", user, author=author, status="done",
                      completed_at=datetime.datetime(2026, 12, 10, 12, 0, tzinfo=MOSCOW))
    _task("До периода", user, author=author, status="done",
          completed_at=datetime.datetime(2026, 11, 30, 12, 0, tzinfo=MOSCOW))
    result = reports().build(user, {"period": "month", "date": "15.12.2026"}, now=NOW)
    row = _row(result, user)
    assert row["completed"] == 1
    assert in_period.completed_at is not None
    assert row["in_progress"] == 0 and row["overdue"] == 0


def test_completed_at_end_boundary_goes_to_next_period():
    """FR-971: завершение ровно в 00:00 следующего дня относится к следующему периоду."""
    user = support_tasks.staff_user()
    author = support_tasks.staff_user()
    _task("На границе", user, author=author, status="done",
          completed_at=datetime.datetime(2026, 12, 2, 0, 0, tzinfo=MOSCOW))
    first = reports().build(user, {"period": "day", "date": "1.12.2026"}, now=NOW)
    second = reports().build(user, {"period": "day", "date": "2.12.2026"}, now=NOW)
    assert first["rows"] == []
    assert _row(second, user)["completed"] == 1


def test_open_groups_disjoint_and_current_state():
    """FR-971: открытые — сейчас; просроченные входят в открытые, но не в «в работе»; группы не пересекаются."""
    user = support_tasks.staff_user()
    author = support_tasks.staff_user()
    done = _task("Готово", user, author=author, status="done",
                 completed_at=datetime.datetime(2026, 12, 10, 12, 0, tzinfo=MOSCOW))
    _task("Без срока", user, author=author, status="in_progress")
    _task("Срок сегодня", user, author=author, status="waiting", deadline=datetime.date(2026, 12, 15))
    _task("Срок вчера", user, author=author, status="waiting", deadline=datetime.date(2026, 12, 14))
    assert done.completed_at is not None

    row = _row(reports().build(user, {"period": "month", "date": "15.12.2026"}, now=NOW), user)
    assert (row["completed"], row["in_progress"], row["overdue"]) == (1, 2, 1)
    assert row["efficiency"] == 25
    assert row["completed"] + row["in_progress"] + row["overdue"] == 4


def test_deadline_today_not_overdue():
    """FR-971: задача со сроком сегодня просроченной не считается."""
    user = support_tasks.staff_user()
    _task("Сегодня", user, deadline=datetime.date(2026, 12, 15), status="waiting")
    row = _row(reports().build(user, {"period": "day", "date": "15.12.2026"}, now=NOW), user)
    assert (row["in_progress"], row["overdue"]) == (1, 0)


def test_reopened_task_uses_current_state():
    """SPEC-020: завершённая в периоде и открытая заново задача сейчас считается открытой."""
    user = support_tasks.staff_user()
    task = _task("Закрыта в периоде", user, status="done",
                 completed_at=datetime.datetime(2026, 12, 11, 12, 0, tzinfo=MOSCOW))
    row = _row(reports().build(user, {"period": "month", "date": "15.12.2026"}, now=NOW), user)
    assert row["completed"] == 1 and row["in_progress"] == 0
    task.status = "in_progress"
    task.completed_at = None
    task.save(update_fields=["status", "completed_at"])
    row = _row(reports().build(user, {"period": "month", "date": "15.12.2026"}, now=NOW), user)
    assert row["completed"] == 0 and row["in_progress"] == 1


def test_deleted_excluded_tracking_off_counts_but_not_sums():
    """FR-974: удалённые исключены; выключенный учёт оставляет задачу в счётчиках, но не в суммах."""
    user = support_tasks.staff_user()
    author = support_tasks.staff_user()
    normal = _task("Обычная", user, author=author, status="done",
                   completed_at=datetime.datetime(2026, 12, 10, 12, 0, tzinfo=MOSCOW),
                   planned_minutes=60)
    _entry(normal, user, 30)
    _entry(normal, author, 20)
    hidden = _task("Без учёта", user, author=author, status="done",
                   completed_at=datetime.datetime(2026, 12, 11, 12, 0, tzinfo=MOSCOW),
                   planned_minutes=120, tracking_enabled=False)
    _entry(hidden, user, 50)
    _task("Удалённая", user, author=author, status="in_progress", deleted_at=timezone.now())

    row = _row(reports().build(user, {"period": "month", "date": "15.12.2026"}, now=NOW), user)
    assert row["completed"] == 2
    assert row["planned_minutes"] == 60
    assert row["fact_minutes"] == 50
    assert row["plan_defined"] is True


def test_plan_missing_and_fact_includes_all_entries():
    """FR-978: план без значения даёт 0 и «не задан»; факт — все сохранённые записи задачи."""
    user = support_tasks.staff_user()
    task = _task("Без плана", user, status="done",
                 completed_at=datetime.datetime(2026, 12, 10, 12, 0, tzinfo=MOSCOW))
    _entry(task, user, 15)
    row = _row(reports().build(user, {"period": "month", "date": "15.12.2026"}, now=NOW), user)
    assert row["planned_minutes"] == 0 and row["plan_defined"] is False
    assert row["fact_minutes"] == 15


def test_fact_includes_lost_access_authors():
    """FR-974: записи потерявших доступ остаются в факте задачи."""
    user = support_tasks.staff_user()
    former = support_tasks.staff_user()
    task = _task("Общая", user, status="done",
                 completed_at=datetime.datetime(2026, 12, 10, 12, 0, tzinfo=MOSCOW))
    support_tasks.add_member(task, former)
    _entry(task, former, 25)
    support.model("tasks.TaskMember").objects.filter(task=task, user=former).delete()
    from apps.tasks.services import access

    assert access.visible(former, task) is False
    row = _row(reports().build(user, {"period": "month", "date": "15.12.2026"}, now=NOW), user)
    assert row["fact_minutes"] == 25


def test_average_duration_floor_minutes():
    """FR-977: среднее от создания до завершения, вниз до целой минуты."""
    user = support_tasks.staff_user()
    first = _task("Три с половиной часа", user, status="done",
                  created_at=datetime.datetime(2026, 12, 1, 10, 0, tzinfo=MOSCOW),
                  completed_at=datetime.datetime(2026, 12, 1, 13, 30, tzinfo=MOSCOW))
    _task("Полтора часа", user, status="done",
          created_at=datetime.datetime(2026, 12, 2, 10, 0, tzinfo=MOSCOW),
          completed_at=datetime.datetime(2026, 12, 2, 11, 30, 30, tzinfo=MOSCOW))
    assert first.pk
    row = _row(reports().build(user, {"period": "month", "date": "15.12.2026"}, now=NOW), user)
    assert row["avg_minutes"] == 150  # (210 + 90,5) / 2 = 150,25 → 150 минут.


def test_average_duration_is_none_without_completed():
    """FR-977: без завершённых среднее — «нет данных», но строка остаётся из-за открытой задачи."""
    user = support_tasks.staff_user()
    _task("Открыта", user, status="in_progress")
    row = _row(reports().build(user, {"period": "month", "date": "15.12.2026"}, now=NOW), user)
    assert row["avg_minutes"] is None


def test_efficiency_half_up_and_no_data():
    """FR-970: 0,5 вверх без банковского округления; ноль в знаменателе — None."""
    efficiency = reports().efficiency
    assert efficiency(0, 0, 0) is None
    assert efficiency(1, 7, 0) == 13
    assert efficiency(5, 3, 0) == 63
    assert efficiency(1, 1, 0) == 50
    assert efficiency(3, 0, 0) == 100
    assert efficiency(0, 0, 3) == 0


def test_rows_only_employees_with_tasks():
    """FR-972: строка только у сотрудника с задачами в выборке; порядок — имя, затем pk."""
    first = support_tasks.staff_user(full_name="Анна Первая")
    second = support_tasks.staff_user(full_name="Борис Второй")
    support.make_employee(full_name="Без задач")
    _task("Задача", second, status="in_progress")
    _task("Задача", first, status="in_progress")
    rows = reports().build(first, {"period": "month", "date": "15.12.2026"}, now=NOW)["rows"]
    assert [row["full_name"] for row in rows] == ["Анна Первая"]


def test_scope_employee_manager_admin_active_only():
    """FR-972: сотрудник — себя; руководитель — управляемые узлы и себя; администратор — всех действующих."""
    tree = support_org.make_tree({"Первый": {}, "Второй": {}})
    employee = support_tasks.staff_user()
    support_org.make_member(employee, tree["Первый"])
    boss = support_tasks.head_of(tree["Первый"])
    foreign = support_tasks.staff_user()
    support_org.make_member(foreign, tree["Второй"])
    dismissed = support.make_employee(state="dismissed")
    for user in (employee, boss, foreign, dismissed):
        _task("Задача", user, status="in_progress")

    own = reports().build(employee, {"period": "month", "date": "15.12.2026"}, now=NOW)["rows"]
    assert [row["user_id"] for row in own] == [employee.pk]

    managed = reports().build(boss, {"period": "month", "date": "15.12.2026"}, now=NOW)["rows"]
    assert {row["user_id"] for row in managed} == {employee.pk, boss.pk}

    admin = support.make_admin()
    _task("Задача админа", admin, status="in_progress")
    all_rows = reports().build(admin, {"period": "month", "date": "15.12.2026"}, now=NOW)["rows"]
    assert {row["user_id"] for row in all_rows} == {employee.pk, boss.pk, foreign.pk, admin.pk}


def test_manager_and_deputy_see_nested_units():
    """FR-972: руководитель и заместитель видят вложенные узлы управляемого подразделения."""
    tree = support_org.make_tree({"Первый": {"Вложенный": {}}})
    employee = support_tasks.staff_user()
    support_org.make_member(employee, tree["Вложенный"])
    _task("Вложенная", employee, status="in_progress")
    for viewer in (support_tasks.head_of(tree["Первый"]), support_tasks.deputy_of(tree["Первый"])):
        rows = reports().build(viewer, {"period": "month", "date": "15.12.2026"}, now=NOW)["rows"]
        assert [row["user_id"] for row in rows] == [employee.pk]


def test_rows_order_by_name_then_pk():
    """FR-972: при равных именах строки упорядочены по pk."""
    first = support.make_employee(totp=False, full_name="Иван Одинаковый")
    second = support.make_employee(totp=False, full_name="Иван Одинаковый")
    _task("Первая", first, status="in_progress")
    _task("Вторая", second, status="in_progress")
    admin = support.make_admin()
    rows = reports().build(admin, {"period": "month", "date": "15.12.2026"}, now=NOW)["rows"]
    assert [row["user_id"] for row in rows] == [first.pk, second.pk]


def test_export_empty_selection_has_no_data():
    """FR-975/SPEC-020: пустая выгрузка содержит «нет данных», а не только заголовок."""
    admin = support.make_admin()
    text = reports().export(admin, {"period": "month", "date": "15.12.2026"}, now=NOW)
    rows = list(csv.reader(io.StringIO(text), delimiter=";"))
    assert rows[0][0] == "Сотрудник"
    assert rows[1] == ["нет данных"]


def test_query_count_constant_for_five_and_fifty_users():
    """NFR-764: число запросов не растёт с числом строк."""
    def measure(amount):
        for index in range(amount):
            user = support.make_employee(totp=False, full_name=f"Сотрудник {index:02d}")
            _task("Задача", user, status="in_progress")
        viewer = support.make_admin()
        with CaptureQueriesContext(connection) as captured:
            reports().build(viewer, {"period": "month", "date": "15.12.2026"}, now=NOW)
        return len(captured)

    small = measure(5)
    large = measure(50)
    assert large == small


def test_period_year_and_custom_ranges_and_display():
    """FR-973: год и произвольный период — интервалы, объединение и отображаемая подпись."""
    year = _period(period="year", date="15.12.2026")
    assert (year.date_from, year.date_to) == (datetime.date(2026, 1, 1), datetime.date(2026, 12, 31))
    assert year.start.isoformat() == "2026-01-01T00:00:00+03:00"
    assert year.end.isoformat() == "2027-01-01T00:00:00+03:00"
    assert year.display == "01.01.2026 — 31.12.2026"

    custom = _period(period="custom", date="01.12.2026 — 05.12.2026, 10.12.2026")
    assert custom.intervals == (
        (datetime.date(2026, 12, 1), datetime.date(2026, 12, 5)),
        (datetime.date(2026, 12, 10), datetime.date(2026, 12, 10)),
    )
    assert (custom.date_from, custom.date_to) == (datetime.date(2026, 12, 1), datetime.date(2026, 12, 10))
    assert custom.display == "01.12.2026 — 05.12.2026, 10.12.2026"

    single = _period(period="custom", date="15.12.2026")
    assert single.intervals == ((datetime.date(2026, 12, 15), datetime.date(2026, 12, 15)),)
    assert single.display == "15.12.2026"
    merged = _period(period="custom", date="03.12.2026, 01.12.2026, 02.12.2026")
    assert merged.intervals == ((datetime.date(2026, 12, 1), datetime.date(2026, 12, 3)),)
    for bad in ("abc", "01.12.2026 — 32.12.2026", "01.12.2026 — 02.12.2026 — 03.12.2026"):
        with pytest.raises(reports().ReportError) as error:
            _period(period="custom", date=bad)
        assert error.value.code == "report_period_date"


def test_custom_period_gaps_month_gaps_and_year_counts():
    """Произвольный период считает только выбранные дни, не заполняя промежутки; год — весь год."""
    user = support_tasks.staff_user()
    author = support_tasks.staff_user()
    for day in (1, 3, 8, 10):
        _task(f"День {day}", user, author=author, status="done",
              completed_at=datetime.datetime(2026, 12, day, 12, 0, tzinfo=MOSCOW))
    custom = reports().build(user, {"period": "custom", "date": "01.12.2026 — 03.12.2026, 10.12.2026"}, now=NOW)
    assert _row(custom, user)["completed"] == 3
    year = reports().build(user, {"period": "year", "date": "15.12.2026"}, now=NOW)
    assert _row(year, user)["completed"] == 4
