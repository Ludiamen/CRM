"""Срез 019: хранение учёта времени (FR-960/961/964, NFR-763)."""
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from django.db import IntegrityError, transaction

from tests import support
from tests.support_tasks import make_task, staff_user

pytestmark = pytest.mark.django_db


def _entry(**fields):
    return support.model("tasks.TimeEntry")(**fields)


def _timer(task, user, **fields):
    return _entry(task=task, user=user, source="timer", work_date=date(2026, 12, 1),
                  started_at=datetime(2026, 12, 1, 9, tzinfo=timezone.utc), token=uuid.uuid4(),
                  **fields)


def test_active_timer_index_name_and_predicate():
    constraints = {item.name: item for item in support.model("tasks.TimeEntry")._meta.constraints}
    assert "tasks_time_active_user_uniq" in constraints
    index = constraints["tasks_time_active_user_uniq"]
    assert tuple(index.fields) == ("user",)
    sql = str(index.condition)
    assert "ended_at__isnull" in sql and "source" in sql and "timer" in sql
    assert len("tasks_time_active_user_uniq") <= 30


def test_existing_tasks_get_plan_null_and_tracking_on():
    task = make_task()
    task.refresh_from_db()
    assert task.planned_minutes is None
    assert task.tracking_enabled is True


def test_row_shape_by_source():
    task = make_task()
    owner = task.author
    manual_ok = _entry(task=task, user=owner, source="manual", work_date=date(2026, 12, 1), minutes=30,
                       ended_at=datetime(2026, 12, 1, 10, tzinfo=timezone.utc))
    manual_ok.save()
    for bad in (
        dict(source="manual", work_date=date(2026, 12, 1), minutes=None,
             ended_at=datetime(2026, 12, 1, 10, tzinfo=timezone.utc)),
        dict(source="manual", work_date=date(2026, 12, 1), minutes=30),
        dict(source="timer", work_date=date(2026, 12, 1), minutes=None,
             started_at=None, ended_at=None, token=uuid.uuid4()),
        dict(source="other", work_date=date(2026, 12, 1), minutes=10,
             ended_at=datetime(2026, 12, 1, 10, tzinfo=timezone.utc), token=None),
    ):
        with pytest.raises(IntegrityError), transaction.atomic():
            _entry(task=task, user=owner, **bad).save()
    _timer(task, owner).save()


def test_partial_unique_one_active_timer():
    task = make_task()
    owner = staff_user()
    _timer(task, owner).save()
    with pytest.raises(IntegrityError), transaction.atomic():
        _timer(task, owner).save()


def test_note_and_plan_bounds():
    task = make_task()
    with pytest.raises(IntegrityError), transaction.atomic():
        support.model("tasks.Task").objects.filter(pk=task.pk).update(planned_minutes=60001)
    with pytest.raises(IntegrityError), transaction.atomic():
        _entry(task=task, user=task.author, source="manual", work_date=date(2026, 12, 1), minutes=1441,
               ended_at=datetime(2026, 12, 1, 10, tzinfo=timezone.utc)).save()


def test_timer_over_1440_minutes_allowed():
    task = make_task()
    owner = staff_user()
    entry = _timer(task, owner)
    entry.ended_at = entry.started_at + timedelta(minutes=1500)
    entry.minutes = 1500
    entry.save()


def test_task_purge_and_stand_remove_entries():
    from apps.tasks.services import retention

    task = make_task(deleted_at=datetime.now(timezone.utc) - timedelta(days=365 * 10))
    owner = staff_user()
    entry = _timer(task, owner)
    entry.ended_at = entry.started_at + timedelta(minutes=5)
    entry.minutes = 5
    entry.save()
    slot_model = support.model("tasks.TimerSlot")
    slot, _ = slot_model.objects.get_or_create(user=owner, defaults={"version": 1})
    slot_model.objects.filter(pk=slot.pk).update(version=1)
    slot.refresh_from_db()
    request_model = support.model("tasks.TimeClosureRequest")
    request_model.objects.create(timer_id=entry.pk, token=entry.token, user=owner,
                                 revoked_at=datetime.now(timezone.utc))

    assert retention.purge()["tasks"] >= 1

    assert not support.model("tasks.TimeEntry").objects.filter(task_id=task.pk).exists()
    assert not request_model.objects.filter(timer_id=entry.pk).exists()
    assert not request_model.objects.filter(user=owner).exists()
    slot.refresh_from_db()
    assert slot.version == 1
    assert slot.active_entry_id is None


def test_migration_adds_plan_and_tracking_without_data_step():
    import ast
    from pathlib import Path as _Path

    path = _Path(__file__).resolve().parents[1] / "apps/tasks/migrations/0006_task_time.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Migration")
    assigned = {t.id: n.value for n in cls.body if isinstance(n, ast.Assign)
                for t in n.targets if isinstance(t, ast.Name)}
    calls = [n for n in ast.walk(assigned["operations"]) if isinstance(n, ast.Call)]
    added = [call for call in calls if getattr(call.func, "attr", "") == "AddField"]
    fields = {}
    for call in added:
        options = {kw.arg: kw.value for kw in call.keywords}
        name = ast.literal_eval(options["name"])
        fields[name] = ast.unparse(options["field"])
    assert "planned_minutes" in fields and "null=True" in fields["planned_minutes"]
    assert "tracking_enabled" in fields and "default=True" in fields["tracking_enabled"]
    run_python = [call for call in calls if getattr(call.func, "attr", "") == "RunPython"]
    assert not run_python, "миграция заполняет данные отдельным шагом"

    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute("CREATE TEMP TABLE mig019_probe (id serial PRIMARY KEY, title text) ON COMMIT DROP")
        cursor.execute("INSERT INTO mig019_probe (title) VALUES ('старая задача')")
        cursor.execute("ALTER TABLE mig019_probe ADD COLUMN planned_minutes integer NULL")
        cursor.execute("ALTER TABLE mig019_probe ADD COLUMN tracking_enabled boolean NOT NULL DEFAULT true")
        cursor.execute("SELECT planned_minutes, tracking_enabled FROM mig019_probe")
        assert cursor.fetchone() == (None, True)


def test_database_predicate_has_partial_index():
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT indexdef FROM pg_indexes
            WHERE tablename = 'tasks_timeentry' AND indexname = 'tasks_time_active_user_uniq'
        """)
        row = cursor.fetchone()
    assert row, "частичный уникальный индекс не создан в PostgreSQL"
    definition = row[0].lower()
    assert "unique" in definition
    assert "(ended_at is null)" in definition
    assert "user_id" in definition
    assert "source" in definition and "= 'timer'::text" in definition
    assert " and " in definition and " or " not in definition and ">=" not in definition


def test_purge_does_not_delete_request_of_another_task():
    """ID задачи не совпадает с ID записи: чужая заявка отзыва не должна удаляться."""
    from apps.tasks.services import retention

    old_task = make_task(deleted_at=datetime.now(timezone.utc) - timedelta(days=365 * 10))
    live_task = make_task()
    owner = staff_user()
    entry = _timer(live_task, owner)
    entry.pk = old_task.pk
    entry.ended_at = entry.started_at + timedelta(minutes=2)
    entry.minutes = 2
    entry.save(force_insert=True)
    request_model = support.model("tasks.TimeClosureRequest")
    request = request_model.objects.create(timer=entry, token=entry.token, user=owner,
                                           revoked_at=datetime.now(timezone.utc))
    retention.purge()
    assert request_model.objects.filter(pk=request.pk).exists()
    assert support.model("tasks.TimeEntry").objects.filter(pk=entry.pk).exists()
