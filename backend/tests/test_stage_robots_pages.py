"""Страницы роботов стадии: вкладки, меню, 360 px (PLAN-039, T-39015)."""
import pytest

from tests import support
from tests.support_stage_robots import make_robot

pytestmark = pytest.mark.django_db


def test_menu_has_one_automation_item():
    from apps.automation import menu

    items = menu.menu_items()
    assert len(items) == 1
    assert items[0]["order"] == 66
    assert items[0]["url"] == "/automation/"


def test_rules_page_links_to_robots_and_back():
    admin = support.make_admin()
    client = support.logged_in(admin)
    rules = client.get("/automation/").content.decode()
    assert 'href="/automation/robots/"' in rules
    assert "Роботы стадий" in rules
    robots = client.get("/automation/robots/").content.decode()
    assert 'href="/automation/"' in robots
    assert "Правила" in robots


def test_robot_journal_renders_actions():
    from apps.automation.models import StageRobotActionRun

    admin = support.make_admin()
    robot = make_robot(admin, name="Журнал робота")
    run = robot.runs.create(subject_type="task", subject_id=1, event="task_status_changed",
                            event_id="task-status:1", status="done")
    StageRobotActionRun.objects.create(run=run, order=1, kind="comment", status="done")
    page = support.logged_in(admin).get("/automation/robots/runs/")
    assert page.status_code == 200
    body = page.content.decode()
    assert "Журнал роботов стадий" in body
    assert "Журнал робота" in body


def test_robot_form_has_no_horizontal_page_scroll_markup():
    admin = support.make_admin()
    page = support.logged_in(admin).get("/automation/robots/new/").content.decode()
    assert "table-responsive" not in page
    assert "automation-form" in page

def test_robot_creation_is_audited():
    from apps.core.models import AuditEvent

    admin = support.make_admin()
    client = support.logged_in(admin)
    data = {"name": "Аудит", "scope": "global", "stage": "waiting", "priority": "100",
            "actions-TOTAL_FORMS": "1", "actions-INITIAL_FORMS": "0",
            "actions-MIN_NUM_FORMS": "0", "actions-MAX_NUM_FORMS": "20",
            "actions-0-order": "1", "actions-0-kind": "comment",
            "actions-0-params_text": '{"text": "шаг"}', "actions-0-delay_seconds": "0"}
    assert client.post("/automation/robots/new/", data).status_code == 302
    event = AuditEvent.objects.filter(action="automation.stage_robot_created").latest("pk")
    assert event.object_type == "automation.stage_robot"
