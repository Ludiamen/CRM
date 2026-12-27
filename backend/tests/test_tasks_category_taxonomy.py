"""Категории задач отдела ИТ и связи: фиксированный справочник, ключи, счётчики (задание DeepSeek_categories)."""
import re
from datetime import timedelta

import pytest
from django.utils import timezone

from tests import support, support_tasks
from tests.support import model

pytestmark = pytest.mark.django_db

FIXED = [
    ("systems", "1С и другие ИС"),
    ("workplace", "Рабочие места и техника"),
    ("infra", "Серверы и сети"),
    ("telecom", "Связь и ГЛОНАСС"),
    ("security", "Доступы и ИБ"),
    ("finance", "Закупки и бюджет"),
    ("reporting", "Отчётность и аналитика"),
    ("management", "Управление отделом"),
]


def _cat(key):
    return model("tasks.TaskCategory").objects.get(key=key)


def _options(html):
    select = re.search(r'<select[^>]*name="category".*?</select>', html, re.S)
    assert select, "нет выбора категории"
    return re.findall(r'<option value="([^"]*)"[^>]*>([^<]*)</option>', select.group(0))


def _option_counts(html):
    result = {}
    for value, label in _options(html):
        m = re.search(r"\((\d+)\)\s*$", label.strip())
        result[value] = int(m.group(1)) if m else None
    return result


def test_migration_seeds_eight_fixed_categories_in_order():
    rows = list(model("tasks.TaskCategory").objects.order_by("position", "pk"))
    fixed = [(row.key, row.title) for row in rows if row.key]
    assert fixed == FIXED
    keys = [row.key for row in rows if row.key]
    assert len(keys) == len(set(keys))


def test_new_task_form_lists_short_names_in_order_with_keys_and_empty_default():
    client = support.logged_in(support_tasks.staff_user())
    html = client.get("/tasks/new/").content.decode()
    opts = _options(html)
    assert opts[0] == ("", "Без категории")
    assert [(value, label) for value, label in opts[1:9]] == FIXED
    # примеры границ не показываются в выпадающем списке
    for example in ("УПП", "ЗУП", "ВДГО", "SIM-карты", "БДР", "ПРИТ"):
        assert example not in html
    assert "selected" not in re.search(r'<select[^>]*name="category".*?</select>', html, re.S).group(0)


def test_create_without_category_old_style_and_with_key_then_reload():
    author = support_tasks.staff_user()
    client = support.logged_in(author)
    old = client.post("/tasks/new/", {"title": "Старая без категории", "assignee": author.pk})
    assert old.status_code == 302
    no_cat = model("tasks.Task").objects.get(title="Старая без категории")
    assert no_cat.category_id is None

    created = client.post("/tasks/new/", {"title": "Системная задача", "assignee": author.pk,
                                          "category": "systems"})
    assert created.status_code == 302
    task = model("tasks.Task").objects.get(title="Системная задача")
    assert task.category.key == "systems"
    card = client.get(f"/tasks/{task.pk}/").content.decode()
    assert re.search(r'<option value="systems"[^>]*selected', card)
    listing = client.get("/tasks/?preset=mine&category=none").content.decode()
    assert "Старая без категории" in listing and "Системная задача" not in listing
    listing = client.get("/tasks/?preset=mine&category=systems").content.decode()
    assert "Системная задача" in listing and "Старая без категории" not in listing


def test_edit_partial_preserves_category_unknown_rejected_and_clear():
    author = support_tasks.staff_user()
    client = support.logged_in(author)
    client.post("/tasks/new/", {"title": "Задача", "assignee": author.pk, "category": "infra"})
    task = model("tasks.Task").objects.get(title="Задача")
    # частичное обновление без поля category сохраняет прежнюю категорию
    renamed = client.post(f"/tasks/{task.pk}/", {"title": "Задача переименована"})
    assert renamed.status_code == 302
    task.refresh_from_db()
    assert task.title == "Задача переименована" and task.category.key == "infra"
    # неизвестный ключ отклоняется, категория не меняется
    bad = client.post(f"/tasks/{task.pk}/", {"category": "unknown-key"})
    assert bad.status_code == 200
    body = bad.content.decode()
    assert 'data-error="category"' in body and "Неизвестная категория" in body
    task.refresh_from_db()
    assert task.category.key == "infra"
    # смена категории
    changed = client.post(f"/tasks/{task.pk}/", {"category": "security"})
    assert changed.status_code == 302
    task.refresh_from_db()
    assert task.category.key == "security"
    # явная очистка пустым значением и none
    cleared = client.post(f"/tasks/{task.pk}/", {"category": ""})
    assert cleared.status_code == 302
    task.refresh_from_db()
    assert task.category_id is None
    client.post(f"/tasks/{task.pk}/", {"category": "finance"})
    cleared = client.post(f"/tasks/{task.pk}/", {"category": "none"})
    assert cleared.status_code == 302
    task.refresh_from_db()
    assert task.category_id is None


