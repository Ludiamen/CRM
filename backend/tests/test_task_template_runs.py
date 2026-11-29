from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta
from threading import Event
from zoneinfo import ZoneInfo

import pytest
from django.db import IntegrityError, connection, connections, transaction
from django.test.utils import CaptureQueriesContext

from apps.tasks.services import template_recurrence, templates
from apps.tasks.services.errors import TasksError
from tests import support
from tests.support_tasks import staff_user

pytestmark = pytest.mark.django_db
MOSCOW = ZoneInfo("Europe/Moscow")
START = datetime(2027, 1, 6, 9, tzinfo=MOSCOW)


def setup_schedule(monkeypatch, **changes):
    from apps.tasks.services import template_runs

    owner = staff_user()
    template = templates.save_template(owner, title="Ежедневная задача", assignee=owner)
    rule = template_recurrence.Rule(**({
        "start_date": date(2027, 1, 6), "at": time(9), "frequency": "daily",
    } | changes))
    monkeypatch.setattr(template_runs, "_now", lambda: START - timedelta(days=1))
    schedule = template_runs.save_schedule(owner, template.pk, rule=rule)
    return owner, template, schedule


def test_schedule_constraints(monkeypatch):
    from apps.tasks.services import template_runs

    owner, template, schedule = setup_schedule(monkeypatch)
    again = template_runs.save_schedule(owner, template.pk, rule=template_runs.rule_of(schedule))
    assert again.pk == schedule.pk

    model = support.model("tasks.TaskTemplateRun")
    model.objects.create(schedule=schedule, scheduled_at=START, result="created")
    with pytest.raises(IntegrityError), transaction.atomic():
        model.objects.create(schedule=schedule, scheduled_at=START, result="created")


def test_edit_and_resume_do_not_backfill(monkeypatch):
    from apps.tasks.services import template_runs

    owner, template, schedule = setup_schedule(monkeypatch)
    assert schedule.next_run_at == START
    template_runs.pause_schedule(owner, template.pk)
    monkeypatch.setattr(template_runs, "_now", lambda: START + timedelta(days=3))
    resumed = template_runs.resume_schedule(owner, template.pk)
    assert resumed.next_run_at == START + timedelta(days=4)
    changed = template_runs.save_schedule(owner, template.pk, rule=template_runs.rule_of(schedule))
    assert changed.next_run_at == resumed.next_run_at


def test_delete_retains_run_result(monkeypatch):
    from apps.tasks.services import template_runs

    owner, template, schedule = setup_schedule(monkeypatch)
    task = templates.create_task_from_template(owner, template.pk)
    record = support.model("tasks.TaskTemplateRun").objects.create(
        schedule=schedule, scheduled_at=START, result="created", task=task,
    )
    templates.delete_template(owner, template.pk)
    record.refresh_from_db()
    assert record.task_id == task.pk
    assert support.model("tasks.Task").objects.filter(pk=task.pk).exists()
    assert template_runs.run_due(now=START + timedelta(days=1)) == 0


def test_catchup_from_planned_date(monkeypatch):
    from apps.tasks.services import template_runs

    _, _, schedule = setup_schedule(monkeypatch, deadline_days=2)
    tick = START + timedelta(days=8, hours=1)
    assert template_runs.run_due(now=tick) == 1
    assert template_runs.run_due(now=tick) == 0

    record = schedule.runs.get()
    assert record.scheduled_at == START + timedelta(days=8)
    assert record.task.deadline == date(2027, 1, 16)
    schedule.refresh_from_db()
    assert schedule.success_count == 1
    assert schedule.next_run_at == START + timedelta(days=9)


def test_permission_loss_pauses_without_task(monkeypatch):
    from apps.core.services import permissions
    from apps.tasks.services import template_runs

    owner, template, schedule = setup_schedule(monkeypatch)
    assert permissions.has_permission(owner, "tasks.use")
    owner.roles.clear()
    assert template_runs.run_due(now=START) == 0
    assert not support.model("tasks.Task").objects.filter(author=owner).exists()
    schedule.refresh_from_db()
    assert schedule.state == "paused"
    assert schedule.pause_reason == "template_forbidden"
    assert schedule.runs.get(result="denied").task_id is None
    assert support.model("core.AuditEvent").objects.filter(
        object_id=str(schedule.pk), action="tasks.template_run_denied",
        after__reason="template_forbidden",
    ).exists()


def test_temporary_failure_retries_without_partial_task(monkeypatch):
    from apps.tasks.services import template_runs

    owner, template, schedule = setup_schedule(monkeypatch)
    templates.save_template(owner, template_id=template.pk, checklist_data=[{"title": "Список", "items": ["Пункт"]}])
    copy = templates.copy_checklists

    def drain_then_fail(*args):
        copy(*args)
        raise RuntimeError("Тестовый сбой после записи")

    with monkeypatch.context() as scoped:
        scoped.setattr(templates, "copy_checklists", drain_then_fail)
        assert template_runs.run_due(now=START) == 0
        assert not support.model("tasks.Task").objects.filter(author=owner).exists()
        assert not schedule.runs.exists()
    schedule.refresh_from_db()
    assert schedule.retry_not_before == START + timedelta(minutes=5)
    assert template_runs.run_due(now=START + timedelta(minutes=4)) == 0
    assert template_runs.run_due(now=START + timedelta(minutes=5)) == 1
    assert schedule.runs.get().scheduled_at == START
    assert schedule.runs.get().result == "created"


