"""Личные шаблоны задач и независимое копирование чек-листов."""
from django.db import transaction
from django.utils import timezone

from apps.core.models import UserState
from apps.core.services import audit, permissions
from apps.tasks.models import Task, TaskMember, TaskTemplate, TaskTemplateMember

from . import access, checklists, tasks
from .errors import TasksError

TASK_FIELDS = ("title", "description", "assignee", "category")
OVERRIDABLE = (*TASK_FIELDS, "members", "deadline")


def _can_use(actor):
    return actor.state == UserState.ACTIVE and "tasks.use" in permissions.permissions_of(actor, fresh=True)


def visible_templates(actor):
    if not _can_use(actor):
        return TaskTemplate.objects.none()
    return TaskTemplate.objects.filter(owner=actor, deleted_at__isnull=True).order_by("pk")


def get_template(actor, template_id, *, lock=False):
    rows = visible_templates(actor)
    if lock:
        rows = rows.select_for_update()
    template = rows.filter(pk=template_id).first()
    if template is None:
        raise TasksError("template_missing")
    return template


def _checklist_snapshot(data):
    if not isinstance(data, list):
        raise TasksError("template_checklists_invalid", "checklist_data")
    result = []
    for group in data:
        if (not isinstance(group, dict) or set(group) != {"title", "items"}
                or not isinstance(group["title"], str) or not isinstance(group["items"], list)
                or any(not isinstance(item, str) for item in group["items"])):
            raise TasksError("template_checklists_invalid", "checklist_data")
        result.append({
            "title": checklists._title(group["title"]),
            "items": [checklists._title(item) for item in group["items"]],
        })
    return result


@transaction.atomic
def save_template(actor, *, template_id=None, **fields):
    access.lock_groups_read()
    if template_id is None:
        if not _can_use(actor):
            raise TasksError("template_forbidden")
        template = TaskTemplate(owner=actor)
    else:
        template = get_template(actor, template_id, lock=True)

    stored_fields = {name: getattr(template, name) for name in ("title", "description", "category_id", "assignee_id",
                                                               "checklist_data", "group_id")}
    if "group" in fields:
        template.group = tasks._group_for(actor, fields["group"], lock=True)
    elif template.group_id is not None:
        template.group = tasks._group_for(actor, template.group_id, lock=True)
    for name in TASK_FIELDS:
        if name in fields:
            setattr(template, name, fields[name])
    template.title = tasks._clean_title(template.title)
    template.description = tasks._clean_description(template.description)
    if template.assignee_id is None:
        raise TasksError("template_assignee_required", "assignee")
    assignee = template.assignee
    if getattr(assignee, "state", None) == "dismissed":
        raise TasksError("assignee_dismissed", "assignee")
    if not access.can_set_task(actor, assignee):
        raise TasksError("assignee_forbidden", "assignee")
    if "checklist_data" in fields:
        template.checklist_data = _checklist_snapshot(fields["checklist_data"])

    members = list(fields.get("members", ())) if "members" in fields else None
    current_ids = [] if template_id is None else list(template.members.order_by("pk").values_list("user_id", flat=True))
    member_ids = current_ids if members is None else [member.pk for member in members]
    if len(set(member_ids)) != len(member_ids):
        raise TasksError("member_duplicate", "members")
    if template.assignee_id in member_ids:
        raise TasksError("member_is_assignee", "members")

    changed = [name for name, value in stored_fields.items() if getattr(template, name) != value]
    if member_ids != current_ids:
        changed.append("members")
    if template_id is None or changed:
        template.save()
        if member_ids != current_ids:
            template.members.all().delete()
            TaskTemplateMember.objects.bulk_create(
                TaskTemplateMember(template=template, user_id=user_id) for user_id in member_ids
            )
        action = "tasks.template_created" if template_id is None else "tasks.template_updated"
        audit.record(action, actor=actor, object_type="tasks.template", object_id=template.pk,
                     after={"changed_fields": changed})
    return template


@transaction.atomic
def save_from_task(actor, task_id):
    if not _can_use(actor):
        raise TasksError("template_forbidden")
    access.lock_groups_read()
    source = Task.objects.select_for_update().filter(pk=task_id, deleted_at__isnull=True).first()
    if source is None or not access.visible(actor, source):
        raise TasksError("template_source_missing")
    data = [
        {"title": group.title, "items": [item.title for item in group.items.all()]}
        for group in source.checklists.order_by("pk").prefetch_related("items")
    ]
    members = [row.user for row in source.members.filter(role=TaskMember.Role.COEXECUTOR)
               .order_by("pk").select_related("user")]
    return save_template(actor, title=source.title, description=source.description, assignee=source.assignee,
                         category=source.category, members=members, checklist_data=data)


@transaction.atomic
def delete_template(actor, template_id):
    template = get_template(actor, template_id, lock=True)
    from apps.tasks.models import TaskTemplateSchedule

    template.deleted_at = timezone.now()
    template.save(update_fields=["deleted_at"])
    TaskTemplateSchedule.objects.filter(template=template, state=TaskTemplateSchedule.State.ACTIVE).update(
        state=TaskTemplateSchedule.State.FINISHED, next_run_at=None, retry_not_before=None,
    )
    audit.record("tasks.template_deleted", actor=actor, object_type="tasks.template", object_id=template.pk)


@transaction.atomic
def create_task_from_template(actor, template_id, **overrides):
    access.lock_groups_read()
    template = get_template(actor, template_id, lock=True)
    fields = {name: getattr(template, name) for name in TASK_FIELDS}
    fields["group"] = template.group_id
    fields["members"] = [row.user for row in template.members.order_by("pk").select_related("user")]
    fields.update({name: overrides[name] for name in OVERRIDABLE if name in overrides})
    task = tasks.create(actor, **fields)
    copy_checklists(actor, task, template.checklist_data)
    return task


def copy_checklists(actor, task, snapshot):
    """Копировать снимок в новую задачу внутри транзакции создания."""
    for group in snapshot:
        checklist = checklists.create_checklist(actor, task.pk, title=group["title"])
        for title in group["items"]:
            checklists.add_item(actor, task.pk, checklist.pk, title=title)
