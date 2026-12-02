"""Связи задач (SPEC-023, этап 2).

Мутации сериализуются ключом tasks:links, затем берут групповой guard и
строки концов по pk. Дерево и активный граф расходуют один бюджет операции;
обход не зависит от рекурсии и не раскрывает тексты недоступных задач.
"""
from dataclasses import dataclass, field

from django.db import IntegrityError, connection, transaction
from django.db.models import Q

from apps.core.services import audit, permissions
from apps.tasks.models import Task, TaskLink
from apps.tasks.services import access
from apps.tasks.services.errors import TasksError

MAX_NODES = 1000
MAX_EDGES = 10_000


@dataclass
class _Budget:
    nodes: set[int] = field(default_factory=set)
    edges: int = 0
    parent_edges: set[tuple[int, int]] = field(default_factory=set)

    def node(self, pk):
        self.nodes.add(pk)
        if len(self.nodes) > MAX_NODES:
            raise TasksError("link_limit", "depends_on")

    def edge(self):
        self.edges += 1
        if self.edges > MAX_EDGES:
            raise TasksError("link_limit", "depends_on")


def _advisory():
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", ["tasks:links"])


def _has_use(viewer):
    return "tasks.use" in permissions.permissions_of(viewer, fresh=True)


def visible_links(viewer, task):
    """Пакетная видимость обоих концов, включая удаление самого `task`."""
    from apps.tasks.services.list import _base

    if not _has_use(viewer):
        return TaskLink.objects.none()
    visible = _base(viewer).order_by().values("pk")
    return (TaskLink.objects.filter(Q(task_id=task.pk) | Q(depends_on_id=task.pk),
                                    task_id__in=visible, depends_on_id__in=visible)
            .select_related("task", "depends_on").order_by("pk"))


def can_manage(viewer, task, other):
    """Никакого обхода для администратора; право требуется для обоих концов."""
    return (_has_use(viewer) and access.visible(viewer, task) and access.visible(viewer, other)
            and access.can_edit_fields(viewer, task) and access.can_edit_fields(viewer, other))


def manage_context(viewer, task):
    """Два пакетных чтения задач/связей после общего расчёта прав и структуры.

    Видимость — тот же отбор, что в списке. Правка — автор или управляемый
    исполнитель; архив учитывается JOIN-условием, без чтения группы на пару.
    POST этот снимок не использует и заново проверяет права под блокировками.
    """
    from apps.org.services import structure
    from apps.tasks.services.list import _base

    result = {"predecessors": [], "successors": [], "candidates": [],
              "can_create": False, "types": TaskLink.Type.choices}
    if not _has_use(viewer) or task.deleted_at is not None:
        return result
    visible = _base(viewer).order_by()
    managed = structure.subtree_member_ids(access.managed_units(viewer))
    editable = (visible.filter(Q(author_id=viewer.pk) | Q(assignee_id__in=managed))
                .exclude(group__deleted_at__isnull=True, group__archived_at__isnull=False))
    # Включаем текущую задачу в снимок: её архив/права не доверяются старому объекту.
    editable_tasks = list(editable.order_by("pk"))
    editable_ids = {row.pk for row in editable_tasks}
    current_editable = task.pk in editable_ids
    result["candidates"] = [row for row in editable_tasks if row.pk != task.pk] if current_editable else []
    result["can_create"] = current_editable and bool(result["candidates"])
    visible_ids = visible.values("pk")
    rows = (TaskLink.objects.filter(
        Q(task_id=task.pk) | Q(depends_on_id=task.pk),
        task_id__in=visible_ids, depends_on_id__in=visible_ids)
        .select_related("task", "depends_on").order_by("pk"))
    for link in rows:
        predecessor = link.task_id == task.pk
        other = link.depends_on if predecessor else link.task
        result["predecessors" if predecessor else "successors"].append({
            "link": link, "other": other,
            "can_manage": current_editable and other.pk in editable_ids,
        })
    return result


def _locked_tasks(actor, task_id, other_id):
    # Не блокируем JOIN-строки авторов/исполнителей: только задачи, по pk.
    rows = {row.pk: row for row in Task.objects.select_related("author", "assignee")
            .select_for_update(of=("self",)).filter(pk__in=[task_id, other_id]).order_by("pk")}
    if not _has_use(actor):
        raise TasksError("tasks_forbidden")
    if (task_id not in rows or other_id not in rows
            or not access.visible(actor, rows[task_id]) or not access.visible(actor, rows[other_id])):
        raise TasksError("link_task_missing", "depends_on")
    task, other = rows[task_id], rows[other_id]
    if access.group_read_only(task) or access.group_read_only(other):
        raise TasksError("group_archived", "depends_on")
    if not access.can_edit_fields(actor, task) or not access.can_edit_fields(actor, other):
        raise TasksError("link_forbidden", "depends_on")
    return task, other


