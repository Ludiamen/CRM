"""SPEC-023, этап 3: полный HTML карточки, права POST и пакетное чтение."""
from pathlib import Path
from unittest.mock import patch

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from tests import support, support_org, support_tasks as helpers

pytestmark = pytest.mark.django_db


def world():
    actor = helpers.staff_user()
    task = helpers.make_task("Основная задача", author=actor)
    return actor, task, support.logged_in(actor)


def raw(task, other, kind="fs"):
    return support.model("tasks.TaskLink").objects.create(
        task=task, depends_on=other, type=kind, created_by=task.author)


def post(client, task, **data):
    return client.post(f"/tasks/{task.pk}/links/", data)


def html(client, task):
    response = client.get(f"/tasks/{task.pk}/")
    assert response.status_code == 200
    return response.content.decode()


def test_card_shows_links_and_form():
    actor, task, client = world()
    predecessor = helpers.make_task("Предшествующая задача", author=actor)
    successor = helpers.make_task("Последующая задача", author=actor)
    first, second = raw(task, predecessor, "ss"), raw(successor, task, "ff")
    page = html(client, task)
    for text in ("Связи", "Предшественники", "Последователи", predecessor.title, successor.title,
                 "Начало ↔ Начало", "Завершение ↔ Завершение",
                 'data-form="task-link-create"', 'name="depends_on"', 'name="type"'):
        assert text in page
    for link in (first, second):
        assert f'data-link-delete="{link.pk}"' in page
    assert 'value="fs" selected' in page
    result = post(client, task, action="create", depends_on=helpers.make_task(author=actor).pk)
    assert result.status_code == 302 and result.url == f"/tasks/{task.pk}/"
    response = client.post(f"/tasks/{task.pk}/links/",
                           {"action": "create", "depends_on": predecessor.pk, "type": "sf"},
                           HTTP_HX_REQUEST="true")
    assert response.status_code == 200
    assert b'data-code="link_duplicate"' in response.content
    assert b'data-error="depends_on"' in response.content
    assert b'data-task-id=' in response.content and b"<html" not in response.content
    invalid = post(client, task, action="create", depends_on=successor.pk, type="xx")
    assert b'data-error="type"' in invalid.content


def test_invisible_link_hidden():
    actor, task, client = world()
    hidden = helpers.make_task("Скрытое название", description="Скрытое описание")
    readonly = helpers.make_task("Видимая без правки", assignee=actor)
    observed = helpers.make_task("Наблюдаемая без правки")
    helpers.add_member(observed, actor, role="observer")
    removed = helpers.make_task("Удалённый конец", author=actor, deleted_at=timezone.now())
    for other in (hidden, readonly, observed, removed):
        raw(task, other)
    page = html(client, task)
    for other in (hidden, removed):
        assert other.title not in page
        assert f"/tasks/{other.pk}/" not in page
    assert readonly.title in page
    assert f'<option value="{readonly.pk}">' not in page
    assert f'<option value="{observed.pk}">' not in page
    assert 'data-link-delete=' not in page
    response = post(client, task, action="create", depends_on=hidden.pk)
    assert response.status_code == 200
    assert b'data-code="link_task_missing"' in response.content
    assert hidden.title not in response.content.decode() and hidden.description not in response.content.decode()
    # Не отражаем неизвестные идентификаторы и присланные строки в ошибках/options.
    for value in ("not-a-number", "9" * 100, ""):
        response = post(client, task, action="create", depends_on=value)
        assert response.status_code == 200
        assert b'data-code="link_task_missing"' in response.content


def test_post_csrf_and_rights():
    actor, task, client = world()
    other = helpers.make_task("Редактируемая", author=actor)
    csrf_client = support.logged_in(actor)
    csrf_client.handler.enforce_csrf_checks = True
    assert post(csrf_client, task, action="create", depends_on=other.pk).status_code == 403
    html(csrf_client, task)
    csrf = csrf_client.cookies["csrftoken"].value
    allowed = csrf_client.post(f"/tasks/{task.pk}/links/",
                              {"action": "create", "depends_on": other.pk, "csrfmiddlewaretoken": csrf})
    assert allowed.status_code == 302
    link = support.model("tasks.TaskLink").objects.get(task=task, depends_on=other)
    # После GET право отозвано: сервер не доверяет показанной форме.
    stranger = helpers.staff_user()
    support.model("tasks.Task").objects.filter(pk=other.pk).update(author=stranger, assignee=actor)
    denied = post(client, task, action="delete", link=link.pk)
    assert b'data-code="link_forbidden"' in denied.content
    assert support.model("tasks.TaskLink").objects.filter(pk=link.pk).exists()
    denied = post(client, task, action="create", depends_on=other.pk)
    assert b'data-code="link_forbidden"' in denied.content
    assert client.get(f"/tasks/{task.pk}/links/").status_code == 405
    no_use = support.make_with_permissions("staff.view")
    assert post(support.logged_in(no_use), task, action="create", depends_on=other.pk).status_code == 403
    admin = support.make_admin()
    assert post(support.logged_in(admin), task, action="delete", link=link.pk).status_code == 404
    assert b'data-error="action"' in post(client, task, action="update").content


