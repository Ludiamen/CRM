"""SPEC-022, этап 4: HTTP, права, журнал и серверная разметка потока."""
import json

import pytest
from django.test import Client

from tests import support, support_tasks

pytestmark = pytest.mark.django_db


@pytest.fixture
def team():
    from apps.groups.models import GroupMember
    from apps.groups.services import groups

    owner, moderator, member = [
        support_tasks.staff_user(full_name=name) for name in ("Владелец", "Модератор", "Участник")]
    group = groups.create(owner, title="Поток команды")
    GroupMember.objects.create(group=group, user=moderator, role="moderator")
    GroupMember.objects.create(group=group, user=member)
    return group, owner, moderator, member


def _url(group):
    return f"/groups/{group.pk}/flow/"


def _save(client, group, **extra):
    data = {"action": "save", "mode": "queue", "workdays": "3", "updated_at": ""}
    data.update(extra)
    return client.post(_url(group), data)


def _row(group):
    from apps.groups.models import TaskFlow
    return TaskFlow.objects.get(group=group)


def _events():
    from apps.core.models import AuditEvent
    return AuditEvent.objects.filter(action__startswith="tasks.flow_").order_by("pk")


def _body(client, group):
    response = client.get(f"/groups/{group.pk}/")
    assert response.status_code == 200
    return response.content.decode()


def test_owner_and_moderator_save_flow(team):
    group, owner, moderator, member = team
    for actor in (owner, moderator):
        response = _save(support.logged_in(actor), group,
                         updated_at=_row(group).updated_at.isoformat() if _events().exists() else "",
                         mode="manual", distributor=member.pk)
        assert response.status_code == 302
        assert _row(group).manual_distributor_id == member.pk
    assert support.logged_in(owner).get(_url(group)).status_code == 405
    for field, value in (("workdays", "0"), ("workdays", "366"), ("mode", "invalid"),
                         ("distributor", "invalid")):
        response = _save(support.logged_in(owner), group, **{field: value},
                         updated_at=_row(group).updated_at.isoformat())
        assert f'data-error="{field}"' in response.content.decode()
    assert _row(group).mode == "manual"


def test_member_read_only(team):
    group, owner, _, member = team
    _save(support.logged_in(owner), group)
    body = _body(support.logged_in(member), group)
    assert "data-group-flow" in body and "data-flow-form" not in body
    response = _save(support.logged_in(member), group, workdays="9")
    assert 'data-code="flow_forbidden"' in response.content.decode()
    assert _row(group).workdays == 3


def test_outsider_closed_group_hidden(team):
    group, owner, _, _ = team
    group.privacy = "closed"
    group.save(update_fields=["privacy"])
    _save(support.logged_in(owner), group)
    outsider = support.logged_in(support_tasks.staff_user())
    body = _body(outsider, group)
    assert "data-group-flow" not in body and "Участник" not in body
    assert _save(outsider, group).status_code == 404


def test_archived_group_read_only(team):
    from apps.groups.services import groups
    group, owner, moderator, _ = team
    _save(support.logged_in(owner), group)
    groups.archive(owner, group)
    body = _body(support.logged_in(owner), group)
    assert "data-group-flow" in body and "data-flow-form" not in body
    for actor in (owner, moderator):
        assert 'data-code="group_archived"' in _save(
            support.logged_in(actor), group).content.decode()
    assert _row(group).enabled


def test_csrf_and_stale_form_change_nothing(team):
    from apps.groups.services import flow
    from apps.groups.services.groups import GroupError
    group, owner, _, _ = team
    client = support.logged_in(owner)
    secure = Client(enforce_csrf_checks=True)
    secure.cookies = client.cookies
    assert _save(secure, group).status_code == 403
    assert not _events().exists()
    _save(client, group)
    old = _row(group).updated_at.isoformat()
    assert _save(client, group, updated_at=old, workdays="4").status_code == 302
    count = _events().count()
    for stamp in ("", old, "invalid"):
        response = _save(client, group, updated_at=stamp, workdays="9")
        assert 'data-code="flow_stale"' in response.content.decode()
        disabled = client.post(_url(group), {"action": "disable", "updated_at": stamp})
        assert 'data-code="flow_stale"' in disabled.content.decode()
    with pytest.raises(GroupError, match="устарел"):
        flow.save(owner, group, mode="queue", workdays=9, expected_updated_at=old)
    assert _row(group).workdays == 4 and _row(group).enabled
    assert _events().count() == count


def test_repeat_save_no_duplicate_audit(team):
    group, owner, _, _ = team
    client = support.logged_in(owner)
    _save(client, group)
    row = _row(group)
    assert _save(client, group, updated_at=row.updated_at.isoformat()).status_code == 302
    assert _events().count() == 1
    assert _row(group).updated_at == row.updated_at
    for _ in range(2):
        assert client.post(_url(group), {"action": "disable",
                           "updated_at": _row(group).updated_at.isoformat()}).status_code == 302
    assert _events().count() == 2


