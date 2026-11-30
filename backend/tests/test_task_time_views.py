"""Срез 019: интерфейс учёта времени (T-19013, FR-960…FR-968)."""
from datetime import timedelta
import uuid

import pytest
from django.test import Client

from apps.tasks.services import tasks as task_service
from apps.tasks.services import time_entries as te
from apps.core.widgets import moscow_today
from tests import support
from tests.support_tasks import add_member, make_task, staff_user

pytestmark = pytest.mark.django_db
TODAY = moscow_today()


def _client(user, *, fragment=True, csrf=False):
    logged = support.logged_in(user)
    client = Client(enforce_csrf_checks=True) if csrf else logged
    if csrf:
        client.cookies = logged.cookies
    return client, ({"HTTP_HX_REQUEST": "true"} if fragment else {})


def _manual(actor, task, minutes=30, note="", day=TODAY):
    return te.add_manual(actor, task.pk, work_date=day, minutes=minutes, note=note)


def _card(user, task, **extra):
    client, headers = _client(user)
    return client.get(f"/tasks/{task.pk}/", **headers, **extra)


def test_foreign_and_hidden_entry_404():
    owner = staff_user()
    stranger = staff_user()
    witness = staff_user()
    task = make_task(author=owner, assignee=owner)
    add_member(task, witness, role="observer")
    entry = _manual(owner, task)
    client, headers = _client(stranger)
    response = client.post(f"/tasks/time/{entry.pk}/", {"minutes": 60}, **headers)
    assert response.status_code == 404
    client, headers = _client(witness)
    response = client.post(f"/tasks/time/{entry.pk}/", {"minutes": 60}, **headers)
    assert response.status_code == 404
    response = client.post(f"/tasks/time/{entry.pk}/delete/", {}, **headers)
    assert response.status_code == 404
    entry.refresh_from_db()
    assert entry.minutes == 30

    te.set_tracking(owner, task, enabled=False)
    client, headers = _client(owner)
    response = client.post(f"/tasks/time/{entry.pk}/", {"minutes": 60}, **headers)
    assert response.status_code == 404
    assert _card(owner, task).status_code == 200


@pytest.mark.parametrize("value", ["", "abc", None])
def test_start_requires_version(value):
    owner = staff_user()
    task = make_task(author=owner, assignee=owner)
    client, headers = _client(owner)
    payload = {"expected_token": ""}
    if value is not None:
        payload["expected_version"] = value
    response = client.post(f"/tasks/{task.pk}/time/start/", payload, **headers)
    assert response.status_code == 409
    assert not support.model("tasks.TimeEntry").objects.filter(task=task).exists()
    assert not support.model("core.AuditEvent").objects.filter(action="tasks.time_started").exists()


def test_plan_requires_number():
    owner = staff_user()
    task = make_task(author=owner, assignee=owner)
    client, headers = _client(owner)
    response = client.post(f"/tasks/{task.pk}/time/plan/", {"minutes": "abc"}, **headers)
    assert response.status_code == 200 and "time_plan_range" in response.content.decode()
    task.refresh_from_db()
    assert task.planned_minutes is None


def test_manual_form_accepts_widget_date_and_rejects_bad_one():
    owner = staff_user()
    task = make_task(author=owner, assignee=owner)
    client, headers = _client(owner)
    response = client.post(f"/tasks/{task.pk}/time/manual/",
                           {"work_date": TODAY.strftime("%d.%m.%Y"), "minutes": "20"}, **headers)
    assert response.status_code == 200
    assert support.model("tasks.TimeEntry").objects.filter(task=task, minutes=20).exists()
    bad = client.post(f"/tasks/{task.pk}/time/manual/",
                      {"work_date": "30.02.2026", "minutes": "20"}, **headers)
    assert bad.status_code == 200 and "time_date_invalid" in bad.content.decode()
    assert support.model("tasks.TimeEntry").objects.filter(task=task).count() == 1
    bad_minutes = client.post(f"/tasks/{task.pk}/time/manual/",
                              {"work_date": TODAY.isoformat(), "minutes": "abc"}, **headers)
    assert bad_minutes.status_code == 200 and "time_minutes_range" in bad_minutes.content.decode()
    assert support.model("tasks.TimeEntry").objects.filter(task=task).count() == 1


