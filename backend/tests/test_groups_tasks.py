"""Срез 021: задачи группы (T-21010/11; FR-988…990, FR-997, NFR-768/770)."""
import datetime

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test.utils import CaptureQueriesContext
from django.db import connection
from django.utils import timezone

from apps.tasks.services import tasks as task_service
from apps.tasks.services import time_entries
from apps.tasks.services import comments, checklists, files, list as task_list
from apps.tasks.services.access import visible
from apps.tasks.services.errors import TasksError
from tests import support, support_org, support_tasks

pytestmark = pytest.mark.django_db


def _user(name="Сотрудник"):
    return support_tasks.staff_user(full_name=name)


def _group(owner, title="Группа", **extra):
    from apps.groups.services import groups

    return groups.create(owner, title=title, **extra)


def _join(group, user):
    from apps.groups.services import members

    members.join(user, group)


def _task(owner, group, **extra):
    return task_service.create(owner, title="Задача группы", assignee=owner, group=group, **extra)


def _error(call, code):
    with pytest.raises(TasksError) as error:
        call()
    assert error.value.code == code, error.value


def test_member_sees_group_task_nonmember_not():
    owner, member, outsider = _user("Владелец"), _user("Участник"), _user("Посторонний")
    group = _group(owner)
    _join(group, member)
    task = _task(owner, group)
    assert visible(member, task) is True
    assert visible(outsider, task) is False
    assert visible(owner, task) is True


def test_open_group_does_not_widen_task_visibility():
    owner, outsider = _user("Владелец"), _user("Посторонний")
    group = _group(owner, privacy="open")
    task = _task(owner, group)
    assert visible(outsider, task) is False


def test_group_filter_in_task_list():
    owner = _user("Владелец")
    group = _group(owner)
    inside = _task(owner, group)
    outside = support_tasks.make_task(author=owner, assignee=owner)
    rows = task_list.rows(owner, filters={"group": group.pk})["rows"]
    assert [row.pk for row in rows] == [inside.pk]
    assert inside.pk in {row.pk for row in task_list.rows(owner)["rows"]}


def test_archived_group_tasks_read_only():
    owner = _user("Владелец")
    group = _group(owner)
    task = _task(owner, group)
    entry = time_entries.start_timer(owner, task.pk, expected_version=0, expected_token=None)
    from apps.groups.services import groups

    groups.archive(owner, group)
    _error(lambda: task_service.change_status(owner, task, "done"), "status_forbidden")
    _error(lambda: task_service.update(owner, task, title="Нельзя"), "edit_forbidden")
    _error(lambda: comments.add(owner, task, "Нельзя"), "comment_forbidden")
    _error(lambda: checklists.create_checklist(owner, task.pk, title="Нельзя"), "group_archived")
    _error(lambda: files.store(owner, task, SimpleUploadedFile("a.txt", b"text")), "comment_forbidden")
    _error(lambda: time_entries.start_timer(owner, task.pk, expected_version=1, expected_token=None),
           "group_archived")
    _error(lambda: time_entries.add_manual(owner, task.pk, work_date=timezone.localdate(), minutes=5),
           "group_archived")
    # Остановка уже идущего таймера разрешена, чтобы не оставить активную запись.
    time_entries.stop_timer(owner, token=entry.token, version=1)


def test_assignee_outside_group_still_sees_task():
    tree = support_org.make_tree({"Отдел": {}})
    assignee = _user("Исполнитель")
    support_org.make_member(assignee, tree["Отдел"])
    owner = support_tasks.head_of(tree["Отдел"])
    group = _group(owner, privacy="closed")
    task = task_service.create(owner, title="Вне группы", assignee=assignee, group=group)
    assert visible(assignee, task) is True


def test_removed_member_loses_group_task_but_keeps_assignee_visibility():
    tree = support_org.make_tree({"Отдел": {}})
    member = _user("Участник")
    support_org.make_member(member, tree["Отдел"])
    owner = support_tasks.head_of(tree["Отдел"])
    group = _group(owner, privacy="open")
    _join(group, member)
    task = _task(owner, group)
    assigned = task_service.create(owner, title="Назначена", assignee=member, group=group)
    from apps.groups.services import members

    members.remove_member(owner, group, member)
    assert visible(member, task) is False
    assert visible(member, assigned) is True


