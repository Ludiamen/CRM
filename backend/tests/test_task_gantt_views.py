"""SPEC-023, этап 4: права, фильтры, навигация и HTML/CSS-контракт Ганта."""
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from tests import support, support_tasks as helpers
from tests.test_task_gantt_service import raw, task_at

pytestmark = pytest.mark.django_db


def page(client, **params):
    response = client.get("/tasks/gantt/", {"month": "2026-12", **params})
    assert response.status_code == 200
    return response.content.decode()


class Elements(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.tags = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


def test_page_permissions_and_filters():
    from apps.groups.services import groups

    actor = helpers.staff_user()
    client = support.logged_in(actor)
    peer = helpers.staff_user()
    group = groups.create(actor, title="Группа Ганта")
    own = task_at(actor, "Полоса группы", group=group, assignee=peer)
    other = task_at(actor, "Другая полоса", assignee=actor)
    html = page(client)
    assert own.title in html and "Другая полоса" in html
    filtered = page(client, group=group.pk, assignee=peer.pk)
    assert f'data-gantt-task="{own.pk}"' in filtered
    assert f'data-gantt-task="{other.pk}"' not in filtered
    # Названия присутствуют в фильтрах, поэтому проверяем именно строки шкалы.
    assert page(client, group=group.pk, assignee=actor.pk).count('data-gantt-task=') == 0
    denied = support.make_with_permissions("staff.view")
    assert support.logged_in(denied).get("/tasks/gantt/").status_code == 403
    assert client.post("/tasks/gantt/").status_code == 405
    for month in ("bad", "2026-13", "9" * 100):
        assert client.get("/tasks/gantt/", {"month": month}).status_code == 400
    for field in ("group", "assignee"):
        assert client.get("/tasks/gantt/", {field: "9" * 100}).status_code == 400
    listing = client.get("/tasks/").content.decode()
    assert 'href="/tasks/gantt/"' in listing and "Диаграмма Ганта" in listing


def test_360_and_external_css():
    actor = helpers.staff_user()
    task_at(actor, "ДлинноеНазвание" * 20)
    html = page(support.logged_in(actor))
    parsed = Elements(html)
    assert any(tag == "link" and "tasks/gantt.css" in attrs.get("href", "") for tag, attrs in parsed.tags)
    assert any(tag == "svg" and "viewbox" in attrs
               for tag, attrs in parsed.tags)
    assert any(attrs.get("class") == "gantt-scale" and attrs.get("tabindex") == "0"
               for tag, attrs in parsed.tags)
    root = Path(__file__).parents[1]
    template = (root / "templates/tasks/gantt.html").read_text()
    assert "<style" not in template and "style=" not in template
    assert all("style" not in attrs for _, attrs in parsed.tags)
    css = (root / "static/tasks/gantt.css").read_text()
    for rule in ("min-width: 0", "overflow-x: auto", "overflow-wrap: anywhere", "flex-wrap: wrap",
                 "minmax(0,", "@media"):
        assert rule in css
    assert ".gantt-scale" in css


def test_no_closed_task_leak():
    actor = helpers.staff_user()
    visible = task_at(actor, "Видимая полоса")
    hidden = task_at(helpers.staff_user(), "ЗакрытаяСекретнаяЗадача", description="НевидимоеОписание")
    outside = task_at(actor, "СледующийМесяц", start="2027-01-02T12:00:00+00:00", deadline=date(2027, 1, 5))
    raw(visible, hidden)
    raw(visible, outside)
    html = page(support.logged_in(actor))
    for task in (hidden, outside):
        assert task.title not in html and f"/tasks/{task.pk}/" not in html
    assert hidden.description not in html
    assert 'data-gantt-link=' not in html


def test_navigation_and_empty_month():
    from apps.groups.services import groups

    actor = helpers.staff_user()
    group = groups.create(actor, title="Навигация")
    no_deadline = task_at(actor, "Нет срока", deadline=None, group=group)
    invalid = task_at(actor, "Вне шкалы", start="2027-01-01T12:00:00+00:00",
                      deadline=date(2026, 11, 1), group=group)
    client = support.logged_in(actor)
    html = page(client, group=group.pk, assignee=actor.pk)
    assert no_deadline.title in html and invalid.title in html
    assert "Нет задач на шкале" in html and "Без срока" in html and "Вне шкалы" in html
    nav = {attrs["data-gantt-nav"]: parse_qs(urlsplit(attrs["href"]).query)
           for _, attrs in Elements(html).tags if "data-gantt-nav" in attrs}
    assert nav == {
        "prev": {"month": ["2026-11"], "group": [str(group.pk)], "assignee": [str(actor.pk)]},
        "next": {"month": ["2027-01"], "group": [str(group.pk)], "assignee": [str(actor.pk)]},
    }
    assert 'month=2026-12' in page(client, month="2027-01")
    assert client.get("/tasks/gantt/").status_code == 200
    for month in ("0001-01", "9999-12"):
        assert client.get("/tasks/gantt/", {"month": month}).status_code == 200
