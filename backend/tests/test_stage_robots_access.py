"""Доступ к роботам стадии (PLAN-039, T-39012; SPEC-039, FR-1256)."""
import pytest

from tests import support
from tests.support_stage_robots import make_robot, make_robot_action, make_robot_run

pytestmark = pytest.mark.django_db


def test_admin_sees_all_robots_and_author_sees_own():
    from apps.automation.models import StageRobot
    from apps.automation.services import access

    admin = support.make_admin()
    author = support.make_with_permissions("tasks.use")
    own = make_robot(author, scope=StageRobot.Scope.TASK_AUTHOR)
    alien = make_robot(support.make_with_permissions("tasks.use"), scope=StageRobot.Scope.TASK_AUTHOR)
    global_robot = make_robot(admin, scope=StageRobot.Scope.GLOBAL)
    assert set(access.visible_robots(admin)) == {own, alien, global_robot}
    assert set(access.visible_robots(author)) == {own}
    assert access.can_manage_robot(author, own) is True
    assert access.can_manage_robot(author, alien) is False
    assert access.can_manage_robot(author, global_robot) is False


def test_robots_pages_are_closed_without_rights():
    client = support.logged_in(support.make_employee())
    assert client.get("/automation/robots/").status_code == 403
    assert client.get("/automation/robots/new/").status_code == 403
    assert client.get("/automation/robots/runs/").status_code == 403


def test_robots_page_renders_tabs_and_list():
    admin = support.make_admin()
    robot = make_robot(admin, name="Вход в Ждёт")
    client = support.logged_in(admin)
    page = client.get("/automation/robots/")
    assert page.status_code == 200
    body = page.content.decode()
    assert "Роботы стадий" in body
    assert "Вход в Ждёт" in body
    assert "/automation/robots/new/" in body
    assert "/automation/" in body


def test_robot_new_form_creates_disabled_robot():
    from apps.automation.models import StageRobot

    admin = support.make_admin()
    client = support.logged_in(admin)
    data = {
        "name": "Вход в работу", "scope": "global", "stage": "in_progress", "priority": "100",
        "actions-TOTAL_FORMS": "1", "actions-INITIAL_FORMS": "0",
        "actions-MIN_NUM_FORMS": "0", "actions-MAX_NUM_FORMS": "20",
        "actions-0-order": "1", "actions-0-kind": "comment",
        "actions-0-params_text": '{"text": "вошла в работу"}', "actions-0-delay_seconds": "0",
    }
    response = client.post("/automation/robots/new/", data)
    assert response.status_code == 302
    robot = StageRobot.objects.get(name="Вход в работу")
    assert robot.enabled is False
    assert robot.author_id == admin.pk


def test_robot_form_rejects_more_than_twenty_actions():
    admin = support.make_admin()
    client = support.logged_in(admin)
    data = {"name": "Много", "scope": "global", "stage": "waiting", "priority": "100",
            "actions-TOTAL_FORMS": "21", "actions-INITIAL_FORMS": "0",
            "actions-MIN_NUM_FORMS": "0", "actions-MAX_NUM_FORMS": "20"}
    for index in range(21):
        data[f"actions-{index}-order"] = str(index + 1)
        data[f"actions-{index}-kind"] = "comment"
        data[f"actions-{index}-params_text"] = '{"text": "шаг"}'
        data[f"actions-{index}-delay_seconds"] = "0"
    response = client.post("/automation/robots/new/", data)
    assert response.status_code == 200
    assert "20" in response.content.decode()


def test_robot_form_rejects_queue_scope():
    from apps.automation.models import StageRobot

    admin = support.make_admin()
    client = support.logged_in(admin)
    data = {"name": "Очередь", "scope": "queue", "stage": "waiting", "priority": "100",
            "actions-TOTAL_FORMS": "0", "actions-INITIAL_FORMS": "0",
            "actions-MIN_NUM_FORMS": "0", "actions-MAX_NUM_FORMS": "20"}
    response = client.post("/automation/robots/new/", data)
    assert response.status_code == 200
    assert StageRobot.objects.filter(name="Очередь").exists() is False