def test_member_without_edit_cannot_change_group_link():
    owner, member = _user("Владелец"), _user("Участник")
    group = _group(owner)
    other = _group(owner, title="Другая")
    _join(group, member)
    _join(other, member)
    task = _task(owner, group)
    _error(lambda: task_service.update(member, task, group=other), "edit_forbidden")
    changed = task_service.update(owner, task, group=other)
    assert changed.group_id == other.pk
    cleared = task_service.update(owner, changed, group=None)
    assert cleared.group_id is None


def test_editor_without_membership_cannot_choose_group():
    owner, editor = _user("Владелец"), _user("Редактор")
    own = _group(owner, title="Своя")
    foreign = _group(editor, title="Чужая")
    task = _task(owner, own)
    _error(lambda: task_service.update(editor, task, group=foreign), "edit_forbidden")
    # Редактор задачи без членства в целевой группе также не выбирает её.
    task2 = task_service.create(editor, title="Редакторская", assignee=editor)
    _error(lambda: task_service.update(editor, task2, group=own), "group_member_required")


def test_groups_use_and_tasks_use_are_separate():
    owner = _user("Владелец")
    group = _group(owner)
    task = _task(owner, group)
    member = support.make_with_permissions("groups.use")
    from apps.groups.services import members

    members.join(member, group)
    assert visible(member, task) is False


def test_group_task_query_count_constant():
    owner = _user("Владелец")
    group = _group(owner)
    for index in range(20):
        task_service.create(owner, title=f"Задача {index}", assignee=owner, group=group)
    with CaptureQueriesContext(connection) as captured:
        rows = task_list.rows(owner, filters={"group": group.pk})["rows"]
    assert len(rows) == 20
    # 8 исходных запросов списка + 2 постоянных запроса счётчиков категорий (распределение и справочник)
    assert len(captured) <= 10


def test_archived_comment_edit_delete_and_checklist_mark():
    """P1-01/P1-02: архивная группа блокирует правку/удаление комментария и отметку пункта."""
    owner = _user("Владелец")
    group = _group(owner)
    task = _task(owner, group)
    comment = comments.add(owner, task, "Текст")
    checklist = checklists.create_checklist(owner, task.pk, title="Список")
    item = checklists.add_item(owner, task.pk, checklist.pk, title="Пункт")
    from apps.groups.services import groups
    groups.archive(owner, group)
    _error(lambda: comments.edit(owner, comment, "Новый"), "comment_forbidden")
    _error(lambda: comments.remove(owner, comment), "comment_forbidden")
    _error(lambda: checklists.set_item_done(owner, task.pk, item.pk, done=True), "group_archived")
    comment.refresh_from_db()
    assert comment.text == "Текст" and comment.deleted_at is None


def test_group_change_closes_member_timer():
    """P1-03: снятие группы закрывает таймер участника, потерявшего доступ."""
    from apps.groups.services import groups, members

    owner, member = _user("Владелец"), _user("Участник")
    group = _group(owner, privacy="open")
    members.join(member, group)
    task = _task(owner, group)
    entry = time_entries.start_timer(member, task.pk, expected_version=0, expected_token=None)
    from apps.tasks.models import TimeEntry
    TimeEntry.objects.filter(pk=entry.pk).update(
        started_at=timezone.now() - datetime.timedelta(minutes=5))
    task_service.update(owner, task, group=None)
    entry.refresh_from_db()
    assert entry.ended_at is not None
    task.refresh_from_db()
    assert visible(member, task) is False


def test_stale_task_object_after_archive_is_blocked():
    """P1-04: старый объект задачи не обходит архивный guard."""
    owner = _user("Владелец")
    group = _group(owner)
    task = _task(owner, group)
    from apps.groups.services import groups
    groups.archive(owner, group)
    _error(lambda: comments.add(owner, task, "Нельзя"), "comment_forbidden")


def test_deleted_group_visibility_consistency():
    """P2-01: мягко удалённая группа не даёт объектной видимости."""
    owner, member = _user("Владелец"), _user("Участник")
    group = _group(owner, privacy="open")
    _join(group, member)
    task = _task(owner, group)
    group.deleted_at = timezone.now()
    group.save(update_fields=["deleted_at"])
    assert visible(member, task) is False
    assert task.pk not in {row.pk for row in task_list._base(member)}


def test_archived_plan_and_tracking_are_blocked():
    owner = _user("Владелец")
    group = _group(owner)
    task = _task(owner, group)
    from apps.groups.services import groups
    groups.archive(owner, group)
    _error(lambda: time_entries.set_plan(owner, task, minutes=60), "edit_forbidden")
    _error(lambda: time_entries.set_tracking(owner, task, enabled=False), "edit_forbidden")


