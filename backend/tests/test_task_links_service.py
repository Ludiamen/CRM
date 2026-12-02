"""SPEC-023, этап 2: права, активный граф, общий бюджет и журнал."""
import importlib
import json
from datetime import timedelta

import pytest
from django.utils import timezone

from tests import support, support_tasks as helpers

pytestmark = pytest.mark.django_db


def service():
    return importlib.import_module("apps.tasks.services.links")


def world():
    actor = helpers.staff_user()
    return actor, helpers.make_task(author=actor), helpers.make_task(author=actor)


def raw(task, other, **extra):
    return support.model("tasks.TaskLink").objects.create(
        task=task, depends_on=other, created_by=task.author, **extra)


def events():
    return support.model("core.AuditEvent").objects.filter(action__startswith="tasks.link_")


def rejected(code, call):
    from apps.tasks.services.errors import TasksError

    before = (support.model("tasks.TaskLink").objects.count(), events().count())
    with pytest.raises(TasksError) as caught:
        call()
    assert caught.value.code == code
    assert (support.model("tasks.TaskLink").objects.count(), events().count()) == before
    return caught.value


def nodes(actor, count):
    Task = support.model("tasks.Task")
    return Task.objects.bulk_create([
        Task(title=f"Узел {index}", author=actor, assignee=actor) for index in range(count)])


def edges(actor, pairs):
    Link = support.model("tasks.TaskLink")
    Link.objects.bulk_create([Link(task=a, depends_on=b, created_by=actor) for a, b in pairs])


def test_create_four_types_and_default():
    actor, task, other = world()
    for kind in ("ss", "sf", "fs", "ff"):
        predecessor = helpers.make_task(author=actor)
        link = service().create_link(actor, task, predecessor, kind)
        assert (link.type, link.created_by_id) == (kind, actor.pk)
    assert service().create_link(actor, task, other).type == "fs"
    rejected("link_type_invalid", lambda: service().create_link(
        actor, task, helpers.make_task(author=actor), "xx"))


def test_self_reverse_and_duplicate_rejected():
    actor, task, other = world()
    rejected("link_self", lambda: service().create_link(actor, task, task))
    service().create_link(actor, task, other)
    rejected("link_duplicate", lambda: service().create_link(actor, task, other, "ss"))
    rejected("link_reverse", lambda: service().create_link(actor, other, task))


def test_parent_descendant_rejected_both_directions():
    actor, root, child = world()
    child.parent = root
    child.save(update_fields=["parent"])
    grandchild = helpers.make_task(author=actor, parent=child)
    for first, second in ((root, child), (child, root), (root, grandchild), (grandchild, root)):
        rejected("link_ancestor", lambda: service().create_link(actor, first, second))
    service().create_link(actor, child, helpers.make_task(author=actor))


def test_direct_and_transitive_cycle_rejected():
    actor, a, b = world()
    c, d = nodes(actor, 2)
    edges(actor, [(a, b), (b, c), (c, d)])
    rejected("link_reverse", lambda: service().create_link(actor, b, a))
    rejected("link_cycle", lambda: service().create_link(actor, d, a))


@pytest.mark.parametrize("size", [1000, 1001])
def test_cycle_limit_nodes_and_edges(size):
    """Реальные границы, включая чтение 1001-го узла/10001-го ребра."""
    actor, task, other = world()
    graph = [other, *nodes(actor, size - 2)]
    edges(actor, [(other, node) for node in graph[1:]])
    if size == 1000:
        service().create_link(actor, task, other)
    else:
        rejected("link_limit", lambda: service().create_link(actor, task, other))
    # Отдельный граф: всего 202 узла, 10000/10001 достижимых рёбер.
    left = nodes(actor, 100)
    right = nodes(actor, 100)
    start, target = nodes(actor, 2)
    pairs = [(start, node) for node in left]
    pairs += [(a, b) for a in left for b in right][:9900]
    if size == 1001:
        pairs.append((left[-1], right[-1]))
    edges(actor, pairs)
    if size == 1000:
        service().create_link(actor, target, start)
    else:
        rejected("link_limit", lambda: service().create_link(actor, target, start))


def test_parent_depth_limit_and_shared_budget():
    actor, task, other = world()
    Task = support.model("tasks.Task")
    chain = [other, *nodes(actor, 998)]
    for child, parent in zip(chain, chain[1:]):
        child.parent = parent
    Task.objects.bulk_update(chain[:-1], ["parent"])
    # 999 parent-chain nodes + independent task = 1000.
    service().create_link(actor, task, other)
    extra = helpers.make_task(author=actor)
    chain[-1].parent = extra
    chain[-1].save(update_fields=["parent"])
    rejected("link_limit", lambda: service().create_link(actor, helpers.make_task(author=actor), other))
    # Parent traversal fits alone but consumes the same budget as graph.
    a, b = nodes(actor, 2)
    a.parent = chain[500]
    a.save(update_fields=["parent"])
    fan = nodes(actor, 500)
    edges(actor, [(b, node) for node in fan])
    rejected("link_limit", lambda: service().create_link(actor, a, b))
    # Malformed existing parent cycle must terminate explicitly.
    x, y = nodes(actor, 2)
    x.parent, y.parent = y, x
    Task.objects.bulk_update([x, y], ["parent"])
    rejected("link_parent_cycle", lambda: service().create_link(actor, x, b))


def test_convergent_paths_do_not_multiply():
    actor, task, other = world()
    layers = [nodes(actor, 4) for _ in range(12)]
    pairs = [(other, node) for node in layers[0]]
    for first, second in zip(layers, layers[1:]):
        pairs += [(a, b) for a in first for b in second]
    edges(actor, pairs)
    service().create_link(actor, task, other)
    assert events().count() == 1


