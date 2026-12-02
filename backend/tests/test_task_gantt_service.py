"""SPEC-023, этап 4: календарные интервалы, видимость и пакетная SVG-раскладка."""
from datetime import date, datetime, timezone as dt_timezone
import time
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from tests import support, support_tasks as helpers

pytestmark = pytest.mark.django_db


def service():
    from apps.tasks.services import gantt
    return gantt


def task_at(actor, title="Полоса", start="2026-12-05T12:00:00+00:00", deadline=date(2026, 12, 12), **extra):
    task = helpers.make_task(title, author=actor, deadline=deadline, **extra)
    task.created_at = datetime.fromisoformat(start)
    type(task).objects.filter(pk=task.pk).update(created_at=task.created_at)
    return task


def raw(task, other, kind="fs"):
    return support.model("tasks.TaskLink").objects.create(
        task=task, depends_on=other, type=kind, created_by=task.author)


def ids(tasks):
    return {task.pk for task in tasks}


def test_month_bounds_and_intersection():
    gantt = service()
    assert gantt.month_bounds("2024-02") == (date(2024, 2, 1), date(2024, 2, 29))
    with patch.object(timezone, "now", return_value=datetime(2026, 11, 30, 22, tzinfo=dt_timezone.utc)):
        assert gantt.month_bounds(None) == (date(2026, 12, 1), date(2026, 12, 31))
    actor = helpers.staff_user()
    through = task_at(actor, start="2026-11-01T12:00:00+00:00", deadline=date(2027, 1, 5))
    first = task_at(actor, start="2026-11-01T12:00:00+00:00", deadline=date(2026, 12, 1))
    last = task_at(actor, start="2026-12-31T12:00:00+00:00", deadline=date(2027, 1, 2))
    task_at(actor, start="2026-11-01T12:00:00+00:00", deadline=date(2026, 11, 30))
    task_at(actor, start="2027-01-01T12:00:00+00:00", deadline=date(2027, 1, 2))
    assert ids(gantt.rows(actor, "2026-12")["rows"]) == {through.pk, first.pk, last.pk}
    for invalid in ("2026-13", "2026-2", "0000-01", "oops"):
        with pytest.raises(ValueError):
            gantt.month_bounds(invalid)


def test_rows_exclude_no_deadline_and_invisible():
    actor = helpers.staff_user()
    visible = task_at(actor)
    no_deadline = task_at(actor, deadline=None)
    task_at(helpers.staff_user(), "Невидимая")
    task_at(actor, "Удалённая", deleted_at=timezone.now())
    observed = task_at(helpers.staff_user(), "Наблюдаемая")
    helpers.add_member(observed, actor, role="observer")
    data = service().rows(actor, "2026-12")
    assert ids(data["rows"]) == {visible.pk, observed.pk}
    assert ids(data["no_deadline"]) == {no_deadline.pk}
    assert data["out_of_scale"] == []


def test_layout_bars_and_links_only_visible():
    gantt = service()
    actor = helpers.staff_user()
    target = task_at(actor, "Зависимая")
    visible = [task_at(actor, f"Предшественник {kind}") for kind in ("ss", "sf", "fs", "ff")]
    links = [raw(target, other, kind) for kind, other in zip(("ss", "sf", "fs", "ff"), visible)]
    hidden = task_at(helpers.staff_user(), "Невидимая")
    outside = task_at(actor, "Другой месяц", start="2027-01-01T12:00:00+00:00",
                      deadline=date(2027, 1, 5))
    excluded = [raw(target, hidden), raw(target, outside)]
    data = gantt.rows(actor, "2026-12")
    assert {link.pk for link in data["links"]} == {link.pk for link in links}
    with CaptureQueriesContext(connection) as captured:
        # Даже при переданных лишних связях layout не раскрывает отсутствующие строки.
        chart = gantt.layout(data, [*links, *excluded])
    assert len(captured) == 0
    bars = {bar["task"].pk: bar for bar in chart["bars"]}
    assert set(bars) == {target.pk, *(other.pk for other in visible)}
    assert all(bar["width"] > 0 for bar in bars.values())
    assert len(chart["links"]) == 4
    for arrow in chart["links"]:
        link = arrow["link"]
        source, dest = bars[link.depends_on_id], bars[link.task_id]
        assert arrow["x1"] == source["x"] + (source["width"] if link.type[0] == "f" else 0)
        assert arrow["x2"] == dest["x"] + (dest["width"] if link.type[1] == "f" else 0)
        assert arrow["label"] == link.get_type_display()
        assert arrow["path"]