def test_group_card_base_lists_member_tasks():
    """P2-02: участник видит задачи группы в базе карточки, не будучи исполнителем."""
    owner, member = _user("Владелец"), _user("Участник")
    group = _group(owner, privacy="open")
    _join(group, member)
    task = _task(owner, group)
    assert task.pk in {row.pk for row in task_list._base(member).filter(group=group)}


def test_archived_read_only_full_service_matrix():
    """R2-05: удаление, записи времени, переключение и остальные операции чек-листа."""
    owner = _user("Владелец")
    group = _group(owner)
    task = _task(owner, group)
    manual = time_entries.add_manual(owner, task.pk, work_date=timezone.localdate(), minutes=10)
    checklist = checklists.create_checklist(owner, task.pk, title="Список")
    item = checklists.add_item(owner, task.pk, checklist.pk, title="Пункт")
    other_task = support_tasks.make_task(author=owner, assignee=owner)
    timer = time_entries.start_timer(owner, other_task.pk, expected_version=0, expected_token=None)
    from apps.groups.services import groups
    groups.archive(owner, group)
    _error(lambda: task_service.soft_delete(owner, task), "delete_forbidden")
    _error(lambda: time_entries.update_entry(owner, manual.pk, minutes=20), "group_archived")
    _error(lambda: time_entries.delete_entry(owner, manual.pk), "group_archived")
    _error(lambda: time_entries.switch_timer(owner, from_token=timer.token,
                                             expected_version=1, task_id=task.pk), "group_archived")
    _error(lambda: checklists.rename_checklist(owner, task.pk, checklist.pk, title="Новое"), "group_archived")
    _error(lambda: checklists.delete_checklist(owner, task.pk, checklist.pk), "group_archived")
    _error(lambda: checklists.rename_item(owner, task.pk, item.pk, title="Новое"), "group_archived")
    _error(lambda: checklists.delete_item(owner, task.pk, item.pk), "group_archived")
    _error(lambda: checklists.add_item(owner, task.pk, checklist.pk, title="Ещё"), "group_archived")


def test_stale_task_instance_group_change_still_closes_timer():
    """R2-01: исходная группа берётся из перечитанной задачи, а не из старого объекта."""
    owner, member = _user("Владелец"), _user("Участник")
    first = _group(owner, title="Первая")
    second = _group(owner, title="Вторая")
    from apps.groups.services import members
    members.join(member, second)
    task = task_service.create(owner, title="Смена группы", assignee=owner)
    stale = support.model("tasks.Task").objects.get(pk=task.pk)
    task_service.update(owner, task, group=second)
    entry = time_entries.start_timer(member, task.pk, expected_version=0, expected_token=None)
    from apps.tasks.models import TimeEntry
    TimeEntry.objects.filter(pk=entry.pk).update(started_at=timezone.now() - datetime.timedelta(minutes=5))
    task_service.update(owner, stale, group=None)
    entry.refresh_from_db()
    assert entry.ended_at is not None
    task.refresh_from_db()
    assert visible(member, task) is False


def test_groups_use_revocation_closes_timer_despite_cache():
    """R5-01: штатный отзыв только groups.use оставляет tasks.use и закрывает таймер."""
    from apps.core.services import permissions
    from apps.tasks.models import TimeClosureRequest
    from tests import factories

    owner = _user("Владелец")
    tasks_role = factories.make_role(permissions=["tasks.use"])
    groups_role = factories.make_role(permissions=["groups.use"])
    member = support.make_employee(roles=[tasks_role, groups_role])
    group = _group(owner, privacy="open")
    from apps.groups.services import members
    members.join(member, group)
    task = _task(owner, group)
    entry = time_entries.start_timer(member, task.pk, expected_version=0, expected_token=None)
    from apps.tasks.models import TimeEntry
    TimeEntry.objects.filter(pk=entry.pk).update(started_at=timezone.now() - datetime.timedelta(minutes=3))
    assert visible(member, task) is True  # прогревает кэш
    member.roles.remove(groups_role)
    member.refresh_from_db()
    assert visible(member, task) is False
    permissions.forget_users([member.pk], publish=False)  # штатный сигнал отзыва
    assert TimeClosureRequest.objects.filter(user_id=member.pk, timer__task_id=task.pk).exists()
    time_entries.run_closures()
    entry.refresh_from_db()
    assert entry.ended_at is not None