def test_fragment_reflects_updated_task():
    owner = staff_user()
    task = make_task(author=owner, assignee=owner)
    client, headers = _client(owner)
    response = client.post(f"/tasks/{task.pk}/time/plan/", {"minutes": 120}, **headers)
    html = response.content.decode()
    assert 'value="120"' in html
    response = client.post(f"/tasks/{task.pk}/time/tracking/", {"enabled": "0"}, **headers)
    html = response.content.decode()
    assert "data-time-hidden" in html and 'form[data-form="time-start"]' not in html
    response = client.post(f"/tasks/{task.pk}/time/tracking/", {"enabled": "1"}, **headers)
    assert "data-time-summary" in response.content.decode()


def test_entry_rows_show_author_and_edit_only_owner():
    owner = staff_user()
    member = staff_user()
    task = make_task(author=owner, assignee=owner)
    add_member(task, member, role="coexecutor")
    _manual(owner, task, minutes=15)
    member_entry = _manual(member, task, minutes=25)
    html = _card(owner, task).content.decode()
    assert f"data-time-author>{owner.full_name}" in html
    assert member.full_name in html
    assert html.count('data-form="time-edit"') == 1
    assert f'data-time-readonly-minutes="{member_entry.minutes}"' in html
    member_html = _card(member, task).content.decode()
    assert member_html.count('data-form="time-edit"') == 1
    assert member_html.count('data-form="time-delete"') == 1


def test_stale_token_and_version_conflict_409():
    owner = staff_user()
    task = make_task(author=owner, assignee=owner)
    entry = te.start_timer(owner, task.pk, expected_version=0, expected_token=None)
    client, headers = _client(owner)
    bad_token = client.post(f"/tasks/{task.pk}/time/stop/", {"token": str(uuid.uuid4()), "version": 1}, **headers)
    assert bad_token.status_code == 409
    bad_version = client.post(f"/tasks/{task.pk}/time/start/",
                              {"expected_version": 99, "expected_token": ""}, **headers)
    assert bad_version.status_code == 409
    entry.refresh_from_db()
    assert entry.ended_at is None


def test_edit_and_delete_forms_window():
    owner = staff_user()
    task = make_task(author=owner, assignee=owner)
    fresh = _manual(owner, task, minutes=40)
    old = _manual(owner, task, minutes=25, day=TODAY - timedelta(days=8))
    html = _card(owner, task).content.decode()
    assert f'data-time-entry="{fresh.pk}"' in html
    assert 'data-form="time-edit"' in html and 'data-form="time-delete"' in html
    client, headers = _client(owner)
    response = client.post(f"/tasks/time/{old.pk}/", {"minutes": 90}, **headers)
    assert response.status_code == 200 and "time_window_closed" in response.content.decode()
    old.refresh_from_db()
    assert old.minutes == 25
    response = client.post(f"/tasks/time/{old.pk}/delete/", {}, **headers)
    assert response.status_code == 200
    assert support.model("tasks.TimeEntry").objects.filter(pk=old.pk).exists()


def test_plan_toggle_only_editors():
    author = staff_user()
    assignee = staff_user()
    task = make_task(author=author, assignee=assignee)
    client, headers = _client(assignee)
    response = client.post(f"/tasks/{task.pk}/time/plan/", {"minutes": 120}, **headers)
    assert response.status_code == 200 and "edit_forbidden" in response.content.decode()
    task.refresh_from_db()
    assert task.planned_minutes is None

    client, headers = _client(author)
    response = client.post(f"/tasks/{task.pk}/time/plan/", {"minutes": 120}, **headers)
    assert response.status_code == 200
    task.refresh_from_db()
    assert task.planned_minutes == 120
    response = client.post(f"/tasks/{task.pk}/time/tracking/", {"enabled": "0"}, **headers)
    assert response.status_code == 200
    task.refresh_from_db()
    assert task.tracking_enabled is False


