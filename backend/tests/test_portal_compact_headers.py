"""Срез 044: компактная шапка страницы раздела «Задачи» и общие правила page-head."""
from pathlib import Path

import pytest

from tests import support

pytestmark = pytest.mark.django_db

BACKEND = Path(__file__).resolve().parents[1]
THEME = BACKEND / "static" / "theme" / "portal.css"


def test_tasks_header_groups_actions_in_compact_actions_container():
    employee = support.make_with_permissions("tasks.use", full_name="Плотный Заголовок")
    client = support.logged_in(employee)
    response = client.get("/tasks/")
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    start = html.index('<header class="page-head">')
    header = html[start:html.index("</header>", start)]
    assert '<div class="actions">' in header
    assert header.index("<h1") < header.index('<div class="actions">')
    for label in ("Новая задача", "Шаблоны", "Отчёты", "Канбан", "Диаграмма Ганта"):
        assert label in header[header.index('<div class="actions">'):], label


def test_portal_css_makes_page_head_compact_and_responsive():
    css = THEME.read_text(encoding="utf-8")
    assert ".page-head > .page-title { flex: 1 1 18rem; min-width: 0; }" in css
    assert ".page-head > .actions," in css
    assert ".page-head .btn { padding: 0.32rem 0.75rem; }" in css
    assert ".page-head > .page-title { flex-basis: 100%; }" in css
