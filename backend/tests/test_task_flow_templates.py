"""SPEC-022, этап 3: личные шаблоны, поток и атомарный запуск."""
from datetime import date, datetime, time, timedelta
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.tasks.services import templates, template_runs, template_recurrence
from apps.tasks.services.errors import TasksError
from tests import support, support_tasks

pytestmark = pytest.mark.django_db
START = datetime(2027, 1, 6, 9, tzinfo=ZoneInfo("Europe/Moscow"))


@pytest.fixture
def team(monkeypatch):
    owner, first, second = [support_tasks.staff_user(full_name=name)
                            for name in ("Владелец", "Альфа", "Бета")]
    group = support.model("groups.Group").objects.create(title="Шаблонный поток", owner=owner)
    for user in (owner, first, second):
        support.model("groups.GroupMember").objects.create(
            group=group, user=user, role="owner" if user == owner else "member")
    flow = support.model("groups.TaskFlow").objects.create(group=group, enabled=True, workdays=2)
    # Сохранённый до включения потока шаблон: проверяем запуск независимо от save_template.
    template = support.model("tasks.TaskTemplate").objects.create(
        owner=owner, assignee=owner, title="Плановая задача", group=group,
        checklist_data=[{"title": "Проверка", "items": ["Пункт"]}])
    monkeypatch.setattr(template_runs, "_now", lambda: START - timedelta(days=1))
    from apps.tasks.services import flow as task_flow
    monkeypatch.setattr(task_flow, "moscow_today", lambda: START.date())
    return owner, first, second, group, flow, template


def schedule_for(team, **changes):
    return template_runs.save_schedule(team[0], team[5].pk, rule=template_recurrence.Rule(**{
        "start_date": START.date(), "at": time(9), "frequency": "daily", **changes,
    }))


def denied(team, schedule, reason):
    assert template_runs.run_due(now=START) == 0
    assert template_runs.run_due(now=START) == 0
    schedule.refresh_from_db()
    assert (schedule.state, schedule.pause_reason) == ("paused", reason)
    assert schedule.processed_at is None and schedule.success_count == 0
    assert not support.model("tasks.Task").objects.filter(author=team[0]).exists()
    run = schedule.runs.get()
    assert (run.result, run.reason, run.task_id) == ("denied", reason, None)
    assert support.model("core.AuditEvent").objects.filter(
        action="tasks.template_run_denied", object_id=str(schedule.pk), after__reason=reason).exists()


def test_template_saves_visible_group_only(team):
    owner, first, _, group, _, template = team
    saved = templates.save_template(owner, title="С группой", assignee=owner, group=group)
    assert saved.group_id == group.pk
    assert not templates.visible_templates(first).filter(pk=saved.pk).exists()
    foreign = support.model("groups.Group").objects.create(title="Чужая открытая", owner=first)
    for value, code in ((foreign, "group_member_required"), (999999999, "group_missing")):
        with pytest.raises(TasksError) as error:
            templates.save_template(owner, template_id=template.pk, group=value)
        assert error.value.code == code
    saved = templates.save_template(owner, template_id=saved.pk, group=None)
    saved.refresh_from_db()
    assert saved.group_id is None


def test_template_group_archived_rejected(team):
    group = team[3]
    group.archived_at = timezone.now()
    group.save()
    with pytest.raises(TasksError) as error:
        templates.save_template(team[0], title="Архив", assignee=team[0], group=group)
    assert error.value.code == "group_archived"
    group.deleted_at = timezone.now()
    group.save()
    with pytest.raises(TasksError) as error:
        templates.save_template(team[0], title="Удалена", assignee=team[0], group=group)
    assert error.value.code == "group_missing"


def test_task_from_template_uses_flow(team):
    task = templates.create_task_from_template(team[0], team[5].pk)
    assert (task.group_id, task.assignee_id) == (team[3].pk, team[1].pk)
    assert task.checklists.get().items.get().title == "Пункт"


def test_run_creates_task_in_group_and_flow(team):
    schedule = schedule_for(team)
    assert template_runs.run_due(now=START) == 1
    task = schedule.runs.get(result="created").task
    assert (task.group_id, task.assignee_id) == (team[3].pk, team[1].pk)
    assert task.checklists.get().items.get().title == "Пункт"
    team[4].refresh_from_db()
    assert team[4].last_assignee_id == team[1].pk


def dismiss_saved_assignee(team):
    saved = support_tasks.staff_user()
    support.model("tasks.TaskTemplate").objects.filter(pk=team[5].pk).update(assignee=saved)
    support.model("core.User").objects.filter(pk=saved.pk).update(state="dismissed")


def test_dismissed_template_assignee_does_not_block_flow(team):
    dismiss_saved_assignee(team)
    schedule = schedule_for(team)
    assert template_runs.run_due(now=START) == 1
    assert schedule.runs.get().task.assignee_id == team[1].pk


def test_flow_off_dismissed_assignee_pauses(team):
    dismiss_saved_assignee(team)
    team[4].enabled = False
    team[4].save()
    denied(team, schedule_for(team), "assignee_dismissed")


def test_flow_assignee_removed_from_coexecutors(team):
    support.model("tasks.TaskTemplateMember").objects.create(template=team[5], user=team[1])
    support.model("tasks.TaskTemplateMember").objects.create(template=team[5], user=team[2])
    schedule = schedule_for(team)
    assert template_runs.run_due(now=START) == 1
    task = schedule.runs.get().task
    assert task.assignee_id == team[1].pk
    assert list(task.members.values_list("user_id", flat=True)) == [team[2].pk]