def test_dismissal_disables_robot_and_cancels_pending(django_capture_on_commit_callbacks):
    from apps.automation.models import StageRobotActionRun
    from apps.org.services import people

    admin = support.make_admin()
    author = support.make_with_permissions("tasks.use")
    robot = make_robot(author, enabled=True)
    action = make_robot_action(robot, 1, "comment", {"text": "позже"}, delay_seconds=3600)
    run = make_robot_run(robot)
    StageRobotActionRun.objects.create(run=run, action=action, order=1, kind="comment",
                                       status="pending", due_at=run.created_at)
    with django_capture_on_commit_callbacks(execute=True):
        people.dismiss(author, actor=admin)
    from apps.core.models import AuditEvent

    event = AuditEvent.objects.filter(action="automation.stage_robot_disabled",
                                      object_id=str(robot.pk)).latest("pk")
    assert event.actor_id is None
    robot.refresh_from_db()
    assert robot.enabled is False
    assert StageRobotActionRun.objects.get(run=run).status == "skipped"

def _robot_form_data(scope="task_author"):
    return {"name": "Мой робот", "scope": scope, "stage": "waiting", "priority": "100",
            "actions-TOTAL_FORMS": "1", "actions-INITIAL_FORMS": "0",
            "actions-MIN_NUM_FORMS": "0", "actions-MAX_NUM_FORMS": "20",
            "actions-0-order": "1", "actions-0-kind": "comment",
            "actions-0-params_text": '{"text": "шаг"}', "actions-0-delay_seconds": "0"}


def test_author_cannot_escalate_own_robot_scope_to_global():
    """FR-1256: edit не даёт поднять область робота в обход automation.manage."""
    from apps.automation.models import StageRobot

    author = support.make_with_permissions("tasks.use")
    robot = make_robot(author, scope=StageRobot.Scope.TASK_AUTHOR)
    make_robot_action(robot, 1, "comment", {"text": "шаг"})
    client = support.logged_in(author)
    data = _robot_form_data("global")
    data["name"] = robot.name
    response = client.post(f"/automation/robots/{robot.pk}/edit/", data)
    assert response.status_code == 200
    robot.refresh_from_db()
    assert robot.scope == "task_author"


def test_author_cannot_escalate_own_rule_scope_to_global():
    """Та же эскалация в rule_edit из 013 закрыта вместе с роботами."""
    from apps.automation.models import Rule
    from tests.support_automation import make_rule

    author = support.make_with_permissions("tasks.use")
    rule = make_rule(author, subject_type="task", scope="task_author", trigger="task_status_changed")
    client = support.logged_in(author)
    data = {"name": rule.name, "subject_type": "task", "scope": "global", "queue": "",
            "trigger": "task_status_changed", "priority": "100",
            "actions-TOTAL_FORMS": "0", "actions-INITIAL_FORMS": "0",
            "actions-MIN_NUM_FORMS": "0", "actions-MAX_NUM_FORMS": "20"}
    response = client.post(f"/automation/{rule.pk}/edit/", data)
    assert response.status_code == 200
    rule.refresh_from_db()
    assert rule.scope == "task_author"


def test_foreign_robot_edit_and_toggle_are_denied():
    from apps.automation.models import StageRobot

    author = support.make_with_permissions("tasks.use")
    robot = make_robot(author, scope=StageRobot.Scope.TASK_AUTHOR)
    make_robot_action(robot, 1, "comment", {"text": "шаг"})
    stranger = support.make_with_permissions("tasks.use")
    client = support.logged_in(stranger)
    assert client.get(f"/automation/robots/{robot.pk}/edit/").status_code == 403
    assert client.post(f"/automation/robots/{robot.pk}/toggle/").status_code == 403


def test_toggle_writes_audit_event():
    from apps.core.models import AuditEvent

    admin = support.make_admin()
    robot = make_robot(admin, enabled=True)
    response = support.logged_in(admin).post(f"/automation/robots/{robot.pk}/toggle/")
    assert response.status_code == 302
    assert AuditEvent.objects.filter(action="automation.stage_robot_disabled",
                                     object_id=str(robot.pk)).exists()
    support.logged_in(admin).post(f"/automation/robots/{robot.pk}/toggle/")
    assert AuditEvent.objects.filter(action="automation.stage_robot_enabled",
                                     object_id=str(robot.pk)).exists()


def test_robot_without_actions_is_rejected():
    from apps.automation.models import StageRobot

    admin = support.make_admin()
    client = support.logged_in(admin)
    data = {"name": "Пустой", "scope": "global", "stage": "waiting", "priority": "100",
            "actions-TOTAL_FORMS": "0", "actions-INITIAL_FORMS": "0",
            "actions-MIN_NUM_FORMS": "0", "actions-MAX_NUM_FORMS": "20"}
    response = client.post("/automation/robots/new/", data)
    assert response.status_code == 200
    assert "хотя бы одно действие" in response.content.decode()
    assert StageRobot.objects.filter(name="Пустой").exists() is False
