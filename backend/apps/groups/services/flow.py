"""Публичный контракт потока группы (SPEC-022, этап 2)."""
from django.db import transaction
from django.db.models.functions import Lower
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.core.models import UserState
from apps.core.services import audit
from apps.groups.models import GroupMember, TaskFlow
from apps.groups.services import access
from apps.groups.services.groups import GroupError, _advisory, _locked, _require_active


def queue_for(group):
    """Действующие участники без владельца; номер сотрудника разрешает равные ФИО."""
    return (GroupMember.objects.filter(group=group, user__state=UserState.ACTIVE)
            .exclude(user_id=group.owner_id).select_related("user")
            .order_by(Lower("user__full_name"), "user__pk"))


def _next(queue, last_id):
    if not queue:
        return None
    ids = [row.user_id for row in queue]
    index = (ids.index(last_id) + 1) % len(ids) if last_id in ids else 0
    return queue[index].user


def active_member(group, user):
    """Действующее членство без требования прав назначения и оргподчинённости."""
    user_id = getattr(user, "pk", user)
    if user_id is None:
        return None
    row = (GroupMember.objects.filter(group=group, user_id=user_id, user__state=UserState.ACTIVE)
           .select_related("user").first())
    return row.user if row else None


def settings_for(group):
    """Снимок настроек для карточки; чтение не расходует очередь."""
    row = TaskFlow.objects.select_related("manual_distributor", "last_assignee").filter(group=group).first()
    queue = list(queue_for(group))
    next_user = None
    if row:
        next_user = (_next(queue, row.last_assignee_id) if row.mode == TaskFlow.Mode.QUEUE
                     else active_member(group, row.manual_distributor_id))
        next_user = next_user or active_member(group, group.owner_id)
    return {"flow": row, "queue": queue, "next": next_user}


def validate(actor, group, mode, workdays, distributor):
    """Проверить настройки; возвращает нормализованные дни и распределителя."""
    if group.deleted_at is not None:
        raise GroupError("group_missing", "group", "Группа не найдена")
    _require_active(group)
    if not access.can_manage_members(actor, group):
        raise GroupError("flow_forbidden", "group", "Настраивать поток может владелец или модератор")
    if mode not in TaskFlow.Mode.values:
        raise GroupError("flow_mode_invalid", "mode", "Выберите режим потока")
    try:
        days = int(workdays)
    except (ValueError, TypeError):
        days = 0
    if isinstance(workdays, bool) or str(days) != str(workdays) or not 1 <= days <= 365:
        raise GroupError("flow_workdays_invalid", "workdays", "Рабочие дни — от 1 до 365")
    try:
        user = active_member(group, distributor) if distributor not in (None, "") else None
    except (ValueError, TypeError, OverflowError):
        user = None
    if (distributor not in (None, "") and user is None) or (mode == TaskFlow.Mode.MANUAL and user is None):
        raise GroupError("flow_distributor_invalid", "distributor", "Выберите действующего участника группы")
    return days, user


def _state(row):
    return {"enabled": row.enabled, "mode": row.mode, "workdays": row.workdays,
            "distributor": row.manual_distributor_id}


def _check_version(row, expected):
    """None — внутренний вызов без формы; пустая строка — потока ещё нет."""
    if expected is None:
        return
    try:
        stamp = parse_datetime(expected) if isinstance(expected, str) and expected else None
    except ValueError:
        stamp = None
    if (row is None and expected == "") or (row is not None and stamp == row.updated_at):
        return
    raise GroupError("flow_stale", "updated_at", "Состояние формы устарело. Обновите страницу.")


@transaction.atomic
def save(actor, group, *, mode, workdays, distributor=None, enabled=True, expected_updated_at=None):
    _advisory(True)
    group = _locked(group.pk)
    days, user = validate(actor, group, mode, workdays, distributor)
    row = TaskFlow.objects.select_for_update().filter(group=group).first()
    _check_version(row, expected_updated_at)
    before = _state(row) if row else {}
    after = {"enabled": bool(enabled), "mode": mode, "workdays": days,
             "distributor": user.pk if user else None}
    if before == after:
        return row
    if row is None:
        row = TaskFlow(group=group)
    row.mode, row.workdays, row.manual_distributor = mode, days, user
    row.enabled, row.updated_by, row.updated_at = bool(enabled), actor, timezone.now()
    row.save()
    action = ("tasks.flow_enabled" if row.enabled and not before.get("enabled")
              else "tasks.flow_disabled" if not row.enabled and before.get("enabled")
              else "tasks.flow_updated")
    audit.record(action, actor=actor, object_type="groups.flow", object_id=row.pk,
                 before=before, after=after)
    return row


@transaction.atomic
def disable(actor, group, *, expected_updated_at=None):
    _advisory(True)
    group = _locked(group.pk)
    _require_active(group)
    if not access.can_manage_members(actor, group):
        raise GroupError("flow_forbidden", "group", "Настраивать поток может владелец или модератор")
    row = TaskFlow.objects.select_for_update().filter(group=group).first()
    _check_version(row, expected_updated_at)
    if row is None or not row.enabled:
        return row
    before = _state(row)
    row.enabled, row.updated_by, row.updated_at = False, actor, timezone.now()
    row.save(update_fields=["enabled", "updated_by", "updated_at"])
    audit.record("tasks.flow_disabled", actor=actor, object_type="groups.flow", object_id=row.pk,
                 before=before, after=_state(row))
    return row


def assign_for_task(group, creator):
    """Внутри транзакции создания, после ключа и строки группы; None — нет назначения."""
    row = TaskFlow.objects.select_for_update().filter(group=group).first()
    if (row is None or not row.enabled or group.archived_at is not None
            or group.deleted_at is not None):
        return None
    candidate = (_next(list(queue_for(group)), row.last_assignee_id)
                 if row.mode == TaskFlow.Mode.QUEUE
                 else active_member(group, row.manual_distributor_id))
    fallback = candidate is None
    candidate = candidate or active_member(group, group.owner_id)
    if candidate is None:
        return None
    row.last_assignee = candidate
    row.save(update_fields=["last_assignee"])
    return candidate, fallback
