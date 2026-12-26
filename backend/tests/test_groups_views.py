"""Срез 021: страницы групп и задачи в группе (T-21012/13; FR-979…997, NFR-772)."""
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from tests import support, support_tasks

pytestmark = pytest.mark.django_db


def _user(name="Сотрудник"):
    return support_tasks.staff_user(full_name=name)


def _group(owner, title="Группа", **extra):
    from apps.groups.services import groups

    return groups.create(owner, title=title, **extra)


def _post(client, url, **data):
    data.setdefault("csrfmiddlewaretoken", client.cookies.get("csrftoken"))
    return client.post(url, data)


def test_list_tabs_and_closed_group_hidden():
    owner, outsider = _user("Владелец"), _user("Посторонний")
    closed = _group(owner, title="Закрытая", privacy="closed")
    opened = _group(owner, title="Открытая", privacy="open")
    page = support.logged_in(outsider).get("/groups/")
    body = page.content.decode()
    assert page.status_code == 200
    assert "Закрытая" not in body
    assert "Открытая" in body
    owner_body = support.logged_in(owner).get("/groups/").content.decode()
    assert "Закрытая" in owner_body and "Открытая" in owner_body


def test_closed_direct_card_minimal():
    owner, outsider = _user("Владелец Уникальный"), _user("Посторонний")
    group = _group(owner, title="Секретная команда", description="Описание", privacy="closed")
    member = _user("Участник")
    from apps.groups.services import members
    members.invite(owner, group, member)
    members.accept_invite(member, group)
    page = support.logged_in(outsider).get(f"/groups/{group.pk}/")
    body = page.content.decode()
    assert page.status_code == 200
    assert "Секретная команда" in body and "Описание" in body
    assert "Участник" not in body and "Владелец Уникальный" not in body
    assert "Запросить вступление" in body
    assert 'data-groups-page="card"' in body


def test_card_actions_by_role_and_archive():
    owner, member = _user("Владелец"), _user("Участник")
    group = _group(owner, title="Действия", privacy="open")
    from apps.groups.services import members
    members.join(member, group)
    owner_body = support.logged_in(owner).get(f"/groups/{group.pk}/").content.decode()
    assert "Редактировать" in owner_body and "В архив" in owner_body
    member_body = support.logged_in(member).get(f"/groups/{group.pk}/").content.decode()
    assert "Выйти из группы" in member_body
    assert "Редактировать" not in member_body


def test_create_edit_archive_forms():
    owner = _user("Владелец")
    client = support.logged_in(owner)
    response = client.post("/groups/new/", {"title": "Новая команда", "kind": "project", "privacy": "closed",
                                            "description": "Описание", "deadline": ""})
    assert response.status_code == 302
    from apps.groups.models import Group
    group = Group.objects.get(title="Новая команда")
    edited = client.post(f"/groups/{group.pk}/edit/", {"title": "Изменённая", "privacy": "open",
                                                       "description": "Новое"})
    assert edited.status_code == 302
    group.refresh_from_db()
    assert group.title == "Изменённая" and group.privacy == "open"
    assert client.post(f"/groups/{group.pk}/action/", {"action": "archive"}).status_code == 302
    group.refresh_from_db()
    assert group.archived_at is not None


def test_invite_request_decide_forms():
    owner, guest = _user("Владелец"), _user("Гость")
    group = _group(owner, title="Приглашения", privacy="closed")
    owner_client = support.logged_in(owner)
    assert owner_client.post(f"/groups/{group.pk}/action/", {"action": "invite", "user": guest.pk}).status_code == 302
    guest_client = support.logged_in(guest)
    assert "Приглашение" in guest_client.get("/groups/").content.decode()
    assert guest_client.post(f"/groups/{group.pk}/action/", {"action": "accept"}).status_code == 302
    assert group.members.filter(user=guest).exists()


def test_task_group_field_and_filter():
    owner = _user("Владелец")
    group = _group(owner, title="Рабочая")
    client = support.logged_in(owner)
    form = client.get("/tasks/new/").content.decode()
    assert 'data-task-field="group"' in form and "Рабочая" in form
    response = client.post("/tasks/new/", {"title": "В группе", "assignee": owner.pk, "group": group.pk})
    assert response.status_code == 302
    from apps.tasks.models import Task
    task = Task.objects.get(title="В группе")
    assert task.group_id == group.pk
    card = client.get(f"/tasks/{task.pk}/").content.decode()
    assert f'/groups/{group.pk}/' in card
    listing = client.get(f"/tasks/?group={group.pk}").content.decode()
    assert "В группе" in listing


