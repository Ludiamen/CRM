"""Срез 022, этап 2: очередь, системное назначение и рабочие дни."""
from datetime import date, timedelta

import pytest
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext

from tests import support, support_org, support_tasks

pytestmark = pytest.mark.django_db


@pytest.fixture
def team():
    from apps.groups.models import Group, GroupMember, TaskFlow

    owner = support_tasks.staff_user(full_name="Владелец")
    group = Group.objects.create(title="Поток", owner=owner)
    GroupMember.objects.create(group=group, user=owner, role="owner")
    users = [support_tasks.staff_user(full_name=name) for name in ("Альфа", "Бета", "Гамма")]
    for user in users:
        GroupMember.objects.create(group=group, user=user)
    flow = TaskFlow.objects.create(group=group, workdays=3, enabled=True)
    return group, owner, users, flow


def create(team, **extra):
    from apps.tasks.services import tasks

    group, owner, _, _ = team
    fields = {"title": "Новая задача", "assignee": owner, "group": group,
              "suppress_notification": True}
    fields.update(extra)
    return tasks.create(owner, **fields)


def test_queue_order_excludes_owner_and_inactive(team):
    from apps.groups.services import flow

    group, _, users, _ = team
    for user, state in zip(users[1:], ("dismissed", "blocked")):
        user.state = state
        user.save(update_fields=["state"])
    assert [row.user_id for row in flow.queue_for(group)] == [users[0].pk]


def test_queue_order_case_insensitive_and_equal_names(team):
    from apps.groups.models import GroupMember
    from apps.groups.services import flow

    group, _, users, _ = team
    for user, name in zip(users, ("beta", "Alpha", "alpha")):
        user.full_name = name
        user.save(update_fields=["full_name"])
    GroupMember.objects.filter(group=group, user__in=users).delete()
    for user in reversed(users):
        GroupMember.objects.create(group=group, user=user)
    assert [row.user_id for row in flow.queue_for(group)] == [users[1].pk, users[2].pk, users[0].pk]


def test_twenty_tasks_rotate_three_members(team):
    _, _, users, flow = team
    assert [create(team).assignee_id for _ in range(20)] == [users[i % 3].pk for i in range(20)]
    flow.refresh_from_db()
    assert flow.last_assignee_id == users[1].pk


def test_single_candidate_repeats_without_losing_queue(team):
    group, _, users, flow = team
    group.members.filter(user__in=users[1:]).delete()
    assert [create(team).assignee_id for _ in range(3)] == [users[0].pk] * 3
    flow.refresh_from_db()
    assert flow.last_assignee_id == users[0].pk


def test_member_left_skipped_and_tasks_kept(team):
    group, _, users, _ = team
    old = create(team)
    group.members.filter(user=users[1]).delete()
    assert create(team).assignee_id == users[2].pk
    old.refresh_from_db()
    assert old.assignee_id == users[0].pk


def test_last_assignee_survives_membership_change(team):
    group, _, users, flow = team
    create(team)
    group.members.filter(user=users[0]).delete()
    flow.refresh_from_db()
    assert flow.last_assignee_id == users[0].pk
    assert create(team).assignee_id == users[1].pk


def test_empty_queue_falls_back_to_owner(team):
    group, owner, users, flow = team
    group.members.filter(user__in=users).delete()
    task = create(team)
    assert task.assignee_id == owner.pk
    assert task.flow_fallback is True
    flow.refresh_from_db()
    assert flow.mode == "queue"


def test_owner_unavailable_manual_create_error(team):
    from apps.tasks.services import flow
    from apps.tasks.services.errors import TasksError

    group, owner, users, _ = team
    group.members.filter(user__in=users).delete()
    owner.state = "dismissed"
    owner.save(update_fields=["state"])
    with pytest.raises(TasksError) as raised:
        flow.apply(group, owner, deadline=None)
    assert raised.value.code == "flow_no_assignee"
    assert not group.tasks.exists()


def test_manual_mode_assigns_distributor(team):
    _, _, users, flow = team
    flow.mode, flow.manual_distributor = "manual", users[2]
    flow.save()
    assert create(team).assignee_id == users[2].pk


@pytest.mark.parametrize("unavailable", ["left", "dismissed", "blocked"])
def test_manual_distributor_unavailable_falls_back_to_owner(team, unavailable):
    group, owner, users, flow = team
    flow.mode, flow.manual_distributor = "manual", users[1]
    flow.save()
    if unavailable == "left":
        group.members.filter(user=users[1]).delete()
    else:
        users[1].state = unavailable
        users[1].save(update_fields=["state"])
    task = create(team)
    assert task.assignee_id == owner.pk and task.flow_fallback is True
    flow.refresh_from_db()
    assert flow.mode == "manual" and flow.manual_distributor_id == users[1].pk


def test_manual_distributor_and_owner_unavailable(team):
    from apps.tasks.services import tasks
    from apps.tasks.services.errors import TasksError

    group, owner, users, flow = team
    flow.mode, flow.manual_distributor = "manual", users[1]
    flow.save()
    group.members.filter(user__in=[owner, users[1]]).delete()
    with pytest.raises(TasksError) as raised:
        tasks.create(users[0], title="Нельзя", assignee=users[0], group=group)
    assert raised.value.code == "flow_no_assignee"
    assert not group.tasks.exists()


def test_flow_assigns_member_without_tasks_assign(team):
    from apps.groups.models import GroupMember
    from apps.tasks.services import tasks

    group, _, users, _ = team
    creator = support.make_with_permissions("tasks.use", "groups.use")
    GroupMember.objects.create(group=group, user=creator)
    task = tasks.create(creator, title="Поток", assignee=creator, group=group,
                        members=[users[0]], observers=[users[0]], suppress_notification=True)
    assert task.assignee_id == users[0].pk and task.author_id == creator.pk
    assert not task.members.exists()


