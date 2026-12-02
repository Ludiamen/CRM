"""T-22016: отдельное уведомление владельцу при резервном назначении."""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.db import transaction
from django.utils import timezone

from apps.notify.models import Notification
from apps.notify.services import kinds, prefs
from apps.tasks import tasks as jobs
from apps.tasks.services import notify_rules, tasks, template_runs, template_recurrence, templates
from apps.tasks.services.errors import TasksError
from tests import support, support_tasks

pytestmark = pytest.mark.django_db
CODE = "tasks.flow_no_assignee"
TITLE = "В потоке некому назначить задачу"


@pytest.fixture
def team():
    owner, author = [support_tasks.staff_user(full_name=name)
                     for name in ("Владелец Синтетический", "Автор Синтетический")]
    group = support.model("groups.Group").objects.create(title="Поток", owner=owner)
    for user in (owner, author):
        support.model("groups.GroupMember").objects.create(
            group=group, user=user, role="owner" if user == owner else "member")
    # Потерянный ручной распределитель позволяет автору оставаться участником.
    departed = support_tasks.staff_user()
    support.model("groups.TaskFlow").objects.create(
        group=group, enabled=True, mode="manual", manual_distributor=departed, workdays=2)
    return group, owner, author


def create(team, *, own=False, **fields):
    group, owner, author = team
    return tasks.create(owner if own else author, title="Закрытое название",
                        description="Закрытое описание", assignee=owner, group=group, **fields)


@pytest.mark.parametrize("own", [False, True])
def test_assignment_to_owner_sends_both_kinds_once(team, own):
    task = create(team, own=own)
    notes = Notification.objects.filter(object_ref=f"tasks.task:{task.pk}")
    assert list(notes.order_by("kind").values_list("kind", "user_id")) == (
        [(CODE, team[1].pk)] if own else [("tasks.assigned", team[1].pk), (CODE, team[1].pk)])
    for note in notes:
        assert list(note.deliveries.values_list("channel", flat=True)) == ["email"]


def test_no_duplicate_flow_no_assignee_on_retry(team):
    task = create(team)
    note = Notification.objects.get(kind=CODE, object_ref=f"tasks.task:{task.pk}")
    for read_at in (None, timezone.now()):
        note.read_at = read_at
        note.save(update_fields=["read_at"])
        jobs.notify(task, CODE, [team[1], team[1]])
    assert Notification.objects.filter(kind=CODE, object_ref=note.object_ref).count() == 1
    assert note.deliveries.count() == 1


def test_external_text_has_no_task_title(team):
    task = create(team)
    kind = kinds.get(CODE)
    assert (kind.title, kind.module, kind.order, kind.default_channels) == (
        TITLE, "Задачи", 218, ("portal", "email"))
    assert kind.external_text == TITLE and kind.external_text_of is None
    for private in (task.title, task.description, team[1].full_name, team[2].full_name):
        assert private not in kind.external_text
    assert kind.available(team[1]) is True
    assert kind.available(support.make_employee()) is False
    assert kind.still_relevant is notify_rules.still_relevant
    ref = f"tasks.task:{task.pk}"
    assert kind.still_relevant(team[1].pk, ref) is True
    task.status = "done"
    task.save(update_fields=["status"])
    assert kind.still_relevant(team[1].pk, ref) is False
    assert kind.still_relevant(team[1].pk, "tasks.task:999999999") is False


def test_email_preference_keeps_portal(team):
    assert prefs.save(team[1], table={CODE: []}) is True
    task = create(team)
    note = Notification.objects.get(kind=CODE, object_ref=f"tasks.task:{task.pk}")
    assert not note.deliveries.exists()
    assert prefs.channels_for(team[1].pk, kinds.get(CODE)) == []


def test_manual_rollback_leaves_no_notification(team):
    with pytest.raises(TasksError):
        with transaction.atomic():
            create(team)
            raise TasksError("checklist_title_range")
    assert not Notification.objects.filter(kind=CODE).exists()


@pytest.mark.parametrize("fail", [False, True])
def test_template_notifies_only_after_successful_savepoint(
        team, fail, monkeypatch, django_capture_on_commit_callbacks):
    start = datetime(2027, 1, 6, 9, tzinfo=ZoneInfo("Europe/Moscow"))
    monkeypatch.setattr(template_runs, "_now", lambda: start - timedelta(days=1))
    template = support.model("tasks.TaskTemplate").objects.create(
        owner=team[2], assignee=team[1], title="Плановая", group=team[0])
    schedule = template_runs.save_schedule(team[2], template.pk, rule=template_recurrence.Rule(
        start_date=start.date(), at=time(9), frequency="daily"))
    if fail:
        def denied(*args):
            raise TasksError("checklist_title_range")
        monkeypatch.setattr(templates, "copy_checklists", denied)
    with django_capture_on_commit_callbacks(execute=True):
        assert template_runs.run_due(now=start) == (0 if fail else 1)
        assert not Notification.objects.filter(kind=CODE).exists()
    assert Notification.objects.filter(kind=CODE, user=team[1]).count() == (0 if fail else 1)
    with django_capture_on_commit_callbacks(execute=True):
        assert template_runs.run_due(now=start) == 0
    assert schedule.runs.count() == 1
    assert Notification.objects.filter(kind=CODE).count() == (0 if fail else 1)
