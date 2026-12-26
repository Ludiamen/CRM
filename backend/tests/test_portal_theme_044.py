"""Срез 044: единый визуальный слой разделов портала в стиле ленты.

Проверяет, что общий слой объявлен в `portal.css`, а ключевые разделы получили пояснения
и оформленные панели фильтров без изменения рабочих зацепок.
"""
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
THEME = BACKEND / "static" / "theme" / "portal.css"
TEMPLATES = BACKEND / "templates"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_portal_theme_declares_shared_feed_like_components():
    css = _read(THEME)
    for marker in (
        ".portal-lead",
        ".portal-filter",
        ".portal-filter-field",
        ".app-main .card",
        ".app-main .btn",
        ".app-main .form-control",
        ".app-main .grid-table tbody td",
        ".app-main .list-group",
        ".app-main .lists-home",
        ".app-main .kb-section",
        ".app-main .messenger-list",
        ".app-main [data-notify-filter]",
        "[data-notification]",
    ):
        assert marker in css, f"в portal.css нет общего компонента: {marker}"


def test_key_sections_have_lead_and_preserve_hooks():
    expected = {
        "tasks/page.html": ("portal-lead", "portal-filter", "portal-filter-field", "data-tasks-filters"),
        "staff/list.html": ("portal-lead", 'id="staff-filter"', 'class="filter-bar card card-body mb-3"'),
        "lists/home.html": ("portal-lead", "data-lists-home"),
        "knowledge/home.html": ("portal-lead", 'data-kb-page="home"'),
        "messenger/page.html": ("portal-lead", "messenger-lead", "data-messenger-page"),
        "notify/list.html": ("portal-lead", "data-notify-list"),
    }
    for rel, markers in expected.items():
        text = _read(TEMPLATES / rel)
        for marker in markers:
            assert marker in text, f"{rel}: нет {marker}"


def test_tasks_filters_have_visible_labels_and_same_field_names():
    text = _read(TEMPLATES / "tasks/page.html")
    for marker in (
        "data-tasks-filters",
        'name="preset"',
        'name="status"',
        'name="deadline"',
        'name="category"',
        'name="group"',
        'name="sort"',
        'name="per_page"',
        "class=\"portal-filter-field\"",
        "<span>Статус</span>",
        "<span>Срок</span>",
        "<span>Категория</span>",
        "<span>Группа</span>",
        "<span>Сортировка</span>",
        "<span>На странице</span>",
    ):
        assert marker in text, f"в фильтрах задач нет {marker}"


def test_notifications_filter_row_is_marked_for_pill_tabs():
    text = _read(TEMPLATES / "notify/_list_body.html")
    assert "portal-tabs-row" in text
    assert "data-notify-filter" in text


def test_form_select_reserves_space_for_native_chevron():
    css = _read(THEME)
    assert ".app-main .form-select { padding-right: 2rem; }" in css
    assert ".app-main .form-select-sm { font-size: 0.75rem; padding: 0.32rem 1.75rem 0.32rem 0.5rem; }" in css
    assert ".app-main [data-report-filters] select[name=\"period\"] { min-width: 9rem; }" in css