@pytest.mark.parametrize("end", ["task", "depends_on"])
def test_soft_deleted_end_hidden_and_inactive_in_graph(end):
    actor, task, other = world()
    middle = helpers.make_task(author=actor)
    first, second = raw(task, middle), raw(middle, other)
    middle.deleted_at = timezone.now()
    middle.save(update_fields=["deleted_at"])
    assert list(service().visible_links(actor, task)) == []
    assert list(service().visible_links(actor, middle)) == []
    assert support.model("tasks.TaskLink").objects.filter(pk__in=[first.pk, second.pk]).count() == 2
    service().create_link(actor, other, task)  # deleted middle no longer closes a cycle
    args = (middle, task) if end == "task" else (task, middle)
    rejected("link_task_missing", lambda: service().create_link(actor, *args))
    rejected("link_task_missing", lambda: service().delete_link(actor, first))
    # Inactive edges do not consume either budget.
    dead = nodes(actor, 1001)
    support.model("tasks.Task").objects.filter(pk__in=[node.pk for node in dead]).update(deleted_at=timezone.now())
    edges(actor, [(other, node) for node in dead])
    service().create_link(actor, helpers.make_task(author=actor), other)


def test_rights_require_both_tasks_and_reject_archive():
    from apps.groups.services import groups

    actor, task, other = world()
    foreign = helpers.make_task(assignee=actor)
    assert not service().can_manage(actor, task, foreign)
    rejected("link_forbidden", lambda: service().create_link(actor, task, foreign))
    no_use = support.make_with_permissions("staff.view")
    own = helpers.make_task(author=no_use)
    rejected("tasks_forbidden", lambda: service().create_link(no_use, own, own))
    admin = support.make_admin()
    assert not service().can_manage(admin, task, other)
    rejected("link_task_missing", lambda: service().create_link(admin, task, other))
    group = groups.create(actor, title="Архив связей")
    other.group = group
    other.save(update_fields=["group"])
    link = service().create_link(actor, task, other)
    groups.archive(actor, group)
    assert list(service().visible_links(actor, task)) == [link]
    assert not service().can_manage(actor, task, other)
    rejected("group_archived", lambda: service().delete_link(actor, link))
    rejected("group_archived", lambda: service().create_link(actor, task, other))


def test_invisible_task_not_disclosed():
    actor, task, other = world()
    hidden = helpers.make_task(title="Не раскрывать название", description="Не раскрывать описание")
    raw(task, hidden)
    raw(task, other)
    assert [(link.task_id, link.depends_on_id) for link in service().visible_links(actor, task)] == [
        (task.pk, other.pk)]
    error = rejected("link_task_missing", lambda: service().create_link(actor, task, hidden))
    assert hidden.title not in str(error) and hidden.description not in str(error)
    missing = support.model("tasks.Task")(pk=999999999)
    missing_error = rejected("link_task_missing", lambda: service().create_link(actor, task, missing))
    assert (str(error), error.field) == (str(missing_error), missing_error.field)


def test_delete_requires_rights_and_is_idempotent():
    actor, task, other = world()
    link = service().create_link(actor, task, other)
    stranger = helpers.staff_user()
    rejected("link_task_missing", lambda: service().delete_link(stranger, link))
    service().delete_link(actor, link)
    service().delete_link(actor, link)
    assert not support.model("tasks.TaskLink").objects.filter(pk=link.pk).exists()


def test_delete_idempotent_single_audit():
    actor, task, other = world()
    link = service().create_link(actor, task, other)
    pk = link.pk
    service().delete_link(actor, link)
    service().delete_link(actor, link)
    assert link.pk == pk  # caller's handle remains usable for a retry
    assert list(events().values_list("action", flat=True)) == ["tasks.link_created", "tasks.link_deleted"]


def test_deadlines_status_assignee_and_reminders_unchanged():
    from apps.tasks.services import reminders

    actor, task, other = world()
    for end in (task, other):
        end.deadline = timezone.localdate() + timedelta(days=10)
        end.status = "in_progress"
        end.save()
        reminders.plan(end)
    Task = support.model("tasks.Task")
    Reminder = support.model("tasks.TaskReminder")
    before = list(Task.objects.order_by("pk").values())
    reminder_before = list(Reminder.objects.order_by("pk").values())
    assert reminder_before
    link = service().create_link(actor, task, other)
    service().delete_link(actor, link)
    assert list(Task.objects.order_by("pk").values()) == before
    assert list(Reminder.objects.order_by("pk").values()) == reminder_before


def test_audit_has_no_titles():
    actor, task, other = world()
    task.title, task.description = "Название A нельзя писать", "Описание A нельзя писать"
    other.title, other.description = "Название B нельзя писать", "Описание B нельзя писать"
    task.save()
    other.save()
    link = service().create_link(actor, task, other, "sf")
    service().delete_link(actor, link)
    rows = list(events().order_by("pk"))
    assert len(rows) == 2
    payload = {"task": task.pk, "predecessor": other.pk, "link_type": "sf"}
    assert rows[0].before == {} and rows[0].after == payload
    assert rows[1].before == payload and rows[1].after == {}
    assert all((row.actor_id, row.object_type, row.object_id) ==
               (actor.pk, "tasks.task", str(task.pk)) for row in rows)
    dump = json.dumps([(row.before, row.after) for row in rows], ensure_ascii=False)
    for marker in (task.title, task.description, other.title, other.description):
        assert marker not in dump