def test_360_and_date_widget():
    owner = _user("Владелец")
    body = support.logged_in(owner).get("/groups/new/").content.decode()
    assert "data-datefield-input" in body
    assert 'type="date"' not in body
    css = support.repo_file("backend/static/groups/groups.css").read_text(encoding="utf-8")
    assert "max-width: 600px" in css


def test_task_group_link_visible_to_member_without_edit():
    owner, member = _user("Владелец"), _user("Участник")
    group = _group(owner, title="Ссылка группы")
    from apps.groups.services import members
    members.join(member, group)
    client = support.logged_in(owner)
    client.post("/tasks/new/", {"title": "Ссылка", "assignee": owner.pk, "group": group.pk})
    from apps.tasks.models import Task
    task = Task.objects.get(title="Ссылка")
    card = support.logged_in(member).get(f"/tasks/{task.pk}/").content.decode()
    assert "data-task-group" in card and f"/groups/{group.pk}/" in card


def test_invalid_group_post_and_read_only_http():
    owner = _user("Владелец")
    group = _group(owner, title="HTTP архив")
    client = support.logged_in(owner)
    client.post("/tasks/new/", {"title": "Задача HTTP", "assignee": owner.pk, "group": group.pk})
    from apps.tasks.models import Task
    task = Task.objects.get(title="Задача HTTP")
    bad = client.post(f"/tasks/{task.pk}/", {"title": "Плохая", "group": "abc"})
    assert bad.status_code == 200 and 'data-code="group_missing"' in bad.content.decode()
    task.refresh_from_db()
    assert task.title == "Задача HTTP"

    comment = client.post(f"/tasks/{task.pk}/comments/", {"text": "Комментарий"})
    assert comment.status_code == 302
    from apps.tasks.models import TaskComment
    comment = TaskComment.objects.get(task=task)
    from apps.tasks.services import checklists
    checklist = checklists.create_checklist(owner, task.pk, title="Список")
    item = checklists.add_item(owner, task.pk, checklist.pk, title="Пункт")
    from apps.groups.services import groups
    groups.archive(owner, group)
    status = client.post(f"/tasks/{task.pk}/status/", {"status": "done"})
    assert status.status_code == 200 and 'data-code="status_forbidden"' in status.content.decode()
    added = client.post(f"/tasks/{task.pk}/comments/", {"text": "Нельзя"})
    assert added.status_code == 403
    deleted = client.post(f"/tasks/{task.pk}/delete/")
    assert deleted.status_code in (403, 404)
    edited = client.post(f"/tasks/comments/{comment.pk}/edit/", {"text": "Нельзя"})
    assert edited.status_code == 403
    marked = client.post(f"/tasks/{task.pk}/checklists/", {"operation": "mark_item", "item_id": item.pk, "done": "1"})
    assert marked.status_code == 200 and 'data-code="group_archived"' in marked.content.decode()
    deleted_comment = client.post(f"/tasks/comments/{comment.pk}/delete/")
    assert deleted_comment.status_code == 403
    uploaded = client.post("/tasks/files/", {"task": task.pk,
                                             "file": SimpleUploadedFile("a.txt", b"text")})
    assert uploaded.status_code == 200 and 'data-code="comment_forbidden"' in uploaded.content.decode()
    started = client.post(f"/tasks/{task.pk}/time/start/", {"expected_version": 0, "expected_token": ""})
    assert started.status_code == 200 and 'data-code="group_archived"' in started.content.decode()
    manual = client.post(f"/tasks/{task.pk}/time/manual/", {"minutes": 5, "work_date": ""})
    assert manual.status_code == 200 and 'data-code="group_archived"' in manual.content.decode()
    task.refresh_from_db()
    assert task.status == "new" and task.deleted_at is None


def test_groups_preset_and_filter_for_member_only():
    owner, member, outsider = _user("Владелец"), _user("Участник"), _user("Посторонний")
    group = _group(owner, title="Пресет")
    from apps.groups.services import members
    members.join(member, group)
    client = support.logged_in(owner)
    client.post("/tasks/new/", {"title": "В пресете", "assignee": owner.pk, "group": group.pk})
    assert "В пресете" in support.logged_in(member).get("/tasks/?preset=groups").content.decode()
    assert "В пресете" in support.logged_in(member).get(
        f"/tasks/?preset=groups&group={group.pk}").content.decode()
    assert "В пресете" not in support.logged_in(outsider).get("/tasks/?preset=groups").content.decode()
    assert "В пресете" not in support.logged_in(outsider).get(
        f"/tasks/?group={group.pk}").content.decode()