def test_flow_assigns_different_unit_member(team):
    from apps.tasks.services import access

    _, owner, users, _ = team
    first, second = support_org.make_unit(), support_org.make_unit()
    support_org.make_member(owner, first)
    support_org.make_member(users[0], second)
    assert not access.manages(owner, users[0])
    assert create(team).assignee_id == users[0].pk


def test_manual_assign_still_requires_tasks_assign(team):
    from apps.tasks.services.errors import TasksError

    _, _, users, flow = team
    flow.enabled = False
    flow.save()
    with pytest.raises(TasksError) as raised:
        create(team, assignee=users[0], flow_authorized=True)
    assert raised.value.code == "assignee_forbidden"


def test_enable_or_edit_flow_does_not_reassign(team):
    from apps.groups.services import flow

    group, owner, users, row = team
    old = create(team)
    flow.disable(owner, group)
    flow.save(owner, group, mode="manual", workdays=4, distributor=users[2])
    row.refresh_from_db()
    old.refresh_from_db()
    assert row.last_assignee_id == users[0].pk and old.assignee_id == users[0].pk
    assert create(team).assignee_id == users[2].pk


def _calendar(weekdays):
    from apps.org.models import WorkCalendar
    WorkCalendar.objects.update_or_create(defaults={"work_weekdays": weekdays})


def test_deadline_adds_working_days_over_weekend_holiday_and_transfer(team):
    from apps.org.models import CalendarYear, SpecialDay
    from apps.org.services.calendar import add_working_days

    _, owner, _, _ = team
    _calendar([0, 1, 2, 3, 4])
    CalendarYear.objects.create(year=2027, loaded_by=owner, file_name="synthetic")
    for day, kind in [(date(2027, 1, 1), "holiday"), (date(2027, 1, 2), "workday"),
                      (date(2027, 1, 4), "short"), (date(2027, 1, 5), "day_off")]:
        SpecialDay.objects.create(date=day, kind=kind, origin="manual", changed_by=owner)
    assert add_working_days(date(2026, 12, 31), 1) == date(2027, 1, 2)
    assert add_working_days(date(2026, 12, 31), 2) == date(2027, 1, 4)
    assert add_working_days(date(2026, 12, 31), 3) == date(2027, 1, 6)
    assert add_working_days(date(2027, 1, 8), 1) == date(2027, 1, 11)


def test_deadline_365_on_five_day_week():
    from apps.org.services.calendar import add_working_days
    _calendar([0, 1, 2, 3, 4])
    assert add_working_days(date(2026, 12, 7), 365) == date(2028, 5, 1)


def test_deadline_rare_one_day_week():
    from apps.org.services.calendar import add_working_days
    _calendar([0])
    assert add_working_days(date(2026, 12, 7), 365) == date(2026, 12, 7) + timedelta(weeks=365)


def test_deadline_search_cap_raises_error(team):
    from apps.org.services.calendar import add_working_days
    from apps.tasks.services.errors import TasksError
    _calendar([])
    assert add_working_days(date(2026, 12, 7), 1) is None
    with pytest.raises(TasksError) as raised:
        create(team)
    assert raised.value.code == "flow_deadline_unreachable"
    assert not team[0].tasks.exists()
    team[3].refresh_from_db()
    assert team[3].last_assignee_id is None


def test_deadline_unloaded_year(team):
    from apps.org.models import SpecialDay
    from apps.org.services.calendar import add_working_days
    _calendar([0, 1, 2, 3, 4])
    SpecialDay.objects.create(date=date(2027, 1, 1), kind="holiday", origin="manual", changed_by=team[1])
    assert add_working_days(date(2026, 12, 31), 1) == date(2027, 1, 1)


def test_explicit_deadline_preserved(team):
    from apps.core.widgets import moscow_today
    _calendar([])
    deadline = moscow_today() + timedelta(days=8)
    assert create(team, deadline=deadline).deadline == deadline


def test_deadline_query_count_constant():
    from apps.org.services.calendar import add_working_days
    _calendar([0, 1, 2, 3, 4])
    counts = []
    for count in (1, 365):
        with CaptureQueriesContext(connection) as queries:
            assert add_working_days(date(2026, 12, 7), count) is not None
        counts.append(len(queries))
    # Один запрос настроек и один пакет особых дней вместе с признаком загрузки.
    assert counts[0] == counts[1] and counts[0] <= 2


def test_assignment_query_count_constant(team):
    from apps.groups.models import GroupMember
    from apps.groups.services import flow
    counts = []
    for size in (0, 20):
        for i in range(size):
            user = support_tasks.staff_user(full_name=f"Участник {i}")
            GroupMember.objects.create(group=team[0], user=user)
        with CaptureQueriesContext(connection) as queries:
            with transaction.atomic():
                assert flow.assign_for_task(team[0], team[1]) is not None
        counts.append(len(queries))
    assert counts[0] == counts[1]


def test_calendar_limit_inclusive_and_zero():
    from apps.org.services.calendar import add_working_days
    _calendar([0])
    start = date(2026, 12, 7)
    assert add_working_days(start, 0) == start
    assert add_working_days(start, 1, limit=6) is None
    assert add_working_days(start, 1, limit=7) == start + timedelta(days=7)


def test_disabled_flow_does_not_assign(team):
    from apps.groups.services import flow
    team[3].enabled = False
    team[3].save()
    assert flow.assign_for_task(team[0], team[1]) is None
    assert create(team).assignee_id == team[1].pk