def test_unknown_key_on_create_refused_and_field_error():
    author = support_tasks.staff_user()
    client = support.logged_in(author)
    response = client.post("/tasks/new/", {"title": "Плохая", "assignee": author.pk, "category": "bogus"})
    assert response.status_code == 200
    assert 'data-error="category"' in response.content.decode()
    assert not model("tasks.Task").objects.filter(title="Плохая").exists()


def test_filter_counts_include_other_filters_exclude_category_and_sum_matches_all():
    viewer = support_tasks.staff_user()
    peer = support.make_with_permissions("tasks.use", full_name="Ограниченный сотрудник")
    today = timezone.localdate()
    cat = _cat("systems")
    infra = _cat("infra")
    support_tasks.make_task(title="Система 1", author=viewer, assignee=viewer, category=cat, status="new",
                            deadline=today + timedelta(days=2))
    support_tasks.make_task(title="Система 2", author=viewer, assignee=peer, category=cat, status="in_progress",
                            deadline=today + timedelta(days=2))
    support_tasks.make_task(title="Сети", author=viewer, assignee=viewer, category=infra, status="new",
                            deadline=today + timedelta(days=2))
    support_tasks.make_task(title="Без категории 1", author=viewer, assignee=viewer, status="new",
                            deadline=today + timedelta(days=2))
    support_tasks.make_task(title="Без категории 2", author=viewer, assignee=peer, status="new",
                            deadline=today + timedelta(days=2))
    client = support.logged_in(viewer)
    html = client.get("/tasks/?preset=authored").content.decode()
    counts = _option_counts(html)
    assert counts[""] == 5 and counts["none"] == 2 and counts["systems"] == 2 and counts["infra"] == 1
    assert sum(counts[key] for key, _ in FIXED) + counts["none"] == counts[""]
    # при выбранной категории её счётчики считаются по той же выборке без фильтра категории
    html = client.get("/tasks/?preset=authored&category=systems").content.decode()
    counts_sel = _option_counts(html)
    assert counts_sel == counts
    # другие фильтры уменьшают счётчики: статус new оставляет 4 задачи (systems 1, infra 1, none 2)
    html = client.get("/tasks/?preset=authored&status=new").content.decode()
    counts_new = _option_counts(html)
    assert counts_new[""] == 4 and counts_new["systems"] == 1 and counts_new["infra"] == 1 and counts_new["none"] == 2
    assert sum(counts_new[key] for key, _ in FIXED) + counts_new["none"] == counts_new[""]
    # исполнитель фильтрует и учитывает права видимости (peer видит только свои назначенные)
    html = client.get(f"/tasks/?preset=authored&assignee={peer.pk}").content.decode()
    peer_counts = _option_counts(html)
    assert peer_counts[""] == 2 and peer_counts["systems"] == 1 and peer_counts["none"] == 1
    assert sum(peer_counts[key] for key, _ in FIXED) + peer_counts["none"] == peer_counts[""]
    limited = support.logged_in(peer)
    limited_html = limited.get("/tasks/?preset=mine").content.decode()
    limited_counts = _option_counts(limited_html)
    assert limited_counts[""] == 2 and limited_counts["none"] == 1


def test_filter_counts_before_pagination_and_list_shows_category():
    viewer = support_tasks.staff_user()
    client = support.logged_in(viewer)
    cat = _cat("workplace")
    for index in range(25):
        support_tasks.make_task(title=f"Задача {index:02d}", author=viewer, assignee=viewer,
                                category=cat if index % 2 else None)
    html = client.get("/tasks/?preset=mine").content.decode()
    counts = _option_counts(html)
    assert counts[""] == 25 and counts["workplace"] == 12 and counts["none"] == 13
    assert "Страница 1 из 2" in html
    assert 'data-task-category="workplace"' in html and "Рабочие места и техника" in html
    assert html.count("data-task-id=") == 20


def test_card_edit_offers_fixed_keys_and_clear():
    author = support_tasks.staff_user()
    client = support.logged_in(author)
    support_tasks.make_task(title="Карточка", author=author, assignee=author, category=_cat("telecom"))
    task = model("tasks.Task").objects.get(title="Карточка")
    html = client.get(f"/tasks/{task.pk}/").content.decode()
    opts = _options(html)
    assert [(v, t) for v, t in opts if v][:8] == FIXED
    assert ("", "Без категории") in opts
    assert re.search(r'<option value="telecom"[^>]*selected', html)
    # POST формы категории в карточке принимает ключ
    response = client.post(f"/tasks/{task.pk}/", {"category": "telecom"})
    assert response.status_code == 302
    assert model("tasks.Task").objects.get(pk=task.pk).category.key == "telecom"