def test_open_group_join_button_and_search():
    owner, outsider = _user("Владелец"), _user("Посторонний")
    group = _group(owner, title="Открытая для входа", privacy="open")
    outsider_page = support.logged_in(outsider).get(f"/groups/{group.pk}/")
    assert 'data-group-join' in outsider_page.content.decode()
    assert support.logged_in(outsider).get(f"/groups/{group.pk}/action/", {"action": "join"}).status_code == 405
    post = support.logged_in(outsider).post(f"/groups/{group.pk}/action/", {"action": "join"})
    assert post.status_code == 302
    assert group.members.filter(user=outsider).exists()
    found = support.logged_in(owner).get("/groups/?q=Открытая").content.decode()
    assert "Открытая для входа" in found
    assert support.logged_in(owner).get("/groups/?q=Нет такой").content.decode().count("Открытая для входа") == 0


def test_archived_nonmember_action_is_404_and_csrf():
    from django.test import Client
    owner, outsider = _user("Владелец"), _user("Посторонний")
    group = _group(owner, title="Архивный чужой", privacy="closed")
    from apps.groups.services import groups
    groups.archive(owner, group)
    page = support.logged_in(outsider).post(f"/groups/{group.pk}/action/", {"action": "join"})
    assert page.status_code == 404
    csrf = Client(enforce_csrf_checks=True)
    csrf.cookies = support.logged_in(owner).cookies
    denied = csrf.post(f"/groups/{group.pk}/action/", {"action": "restore"})
    assert denied.status_code == 403


def test_group_card_without_tasks_use_hides_tasks():
    owner = _user("Владелец")
    group = _group(owner, title="Без задач")
    support.logged_in(owner).post("/tasks/new/", {"title": "Скрытая", "assignee": owner.pk, "group": group.pk})
    viewer = support.make_with_permissions("groups.use")
    from apps.groups.services import members
    members.join(viewer, group)
    body = support.logged_in(viewer).get(f"/groups/{group.pk}/").content.decode()
    assert "Скрытая" not in body
    assert "data-empty-state=\"group-tasks\"" in body or "Задачи" in body


def test_groups_pagination_and_archived_pending_hidden():
    owner, guest = _user("Владелец"), _user("Гость")
    for index in range(51):
        _group(owner, title=f"Группа страницы {index:02d}")
    body = support.logged_in(owner).get("/groups/").content.decode()
    assert "data-groups-pages" in body
    assert "Группа страницы 00" in body and "Группа страницы 50" not in body
    second = support.logged_in(owner).get("/groups/?page=2").content.decode()
    assert "Группа страницы 50" in second and "Группа страницы 00" not in second
    group = _group(owner, title="Архив заявок", privacy="closed")
    from apps.groups.services import members, groups
    members.invite(owner, group, guest)
    members.request_join(_user("Заявитель"), group)
    groups.archive(owner, group)
    body = support.logged_in(owner).get(f"/groups/{group.pk}/").content.decode()
    assert "data-request-user" not in body and "data-invite-user" not in body


def test_group_form_uses_portal_card_layout_and_keeps_ergonomics():
    owner = _user("Автор формы")
    body = support.logged_in(owner).get("/groups/new/").content.decode()
    for marker in (
        'class="page-head"', "portal-lead", 'class="card card-body group-form"',
        'class="group-form-row"', "group-form-field-title", "group-form-field-description",
        "group-form-field-deadline", 'class="group-form-actions"', 'data-form="group"',
        'id="group-title"', 'id="group-kind"', 'id="group-privacy"', 'id="group-description"',
        'data-datefield-input',
    ):
        assert marker in body, marker
    for label in ("Название", "Вид", "Конфиденциальность", "Описание", "Срок проекта", "Сохранить", "Отмена"):
        assert label in body
    css = support.repo_file("backend/static/groups/groups.css").read_text(encoding="utf-8")
    for marker in (".group-form {", ".group-form-row", ".group-form-field", ".group-form-actions",
                   "max-width: 600px"):
        assert marker in css, marker