def test_clipped_month():
    actor = helpers.staff_user()
    whole = task_at(actor, start="2026-11-01T12:00:00+00:00", deadline=date(2027, 1, 1))
    single = task_at(actor, start="2026-12-31T12:00:00+00:00", deadline=date(2026, 12, 31))
    data = service().rows(actor, "2026-12")
    bars = {bar["task"].pk: bar for bar in service().layout(data, data["links"])["bars"]}
    assert (bars[whole.pk]["start"], bars[whole.pk]["end"]) == (date(2026, 12, 1), date(2026, 12, 31))
    assert bars[whole.pk]["width"] == 31 * bars[single.pk]["width"]
    assert bars[single.pk]["x"] + bars[single.pk]["width"] == bars[whole.pk]["x"] + bars[whole.pk]["width"]


def test_created_date_moscow_month_boundary():
    actor = helpers.staff_user()
    boundary = task_at(actor, start="2026-11-30T22:30:00+00:00", deadline=date(2026, 12, 1))
    # Активный часовой пояс не должен влиять ни на SQL, ни на Python.
    with timezone.override(ZoneInfo("America/Los_Angeles")):
        assert service().created_date(boundary) == date(2026, 12, 1)
        assert ids(service().rows(actor, "2026-11")["rows"]) == set()
        assert ids(service().rows(actor, "2026-12")["rows"]) == {boundary.pk}


def test_deadline_before_created_goes_out_of_scale():
    actor = helpers.staff_user()
    invalid = task_at(actor, start="2027-01-03T12:00:00+00:00", deadline=date(2026, 11, 30))
    boundary = task_at(actor, start="2026-11-30T22:30:00+00:00", deadline=date(2026, 11, 30))
    data = service().rows(actor, "2026-12")
    assert data["rows"] == []
    assert ids(data["out_of_scale"]) == {invalid.pk, boundary.pk}
    assert service().layout(data, data["links"])["bars"] == []


def test_query_count_constant():
    actor = helpers.staff_user()
    target = task_at(actor)
    raw(target, task_at(actor))

    def measure():
        service().rows(actor, "2026-12")  # одинаковый прогрев прав/структуры
        with CaptureQueriesContext(connection) as captured:
            data = service().rows(actor, "2026-12")
            service().layout(data, data["links"])
        link_reads = [query for query in captured if 'FROM "tasks_tasklink"' in query["sql"]]
        assert len(link_reads) == 1
        return len(captured), len(data["links"])

    count, size = measure()
    assert size == 1
    for index in range(20):
        raw(target, task_at(actor, f"Пакетная {index}"))
    many_count, many_size = measure()
    assert many_size == 21 and many_count == count


def test_500_tasks_1000_links_under_two_seconds(capsys):
    """NFR-785: 500 зависимых задач и два корня, 1000 связей без N+1."""
    gantt = service()
    actor = helpers.staff_user()
    roots = [task_at(actor, f"Корень {index}") for index in range(2)]

    def measure():
        with CaptureQueriesContext(connection) as captured:
            started = time.perf_counter()
            data = gantt.rows(actor, "2026-12")
            chart = gantt.layout(data, data["links"])
            elapsed = time.perf_counter() - started
        return data, chart, elapsed, len(captured)

    gantt.rows(actor, "2026-12")  # одинаковый прогрев прав/структуры
    small_data, small_chart, _, small_queries = measure()
    assert len(small_data["rows"]) == len(small_chart["bars"]) == 2
    assert small_data["links"] == small_chart["links"] == []

    tasks = [task_at(actor, f"Нагрузочная {index}") for index in range(500)]
    TaskLink = support.model("tasks.TaskLink")
    TaskLink.objects.bulk_create([
        TaskLink(task=task, depends_on=root, type="fs", created_by=actor)
        for task in tasks for root in roots
    ])

    gantt.rows(actor, "2026-12")  # тот же прогрев, не входит в замер
    data, chart, elapsed, queries = measure()
    assert ids(data["rows"]) == ids([*roots, *tasks])
    assert len(chart["bars"]) == 502
    assert len(data["links"]) == len(chart["links"]) == 1000
    assert queries == small_queries, (small_queries, queries)
    assert elapsed < 2.0, f"NFR-785: {elapsed:.6f} с, {queries} SQL"
    with capsys.disabled():
        print(f"\nNFR-785: {elapsed:.6f} с; SQL {small_queries} → {queries}; "
              "502 задачи, 1000 связей")