def test_delete_and_audit():
    actor, task, client = world()
    other = helpers.make_task("Предшественник журнала", author=actor)
    created = post(client, task, action="create", depends_on=other.pk, type="sf")
    assert created.status_code == 302
    link = support.model("tasks.TaskLink").objects.get(task=task, depends_on=other)
    # Удаление работает с карточки любого конца.
    deleted = post(client, other, action="delete", link=link.pk)
    assert deleted.status_code == 302
    assert not support.model("tasks.TaskLink").objects.filter(pk=link.pk).exists()
    events = support.model("core.AuditEvent").objects.filter(action__startswith="tasks.link_")
    assert list(events.values_list("action", flat=True)) == ["tasks.link_created", "tasks.link_deleted"]
    assert other.title not in str(list(events.values("before", "after")))
    unrelated = raw(helpers.make_task(author=actor), helpers.make_task(author=actor))
    denied = post(client, task, action="delete", link=unrelated.pk)
    assert b'data-code="link_task_missing"' in denied.content
    assert support.model("tasks.TaskLink").objects.filter(pk=unrelated.pk).exists()


@pytest.mark.parametrize("archived_end", ["task", "other"])
def test_archive_read_only(archived_end):
    from apps.groups.services import groups

    actor, task, client = world()
    other = helpers.make_task("Архивный предшественник", author=actor)
    group = groups.create(actor, title="Архивная группа связей")
    endpoint = task if archived_end == "task" else other
    endpoint.group = group
    endpoint.save(update_fields=["group"])
    link = raw(task, other)
    groups.archive(actor, group)
    page = html(client, task)
    assert other.title in page
    assert 'data-link-delete=' not in page
    assert f'<option value="{other.pk}">' not in page
    if archived_end == "task":
        assert 'data-form="task-link-create"' not in page
    for data in ({"action": "create", "depends_on": other.pk}, {"action": "delete", "link": link.pk}):
        response = post(client, task, **data)
        assert b'data-code="group_archived"' in response.content
    assert support.model("tasks.TaskLink").objects.filter(pk=link.pk).exists()


def measured(client, task):
    # Одинаково прогреваем кэш прав/шаблонов перед каждым замером:
    # первый запрос иначе включает вычисление ролей ядра (9 SQL).
    html(client, task)
    with CaptureQueriesContext(connection) as captured:
        page = html(client, task)
    assert 'data-form="task-link-create"' in page and 'data-link-delete=' in page
    return len(captured), page


def test_card_query_count_constant():
    actor, task, client = world()
    raw(task, helpers.make_task("Первый конец", author=actor))
    count, _ = measured(client, task)
    for index in range(15):
        raw(task, helpers.make_task(f"Дополнительный конец {index}", author=actor))
    many_count, page = measured(client, task)
    assert page.count('data-link-delete=') == 16
    assert many_count == count


def test_card_batch_rights_no_n_plus_one():
    from apps.groups.services import groups
    from apps.tasks.services import links

    unit = support_org.make_unit("Узел пакетных прав")
    actor = helpers.head_of(unit)
    person = helpers.staff_user()
    support_org.make_member(person, unit)
    task = helpers.make_task("Карточка руководителя", author=actor)
    client = support.logged_in(actor)

    def add(index):
        group = groups.create(actor, title=f"Группа пакетных прав {index}")
        candidate = helpers.make_task(f"Подчинённый конец {index}", assignee=person, group=group)
        raw(task, candidate)
        return candidate

    first = add(0)
    count, _ = measured(client, task)
    others = [add(index) for index in range(1, 12)]
    many_count, page = measured(client, task)
    assert many_count == count
    assert page.count('data-link-delete=') == 12
    for candidate in [first, *others]:
        assert f'<option value="{candidate.pk}">' in page
    # Контекст не вызывает дорогую проверку на каждой паре.
    with patch.object(links, "can_manage", side_effect=AssertionError("проверка пары")):
        with CaptureQueriesContext(connection) as captured:
            context = links.manage_context(actor, task)
    assert len(context["predecessors"]) == 12
    assert all(row["can_manage"] for row in context["predecessors"])
    # После общего расчёта прав/структуры данные задач и связей — два SELECT.
    task_reads = [query for query in captured if 'FROM "tasks_task"' in query["sql"]
                  or 'FROM "tasks_tasklink"' in query["sql"]]
    assert len(task_reads) == 2


def test_360_links_section():
    actor, task, client = world()
    raw(task, helpers.make_task("ДлинноеНазвание" * 20, author=actor))
    page = html(client, task)
    assert 'class="task-links' in page
    assert "tasks/links.css" in page
    template = (Path(__file__).parents[1] / "templates/tasks/_links.html").read_text()
    assert "<style" not in template and "style=" not in template
    css = (Path(__file__).parents[1] / "static/tasks/links.css").read_text()
    assert "min-width: 0" in css
    assert "overflow-wrap: anywhere" in css
    assert "flex-wrap: wrap" in css
