"""Оркестрация потока задач без импорта модели другого модуля (срез 022)."""
from apps.core.widgets import moscow_today
from apps.groups.services import flow as group_flow
from apps.org.services import calendar
from apps.tasks.services.errors import TasksError


def deadline_for_task(group, created_on):
    row = group_flow.settings_for(group)["flow"]
    if row is None or not row.enabled:
        return None
    deadline = calendar.add_working_days(created_on, row.workdays)
    if deadline is None:
        raise TasksError("flow_deadline_unreachable", "deadline")
    return deadline


def apply(group, creator, *, deadline):
    """Ровно один выбор исполнителя; вызывается в транзакции создания задачи."""
    assigned = group_flow.assign_for_task(group, creator)
    if assigned is None:
        raise TasksError("flow_no_assignee", "assignee")
    assignee, fallback = assigned
    if deadline is None:
        deadline = deadline_for_task(group, moscow_today())
    return assignee, fallback, deadline
