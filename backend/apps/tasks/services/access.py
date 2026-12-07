"""Права и видимость задач (срез 009, T-9202; FR-676…678, FR-695; CONTRACT-009, раздел 4).

Правило структуры — `org.services.structure.managed_units`: узлы с отметкой руководителя или заместителя и
вложенные, без обычных членств. `manages` — пересечение управляемых узлов с узлами человека на момент просмотра.
Права полей считаются по узлу **исполнителя** (ADR-0018 п. 10), личная колонка плана — только владельцу.
"""
from apps.core.models import UserKind
from apps.org.services import structure
from apps.tasks.models import TaskMember


def managed_units(viewer) -> frozenset[int]:
    """Узлы зрителя, которыми он управляет (переэкспорт правила `org`)."""
    return structure.managed_units(viewer)


def units_of(person) -> frozenset[int]:
    """Узлы человека на момент просмотра."""
    return frozenset(unit.id for unit in structure.units_of(person))


def manages(viewer, person) -> bool:
    """Ведёт ли `viewer` `person` по структуре: есть общий узел среди управляемых и узлов человека."""
    if viewer is None or person is None:
        return False
    return bool(managed_units(viewer) & units_of(person))


def _can_assign(viewer) -> bool:
    from apps.core.services import permissions

    return permissions.has_permission(viewer, "tasks.assign")


def can_set_task(viewer, assignee) -> bool:
    """Поставить задачу: себе — всем с `tasks.use`; другому — с `tasks.assign` в управляемых узлах."""
    if viewer.pk == assignee.pk:
        return True
    return _can_assign(viewer) and manages(viewer, assignee)


def group_read_only(task) -> bool:
    """Задача архивной группы только для чтения; состояние группы читается заново."""
    if task.group_id is None:
        return False
    from apps.groups.models import Group

    archived = Group.objects.filter(pk=task.group_id, deleted_at__isnull=True).values_list(
        "archived_at", flat=True).first()
    return archived is not None


def lock_groups_read() -> None:
    """Разделяемая блокировка групп до строк задачи: архивирование ждёт мутацию."""
    from apps.groups.services.groups import _advisory

    _advisory(True)


def lock_groups_write() -> None:
    """Исключительная блокировка групп для смены ссылки `Task.group`."""
    from apps.groups.services.groups import _advisory

    _advisory(False)


def group_visible(viewer, task) -> bool:
    """Задача видна участнику группы (при `groups.use`), кроме удалённой группы."""
    if task.group_id is None:
        return False
    from apps.core.services import permissions
    from apps.groups.models import GroupMember
    from apps.groups.services import access as group_access

    from apps.groups.models import Group as WorkGroup

    return (permissions.has_permission(viewer, "tasks.use") and group_access.has_use(viewer, fresh=True)
            and WorkGroup.objects.filter(pk=task.group_id, deleted_at__isnull=True,
                                         members__user=viewer).exists())

def _is_member(viewer, task) -> bool:
    return TaskMember.objects.filter(task=task, user=viewer).exists()


def collab_visible(viewer, task) -> bool:
    """Задача коллабы видна участнику живой коллабы (FR-1194)."""
    if task.collab_id is None:
        return False
    from apps.collabs.models import CollabMember

    return CollabMember.objects.filter(collab_id=task.collab_id, user=viewer,
                                       collab__deleted_at__isnull=True).exists()


def visible(viewer, task) -> bool:
    """Видимость: автор, участник, либо руководитель/заместитель автора или исполнителя по цепочке.

    Удалённая задача (`deleted_at IS NOT NULL`) не видна никому; администратор портала чужих не видит.
    Задача коллабы видна только участникам живой коллабы; гостю — только они (FR-1189, FR-1192, FR-1194).
    """
    if task.deleted_at is not None:
        return False
    if getattr(viewer, "kind", None) == UserKind.GUEST:
        return collab_visible(viewer, task)
    if task.collab_id is not None:
        return collab_visible(viewer, task)
    if viewer.pk in (task.author_id, task.assignee_id):
        return True
    if _is_member(viewer, task):
        return True
    if group_visible(viewer, task):
        return True
    return manages(viewer, task.author) or manages(viewer, task.assignee)


def can_edit_fields(viewer, task) -> bool:
    """Поля задачи: автор или руководитель/заместитель узла исполнителя (не узла автора)."""
    if task.deleted_at is not None or group_read_only(task):
        return False
    return viewer.pk == task.author_id or manages(viewer, task.assignee)


def can_change_status(viewer, task) -> bool:
    """Статус: исполнитель, соисполнитель, иначе — права полей."""
    if task.deleted_at is not None or group_read_only(task):
        return False
    if viewer.pk == task.assignee_id:
        return True
    if TaskMember.objects.filter(task=task, user=viewer, role=TaskMember.Role.COEXECUTOR).exists():
        return True
    return can_edit_fields(viewer, task)


def can_delete(viewer, task) -> bool:
    """Удаление: автор или руководитель/заместитель узла исполнителя."""
    if task.deleted_at is not None or group_read_only(task):
        return False
    return viewer.pk == task.author_id or manages(viewer, task.assignee)


def can_comment(viewer, task) -> bool:
    """Комментарии пишут все, кто видит задачу, кроме архивной группы."""
    return visible(viewer, task) and not group_read_only(task)


def can_edit_comment(viewer, comment) -> bool:
    """Правка и удаление комментария — только автор, пока не удалён и группа не архивна."""
    return (comment.deleted_at is None and comment.author_id == viewer.pk
            and not group_read_only(comment.task))


def can_move(viewer, task, board, *, owner=None) -> bool:
    """Перенос карточки по полю: статус, срок и категория — права поля; план — только владелец плана."""
    if task.deleted_at is not None or group_read_only(task):
        return False
    if board == "status":
        return can_change_status(viewer, task)
    if board in ("deadline", "category"):
        return can_edit_fields(viewer, task)
    if board == "plan":
        plan_owner = owner.pk if owner is not None else (
            task.plan_column.user_id if task.plan_column_id is not None else None)
        return plan_owner is None or plan_owner == viewer.pk
    return False