def test_template_explicit_deadline_wins(team):
    schedule = schedule_for(team, deadline_days=4)
    assert template_runs.run_due(now=START + timedelta(days=8, hours=1)) == 1
    task = schedule.runs.get().task
    assert task.group_id == team[3].pk
    assert task.deadline == date(2027, 1, 18)


def test_overdue_run_without_explicit_deadline_uses_creation_date(team, monkeypatch):
    from apps.tasks.services import flow
    from apps.org.services import calendar
    created_on = date(2027, 2, 1)
    monkeypatch.setattr(flow, "moscow_today", lambda: created_on)
    schedule = schedule_for(team)
    assert template_runs.run_due(now=START + timedelta(days=8, hours=1)) == 1
    assert schedule.runs.get().task.deadline == calendar.add_working_days(created_on, 2)


def test_archived_group_pauses_without_duplicate(team):
    schedule = schedule_for(team)
    team[3].archived_at = timezone.now()
    team[3].save()
    denied(team, schedule, "group_archived")


def test_deleted_group_pauses_group_missing(team):
    schedule = schedule_for(team)
    team[3].deleted_at = timezone.now()
    team[3].save()
    denied(team, schedule, "group_missing")


def test_owner_left_group_pauses(team):
    schedule = schedule_for(team)
    team[3].members.filter(user=team[0]).delete()
    denied(team, schedule, "group_member_required")


def test_template_without_group_unchanged(team):
    support.model("tasks.TaskTemplate").objects.filter(pk=team[5].pk).update(group=None)
    schedule = schedule_for(team)
    assert template_runs.run_due(now=START) == 1
    task = schedule.runs.get().task
    assert (task.group_id, task.assignee_id, task.deadline) == (None, team[0].pk, None)


def test_checklist_failure_rolls_back_task_and_cursor(team, monkeypatch, django_capture_on_commit_callbacks):
    from apps.tasks import tasks as jobs
    notify = Mock()
    monkeypatch.setattr(jobs, "notify", notify)
    copy = templates.copy_checklists
    def fail(*args):
        copy(*args)
        raise TasksError("checklist_title_range", "title")
    monkeypatch.setattr(templates, "copy_checklists", fail)
    schedule = schedule_for(team)
    with django_capture_on_commit_callbacks(execute=True):
        denied(team, schedule, "checklist_title_range")
    team[4].refresh_from_db()
    assert team[4].last_assignee_id is None
    assert not schedule.runs.filter(result="created").exists()
    assert not support.model("tasks.TaskChecklist").objects.filter(task__author=team[0]).exists()
    notify.assert_not_called()


def test_two_ticks_one_schedule_with_flow_no_duplicate(team):
    schedule = schedule_for(team)
    assert template_runs.run_due(now=START) == 1
    assert template_runs.run_due(now=START) == 0
    assert schedule.runs.count() == 1
    assert team[3].tasks.count() == 1
    team[4].refresh_from_db()
    assert team[4].last_assignee_id == team[1].pk


def test_manual_resume_after_flow_pause(team, monkeypatch):
    schedule = schedule_for(team)
    team[3].archived_at = timezone.now()
    team[3].save()
    denied(team, schedule, "group_archived")
    team[3].archived_at = None
    team[3].save()
    monkeypatch.setattr(template_runs, "_now", lambda: START + timedelta(hours=1))
    resumed = template_runs.resume_schedule(team[0], team[5].pk)
    assert resumed.next_run_at == START + timedelta(days=1)
    assert template_runs.run_due(now=START + timedelta(days=1)) == 1
    assert list(schedule.runs.order_by("pk").values_list("result", flat=True)) == ["denied", "created"]


def test_template_form_group_get_post(team):
    client = support.logged_in(team[0])
    url = reverse("tasks:template", args=[team[5].pk])
    html = client.get(url).content.decode()
    assert 'name="group"' in html
    assert f'value="{team[3].pk}" selected' in html
    assert client.post(url, {"title": "Без группы", "assignee": team[0].pk, "group": ""}).status_code == 302
    team[5].refresh_from_db()
    assert team[5].group_id is None
    assert client.post(url, {"title": "С группой", "assignee": team[0].pk,
                             "group": team[3].pk}).status_code == 302
    team[5].refresh_from_db()
    assert team[5].group_id == team[3].pk


def test_template_form_rejects_foreign_group(team):
    client = support.logged_in(team[0])
    url = reverse("tasks:template", args=[team[5].pk])
    foreign = support.model("groups.Group").objects.create(title="Чужая группа", owner=team[1])
    archived = support.model("groups.Group").objects.create(
        title="Архивная группа", owner=team[0], archived_at=timezone.now())
    support.model("groups.GroupMember").objects.create(group=archived, user=team[0], role="owner")
    html = client.get(url).content.decode()
    assert "Чужая группа" not in html and "Архивная группа" not in html
    response = client.post(url, {"title": "Подмена", "assignee": team[0].pk, "group": foreign.pk})
    assert response.status_code == 200
    assert 'data-code="group_member_required"' in response.content.decode()
    team[5].refresh_from_db()
    assert (team[5].title, team[5].group_id) == ("Плановая задача", team[3].pk)