def check_ancestor(task, depends_on, *, budget=None):
    """Проверить оба пути parent; повтор на пути — повреждённое дерево.

    Общие суффиксы не расходуют бюджет повторно. Даже удалённый родитель
    остаётся родителем: активность фильтрует только граф TaskLink.
    """
    budget = budget if budget is not None else _Budget()
    cache = {task.pk: task.parent_id, depends_on.pk: depends_on.parent_id}
    complete = set()
    for start, target in ((task.pk, depends_on.pk), (depends_on.pk, task.pk)):
        current, path = start, set()
        while current is not None:
            if current == target:
                raise TasksError("link_ancestor", "depends_on")
            if current in path:
                raise TasksError("link_parent_cycle", "depends_on")
            if current in complete:
                break
            path.add(current)
            budget.node(current)
            if current not in cache:
                cache[current] = Task.objects.filter(pk=current).values_list("parent_id", flat=True).first()
            parent = cache[current]
            if parent is not None and (current, parent) not in budget.parent_edges:
                budget.parent_edges.add((current, parent))
                budget.edge()
            current = parent
        complete.update(path)


def check_cycle(task, depends_on, *, budget=None):
    """BFS по направлению task → depends_on; каждое ребро читается один раз.

    На каждом уровне SQL читает не больше остатка рёбер + 1. Этот
    дополнительный элемент отличает ровно исчерпанный бюджет от неполного
    обхода; при неполном обходе операция всегда отклоняется.
    """
    budget = budget if budget is not None else _Budget()
    budget.node(task.pk)
    budget.node(depends_on.pk)
    visited, frontier = {depends_on.pk}, {depends_on.pk}
    while frontier:
        query = (TaskLink.objects.filter(
            task_id__in=frontier, task__deleted_at__isnull=True, depends_on__deleted_at__isnull=True)
            .order_by("pk").values_list("depends_on_id", flat=True))
        following = set()
        for node in query[:MAX_EDGES - budget.edges + 1]:
            budget.edge()
            budget.node(node)
            if node == task.pk:
                raise TasksError("link_cycle", "depends_on")
            if node not in visited:
                visited.add(node)
                following.add(node)
        frontier = following


@transaction.atomic
def create_link(actor, task, depends_on, type=TaskLink.Type.FINISH_START):
    """Создать связь без изменений задач, напоминаний и уведомлений."""
    _advisory()
    access.lock_groups_read()
    task, depends_on = _locked_tasks(actor, task.pk, depends_on.pk)
    if type not in TaskLink.Type.values:
        raise TasksError("link_type_invalid", "type")
    if task.pk == depends_on.pk:
        raise TasksError("link_self", "depends_on")
    if TaskLink.objects.filter(task=task, depends_on=depends_on).exists():
        raise TasksError("link_duplicate", "depends_on")
    if TaskLink.objects.filter(task=depends_on, depends_on=task).exists():
        raise TasksError("link_reverse", "depends_on")
    budget = _Budget()
    check_ancestor(task, depends_on, budget=budget)
    check_cycle(task, depends_on, budget=budget)
    try:
        with transaction.atomic():
            link = TaskLink.objects.create(task=task, depends_on=depends_on, type=type, created_by=actor)
    except IntegrityError as exc:
        if getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None) != "tasks_link_pair_uniq":
            raise
        raise TasksError("link_duplicate", "depends_on") from None
    audit.record("tasks.link_created", actor=actor, object_type="tasks.task", object_id=task.pk,
                 after={"task": task.pk, "predecessor": depends_on.pk, "link_type": type})
    return link


@transaction.atomic
def delete_link(actor, link):
    """Повторное удаление не пишет второй журнал и не меняет handle вызывающего."""
    _advisory()
    access.lock_groups_read()
    task, other = _locked_tasks(actor, link.task_id, link.depends_on_id)
    current = TaskLink.objects.filter(pk=link.pk).first()
    if current is None:
        return
    if (current.task_id, current.depends_on_id) != (task.pk, other.pk):
        raise TasksError("link_task_missing", "depends_on")
    current.delete()
    audit.record("tasks.link_deleted", actor=actor, object_type="tasks.task", object_id=task.pk,
                 before={"task": task.pk, "predecessor": other.pk, "link_type": current.type})
