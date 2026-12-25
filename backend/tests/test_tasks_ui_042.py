"""Срез 042: календарь в форме задачи, кнопка «Канбан» и доступность досок (UI)."""
import pytest

from tests import support
from tests import support_tasks as tasks_helpers

pytestmark = pytest.mark.django_db


def _user():
    return tasks_helpers.staff_user(full_name="Пользователь Интерфейса Задач")


def test_new_task_deadline_has_date_picker_and_kanban_link_on_list(client):
    user = _user()
    page = support.logged_in(user)
    new = page.get("/tasks/new/")
    assert new.status_code == 200
    html = new.content.decode()
    assert 'data-datefield' in html and 'data-datefield-open' in html
    assert 'id="id_deadline-picker"' in html and "/ui/date-picker/" in html
    assert "Выбрать дату" in html

    listing = page.get("/tasks/")
    assert listing.status_code == 200
    list_html = listing.content.decode()
    assert 'href="/tasks/board/status/"' in list_html and "Канбан" in list_html
    board = page.get("/tasks/board/status/")
    assert board.status_code == 200 and 'data-board="status"' in board.content.decode()


def test_task_card_deadline_has_date_picker(client):
    user = _user()
    task = tasks_helpers.make_task(author=user, assignee=user, title="Задача с календарём")
    page = support.logged_in(user)
    response = page.get(f"/tasks/{task.pk}/")
    assert response.status_code == 200
    html = response.content.decode()
    assert 'id="task-edit-deadline-picker"' in html and "data-datefield-open" in html
    assert "Выбрать дату" in html