def test_list_overrun_marker():
    owner = staff_user()
    task = make_task(author=owner, assignee=owner)
    te.set_plan(owner, task, minutes=10)
    _manual(owner, task, minutes=30)
    client, headers = _client(owner)
    html = client.get("/tasks/list/", **headers).content.decode()
    assert "data-time-overrun" in html
    assert f'data-task-id="{task.pk}"' in html


def test_note_escaped():
    owner = staff_user()
    task = make_task(author=owner, assignee=owner)
    _manual(owner, task, note="<script>alert(1)</script>")
    html = _card(owner, task).content.decode()
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "<script>alert(1)</script>" not in html


def test_note_absent_from_audit_feed_bus_and_csv():
    from apps.core.services import audit

    owner = staff_user()
    task = make_task(author=owner, assignee=owner)
    hidden_text = "закрытая заметка 42"
    _manual(owner, task, note=hidden_text)
    payloads = [str(event.before) + str(event.after) + str(getattr(event, "meta", ""))
                for event in audit.AuditEvent.objects.filter(object_type="tasks.time_entry")]
    assert payloads and all(hidden_text not in payload for payload in payloads)
    assert hidden_text not in str(task_service.feed(task))


def test_audit_view_without_task_access_shows_metadata_only():
    owner = staff_user()
    auditor = support.make_with_permissions("audit.view", "tasks.use")
    task = make_task(author=owner, assignee=owner)
    hidden_text = "заметка для аудита"
    _manual(owner, task, minutes=35, note=hidden_text)
    client, headers = _client(auditor)
    page = client.get("/audit/?object_type=tasks.time_entry", **headers).content.decode()
    assert "35" in page
    assert hidden_text not in page
    csv = client.get("/audit/export.csv?object_type=tasks.time_entry", **headers).content.decode()
    assert hidden_text not in csv


def test_without_audit_view_no_journal_or_csv():
    owner = staff_user()
    task = make_task(author=owner, assignee=owner)
    _manual(owner, task)
    client, headers = _client(owner)
    assert client.get("/audit/", **headers).status_code in (302, 403)
    assert client.get("/audit/export.csv", **headers).status_code in (302, 403)


def test_post_csrf_and_refusal_changes_nothing():
    owner = staff_user()
    task = make_task(author=owner, assignee=owner)
    client, headers = _client(owner, csrf=True)
    response = client.post(f"/tasks/{task.pk}/time/start/",
                           {"expected_version": 0, "expected_token": ""}, **headers)
    assert response.status_code == 403
    assert not support.model("tasks.TimeEntry").objects.filter(task=task).exists()

    client, headers = _client(owner)
    response = client.post(f"/tasks/{task.pk}/time/plan/", {"minutes": 99999}, **headers)
    assert response.status_code == 200 and "time_plan_range" in response.content.decode()
    task.refresh_from_db()
    assert task.planned_minutes is None


def test_plain_post_redirects_and_stop_uses_fresh_version():
    owner = staff_user()
    task = make_task(author=owner, assignee=owner)
    client, headers = _client(owner, fragment=False)
    response = client.post(f"/tasks/{task.pk}/time/start/",
                           {"expected_version": 0, "expected_token": ""}, follow=True)
    assert response.status_code == 200
    html = response.content.decode()
    entry = support.model("tasks.TimeEntry").objects.get(task=task, ended_at__isnull=True)
    assert f'name="token" value="{entry.token}"' in html
    slot = support.model("tasks.TimerSlot").objects.get(user=owner)
    page = client.post(f"/tasks/{task.pk}/time/stop/",
                       {"token": str(entry.token), "version": slot.version}, follow=True)
    assert page.status_code == 200
    assert not support.model("tasks.TimeEntry").objects.filter(
        task=task, ended_at__isnull=True).exists()
    assert not support.model("tasks.TimeEntry").objects.filter(
        pk=entry.pk, ended_at__isnull=True).exists()