def test_batch_limit_and_fair_retry(monkeypatch):
    from apps.tasks.services import template_runs

    first_owner, _, first = setup_schedule(monkeypatch)
    _, _, second = setup_schedule(monkeypatch)
    copy = templates.copy_checklists

    def fail_first(actor, *args):
        if actor.pk == first_owner.pk:
            raise RuntimeError("Тестовый сбой первого шаблона")
        return copy(actor, *args)

    monkeypatch.setattr(templates, "copy_checklists", fail_first)
    assert template_runs.run_due(now=START, limit=1) == 0
    assert template_runs.run_due(now=START, limit=1) == 1
    assert not first.runs.exists()
    assert second.runs.count() == 1


@pytest.mark.parametrize("termination, expected", [
    ({"end_date": date(2027, 1, 7)}, START + timedelta(days=1)),
    ({"max_runs": 1}, START + timedelta(days=3)),
])
def test_end_date_and_success_limit(monkeypatch, termination, expected):
    from apps.tasks.services import template_runs

    _, _, schedule = setup_schedule(monkeypatch, **termination)
    assert template_runs.run_due(now=START + timedelta(days=3)) == 1
    assert template_runs.run_due(now=START + timedelta(days=4)) == 0
    schedule.refresh_from_db()
    assert schedule.state == "finished"
    assert schedule.runs.get().scheduled_at == expected


def test_past_deadline_only_for_scheduled_creation(monkeypatch):
    from apps.tasks.services import tasks, template_runs

    owner, template, schedule = setup_schedule(monkeypatch, deadline_days=0)
    monkeypatch.setattr(tasks, "moscow_today", lambda: date(2027, 1, 8))
    with pytest.raises(TasksError) as error:
        templates.create_task_from_template(owner, template.pk, deadline=START.date())
    assert error.value.code == "deadline_past"
    assert template_runs.run_due(now=START + timedelta(days=1, hours=1)) == 1
    assert schedule.runs.get().task.deadline == date(2027, 1, 7)


def test_locks_template_before_schedule(monkeypatch):
    """Единый порядок блокировок у всех пишущих путей — защита от AB-BA."""
    from apps.tasks.services import template_runs

    setup_schedule(monkeypatch)
    with CaptureQueriesContext(connection) as captured:
        template_runs.run_due(now=START)
    locked = [query["sql"] for query in captured.captured_queries if "FOR UPDATE" in query["sql"].upper()]
    template_at = next(i for i, sql in enumerate(locked) if '"tasks_tasktemplate"' in sql)
    schedule_at = next(i for i, sql in enumerate(locked) if '"tasks_tasktemplateschedule"' in sql)
    assert template_at < schedule_at, locked


def test_stale_pointer_is_corrected_without_pause(monkeypatch):
    """Указатель в прошлом, но после курсора: расписание просто сдвигается, без паузы и задачи."""
    from apps.tasks.services import template_runs

    owner, template, schedule = setup_schedule(monkeypatch)
    support.model("tasks.TaskTemplateSchedule").objects.filter(pk=schedule.pk).update(
        processed_at=START, next_run_at=START - timedelta(days=2))
    assert template_runs.run_due(now=START + timedelta(hours=1)) == 0
    schedule.refresh_from_db()
    assert schedule.state == "active"
    assert schedule.pause_reason == ""
    assert schedule.next_run_at == START + timedelta(days=1)
    assert not schedule.runs.exists()


def test_dismissed_assignee_pauses_with_reason(monkeypatch):
    from apps.tasks.services import template_runs

    owner = staff_user()
    assignee = staff_user()
    template = templates.save_template(owner, title="С уволенным", assignee=owner)
    # Исполнителя задаём напрямую: сценарий проверяет увольнение уже настроенного шаблона.
    support.model("tasks.TaskTemplate").objects.filter(pk=template.pk).update(assignee=assignee)
    template.refresh_from_db()
    monkeypatch.setattr(template_runs, "_now", lambda: START - timedelta(days=1))
    schedule = template_runs.save_schedule(owner, template.pk, rule=template_recurrence.Rule(
        start_date=date(2027, 1, 6), at=time(9), frequency="daily"))
    support.model("core.User").objects.filter(pk=assignee.pk).update(state="dismissed")
    assert template_runs.run_due(now=START) == 0
    schedule.refresh_from_db()
    assert schedule.state == "paused"
    assert schedule.pause_reason == "assignee_dismissed"
    assert not support.model("tasks.Task").objects.filter(author=owner).exists()