def test_flow_audit_records_actions_without_task_text(team):
    from apps.groups.models import GroupMember
    from apps.tasks.services import tasks
    from apps.core.models import AuditEvent
    group, owner, _, _ = team
    client = support.logged_in(owner)
    _save(client, group)
    task = tasks.create(owner, title="Нельзя в журнал потока", description="Приватный текст",
                        assignee=owner, group=group, suppress_notification=True)
    _save(client, group, updated_at=_row(group).updated_at.isoformat(), workdays="4")
    GroupMember.objects.filter(group=group).exclude(user=owner).delete()
    fallback = tasks.create(owner, title="Резервная задача", assignee=owner, group=group,
                            suppress_notification=True)
    client.post(_url(group), {"action": "disable", "updated_at": _row(group).updated_at.isoformat()})
    assert set(_events().values_list("action", flat=True)) == {
        "tasks.flow_enabled", "tasks.flow_updated", "tasks.flow_disabled", "tasks.flow_distributed"}
    distributed = list(_events().filter(action="tasks.flow_distributed"))
    assert [event.after["fallback"] for event in distributed] == [False, True]
    assert [event.after["assignee"] for event in distributed] == [task.assignee_id, owner.pk]
    assert all(event.after["mode"] == "queue" for event in distributed)
    text = json.dumps(list(_events().values("before", "after")), ensure_ascii=False)
    assert task.title not in text and task.description not in text and fallback.title not in text
    assert AuditEvent.objects.filter(action="tasks.created", object_id=str(task.pk)).count() == 1


@pytest.mark.parametrize("enabled", [True, False])
def test_archive_keeps_enabled_and_restore_returns_state(team, enabled):
    from apps.groups.services import flow, groups
    group, owner, _, _ = team
    flow.save(owner, group, mode="queue", workdays=3, enabled=enabled)
    groups.archive(owner, group)
    assert _row(group).enabled == enabled
    groups.restore(owner, group)
    assert _row(group).enabled == enabled
    assert ("Включён" if enabled else "Выключен") in _body(support.logged_in(owner), group)


def test_group_card_query_count_constant(team):
    from apps.groups.models import GroupMember
    from apps.tasks.models import Task
    group, owner, _, _ = team
    client = support.logged_in(owner)
    _save(client, group)
    _body(client, group)
    small = support_tasks.capture_sql(lambda: _body(client, group))
    for index in range(8):
        user = support_tasks.staff_user(full_name=f"Добавленный {index}")
        GroupMember.objects.create(group=group, user=user)
        Task.objects.create(group=group, title="Наполнение", author=owner, assignee=user)
    large = support_tasks.capture_sql(lambda: _body(client, group))
    assert len(large) == len(small)


def test_group_list_query_count_constant(team):
    from apps.groups.services import groups, flow
    group, owner, _, _ = team
    client = support.logged_in(owner)
    client.get("/groups/")
    small = support_tasks.capture_sql(lambda: client.get("/groups/"))
    for index in range(8):
        other = groups.create(owner, title=f"Группа {index}")
        flow.save(owner, other, mode="queue", workdays=3)
    large = support_tasks.capture_sql(lambda: client.get("/groups/"))
    assert len(large) == len(small)


def test_flow_section_renders_for_roles(team):
    group, owner, moderator, member = team
    _save(support.logged_in(owner), group)
    for actor in (owner, moderator, member):
        body = _body(support.logged_in(actor), group)
        assert "Поток" in body and "По очереди" in body and "Следующий" in body
        assert "Последний назначенный" in body and "Участник" in body
        assert ("data-flow-form" in body) == (actor != member)
    _save(support.logged_in(owner), group, mode="manual", distributor=member.pk,
          updated_at=_row(group).updated_at.isoformat())
    assert "Распределитель" in _body(support.logged_in(member), group)


def test_360_flow_section(team):
    group, owner, _, _ = team
    body = _body(support.logged_in(owner), group)
    assert 'class="group-flow' in body and "data-flow-form" in body
    assert "<style" not in body
    css = support.repo_file("backend/static/groups/groups.css").read_text()
    assert ".group-flow" in css and "min-width: 0" in css and "max-width: 100%" in css


def test_task_form_flow_hint(team):
    group, owner, _, _ = team
    client = support.logged_in(owner)
    _save(client, group)
    body = client.get("/tasks/new/", {"group": group.pk}).content.decode()
    assert "Исполнителя назначит поток" in body and "data-flow-hint" in body
    assert 'hx-target="#task-assignee"' in body and "data-datefield-input" in body
    fragment = client.get("/tasks/new/", {"group": group.pk},
                          HTTP_HX_REQUEST="true", HTTP_HX_TARGET="task-assignee").content.decode()
    assert "Исполнителя назначит поток" in fragment and "<form" not in fragment
    ordinary = client.get("/tasks/new/").content.decode()
    assert 'name="assignee"' in ordinary and "data-flow-hint" not in ordinary
    invalid = client.post("/tasks/new/", {"title": "", "group": group.pk}).content.decode()
    assert "data-flow-hint" in invalid and 'data-error="title"' in invalid


def test_existing_task_assignee_change_keeps_queue(team):
    from apps.tasks.services import tasks
    group, owner, _, _ = team
    client = support.logged_in(owner)
    _save(client, group)
    task = tasks.create(owner, title="Смена вручную", assignee=owner, group=group,
                        suppress_notification=True)
    cursor = _row(group).last_assignee_id
    body = client.get(f"/tasks/{task.pk}/").content.decode()
    assert 'name="assignee"' in body and "data-flow-hint" not in body
    # Самому себе можно назначить вручную по SPEC-009, без оргподчинённости.
    response = client.post(f"/tasks/{task.pk}/", {"assignee": owner.pk})
    assert response.status_code == 302
    task.refresh_from_db()
    assert task.assignee_id == owner.pk
    assert _row(group).last_assignee_id == cursor
