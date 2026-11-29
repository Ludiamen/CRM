import pytest
from django.urls import reverse

from apps.tasks.services import tasks
from tests import support
from tests.support_tasks import add_member, make_task, staff_user

pytestmark = pytest.mark.django_db


def test_hidden_links_absent_from_html():
    parent = make_task(title="Скрытый родитель")
    child = make_task(title="Скрытая подзадача", parent=parent)

    parent_page = support.logged_in(parent.author).get(f"/tasks/{parent.pk}/")
    child_page = support.logged_in(child.author).get(f"/tasks/{child.pk}/")

    assert parent_page.status_code == child_page.status_code == 200
    assert "Скрытая подзадача" not in parent_page.content.decode()
    assert f'href="/tasks/{child.pk}/"' not in parent_page.content.decode()
    assert "Скрытый родитель" not in child_page.content.decode()
    assert f'href="/tasks/{parent.pk}/"' not in child_page.content.decode()


def test_relation_audit_not_in_either_card():
    parent = make_task()
    child = tasks.create_subtask(parent.author, parent.pk, title="Подзадача", assignee=parent.author)
    client = support.logged_in(parent.author)

    for task in (parent, child):
        page = client.get(f"/tasks/{task.pk}/")
        assert page.status_code == 200
        html = page.content.decode()
        assert "tasks.subtask_linked" not in html
        assert "Подзадача связана с родительской задачей" not in html


def test_direct_post_cannot_bypass_rights():
    task = make_task()
    observer = staff_user()
    add_member(task, observer, role="observer")
    client = support.logged_in(observer)
    checks = reverse("tasks:checklists", args=[task.pk])
    child = reverse("tasks:subtask_new", args=[task.pk])

    assert client.post(checks, {"operation": "create_checklist", "title": "Список"}).status_code == 403
    assert client.post(child, {"title": "Подзадача", "assignee": observer.pk}).status_code == 403
    assert not task.checklists.exists()
    assert not task.subtasks.exists()


def test_plain_and_htmx_card():
    task = make_task()
    client = support.logged_in(task.author)
    url = reverse("tasks:card", args=[task.pk])
    checks = reverse("tasks:checklists", args=[task.pk])

    result = client.post(checks, {"operation": "create_checklist", "title": "Целевой список"})
    assert result.status_code == 302
    assert result.url == url
    assert "Целевой список" in client.get(url).content.decode()

    result = client.post(checks, {"operation": "create_checklist", "title": "Второй список"},
                         HTTP_HX_REQUEST="true")
    assert result.status_code == 200
    assert 'data-task-checklists' in result.content.decode()
    assert "Второй список" in result.content.decode()
    assert "<html" not in result.content.decode()

    result = client.post(url, {"title": "Уточнённая задача"}, HTTP_HX_REQUEST="true")
    assert "Второй список" in result.content.decode()


def test_legacy_list_card_boards():
    task = make_task()
    client = support.logged_in(task.author)

    for url in ("/tasks/", f"/tasks/{task.pk}/", "/tasks/board/status/",
                "/tasks/board/deadline/", "/tasks/board/plan/", "/tasks/board/category/"):
        assert client.get(url).status_code == 200

    assert "Добавить чек-лист" in client.get(f"/tasks/{task.pk}/").content.decode()
