"""Настройка расписаний личных шаблонов и обработка плановых запусков."""
import logging
from dataclasses import asdict
from datetime import date, time, timedelta
from zoneinfo import ZoneInfo

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.services import audit
from apps.tasks.models import TaskTemplateRun, TaskTemplateSchedule

from . import templates
from .errors import TasksError
from .template_recurrence import Rule, latest_due, next_due

MOSCOW = ZoneInfo("Europe/Moscow")
RETRY_DELAY = timedelta(minutes=5)
LOGGER = logging.getLogger("apps.tasks.templates")


def _now():
    return timezone.now()


def rule_of(schedule):
    """Правило из сохранённого снимка расписания."""
    data = dict(schedule.rule_data)
    data["start_date"] = date.fromisoformat(data["start_date"])
    data["at"] = time.fromisoformat(data["at"])
    if data["end_date"] is not None:
        data["end_date"] = date.fromisoformat(data["end_date"])
    return Rule(**data)


def _rule_data(rule):
    data = asdict(rule)
    data["start_date"] = rule.start_date.isoformat()
    data["at"] = rule.at.isoformat()
    data["end_date"] = rule.end_date.isoformat() if rule.end_date is not None else None
    data["weekdays"] = list(rule.weekdays)
    return data


def _schedule_locked(actor, template_id):
    template = templates.get_template(actor, template_id, lock=True)
    schedule = TaskTemplateSchedule.objects.select_for_update().filter(template=template).first()
    return template, schedule


def _next(schedule, rule, after):
    if rule.max_runs is not None and schedule.success_count >= rule.max_runs:
        return None
    return next_due(rule, after=after)


def _enable(schedule, rule, now):
    """Включить расписание с будущих моментов, не догоняя паузу."""
    schedule.enabled_since = now
    after = max(now, schedule.processed_at) if schedule.processed_at is not None else now
    schedule.next_run_at = _next(schedule, rule, after)
    schedule.state = (TaskTemplateSchedule.State.ACTIVE if schedule.next_run_at is not None
                      else TaskTemplateSchedule.State.FINISHED)
    schedule.retry_not_before = None
    schedule.pause_reason = ""


@transaction.atomic
def save_schedule(actor, template_id, *, rule):
    template, schedule = _schedule_locked(actor, template_id)
    if schedule is None:
        schedule = TaskTemplateSchedule(template=template)
    schedule.rule_data = _rule_data(rule)
    _enable(schedule, rule, _now())
    schedule.save()
    _audit(actor, schedule, "tasks.template_schedule_saved", state=schedule.state)
    return schedule


@transaction.atomic
def pause_schedule(actor, template_id):
    _, schedule = _schedule_locked(actor, template_id)
    if schedule is None:
        raise TasksError("template_schedule_missing")
    if schedule.state == TaskTemplateSchedule.State.ACTIVE:
        schedule.state = TaskTemplateSchedule.State.PAUSED
        schedule.next_run_at = None
        schedule.retry_not_before = None
        schedule.pause_reason = ""
        schedule.save(update_fields=["state", "next_run_at", "retry_not_before", "pause_reason"])
        _audit(actor, schedule, "tasks.template_schedule_paused", state=schedule.state)
    return schedule


@transaction.atomic
def resume_schedule(actor, template_id):
    _, schedule = _schedule_locked(actor, template_id)
    if schedule is None:
        raise TasksError("template_schedule_missing")
    if schedule.state == TaskTemplateSchedule.State.PAUSED:
        _enable(schedule, rule_of(schedule), _now())
        schedule.save()
        _audit(actor, schedule, "tasks.template_schedule_resumed", state=schedule.state)
    return schedule


def _audit(actor, schedule, action, **after):
    audit.record(action, actor=actor, object_type="tasks.template_schedule", object_id=schedule.pk, after=after)


def _deny(owner, schedule, planned, reason):
    """Постоянный отказ: пауза, запись в историю и журнал, задачи нет."""
    schedule.state = TaskTemplateSchedule.State.PAUSED
    schedule.next_run_at = None
    schedule.retry_not_before = None
    schedule.pause_reason = reason
    schedule.save(update_fields=["state", "next_run_at", "retry_not_before", "pause_reason"])
    TaskTemplateRun.objects.get_or_create(schedule=schedule, scheduled_at=planned, result="denied",
                                         defaults={"reason": reason})
    _audit(None, schedule, "tasks.template_run_denied", reason=reason)


def _create(owner, template, schedule, due, rule):
    from . import tasks as task_service

    deadline = None
    if rule.deadline_days is not None:
        deadline = due.astimezone(MOSCOW).date() + timedelta(days=rule.deadline_days)
    members = [row.user for row in template.members.order_by("pk").select_related("user")]
    task = task_service.create(owner, title=template.title, description=template.description,
                               deadline=deadline, assignee=template.assignee, members=members,
                               category=template.category, suppress_notification=True,
                                past_deadline_ok=True, group=template.group_id)
    templates.copy_checklists(owner, task, template.checklist_data)
    TaskTemplateRun.objects.create(schedule=schedule, scheduled_at=due, result="created", task=task)
    return task


def _run_one(schedule_id, now):
    """Ключ групп до строк; шаблон блокируется раньше расписания."""
    from apps.tasks import tasks as jobs
    from apps.tasks.services import notify_rules

    template_id = (TaskTemplateSchedule.objects.filter(pk=schedule_id)
                   .values_list("template_id", flat=True).first())
    if template_id is None:
        return 0
    with transaction.atomic():
        # Удерживается внешней транзакцией и при откате экземпляра:
        # архив/состав не вклинятся между созданием и копированием чек-листов.
        templates.access.lock_groups_read()
        template = templates.TaskTemplate.objects.select_for_update().filter(pk=template_id).first()
        schedule = TaskTemplateSchedule.objects.select_for_update().filter(pk=schedule_id).first()
        if template is None or schedule is None or schedule.state != TaskTemplateSchedule.State.ACTIVE:
            return 0
        if schedule.retry_not_before is not None and schedule.retry_not_before > now:
            return 0
        planned = schedule.next_run_at
        if planned is None or planned > now:
            return 0
        rule = rule_of(schedule)
        owner = template.owner
        if template.deleted_at is not None:
            schedule.state = TaskTemplateSchedule.State.FINISHED
            schedule.next_run_at = None
            schedule.save(update_fields=["state", "next_run_at"])
            return 0
        cursor = schedule.processed_at or schedule.enabled_since
        due = latest_due(rule, after=cursor, now=now)
        if due is None:
            # Нет момента после курсора: поправить указатель, не наказывая владельца паузой.
            schedule.next_run_at = _next(schedule, rule, cursor)
            if schedule.next_run_at is None:
                schedule.state = TaskTemplateSchedule.State.FINISHED
            schedule.save(update_fields=["next_run_at", "state"])
            return 0
        if not templates._can_use(owner):
            _deny(owner, schedule, due, "template_forbidden")
            return 0
        try:
            with transaction.atomic():
                group = templates.tasks._group_for(owner, template.group_id, lock=True)
                flow_enabled = False
                if group is not None:
                    from apps.groups.services import flow as group_flow

                    flow = group_flow.settings_for(group)["flow"]
                    flow_enabled = flow is not None and flow.enabled
                if not flow_enabled and template.assignee.state == "dismissed":
                    raise TasksError("assignee_dismissed", "assignee")
                task = _create(owner, template, schedule, due, rule)
                schedule.processed_at = due
                schedule.success_count += 1
                schedule.retry_not_before = None
                schedule.next_run_at = _next(schedule, rule, due)
                if schedule.next_run_at is None:
                    schedule.state = TaskTemplateSchedule.State.FINISHED
                schedule.save(update_fields=["processed_at", "success_count", "retry_not_before",
                                             "next_run_at", "state"])
                audit.record("tasks.template_run_created", actor=None, object_type="tasks.template_run",
                             object_id=task.pk, after={"task": task.pk})
        except TasksError as exc:
            # atomic откатывает БД, но не значения полей Python-экземпляра.
            schedule.refresh_from_db()
            _deny(owner, schedule, due, exc.code)
            return 0
        transaction.on_commit(lambda: jobs.notify(
            task, "tasks.assigned", [user for user in notify_rules.targets(task, "assigned")
                                     if user.pk != owner.pk]))
        if task.flow_fallback:
            # После успешного savepoint, при откате внешней транзакции callback
            # отбрасывается: https://docs.djangoproject.com/en/5.2/topics/db/transactions/#savepoints
            transaction.on_commit(lambda: jobs.notify(task, "tasks.flow_no_assignee", [group.owner]))
        return 1


def run_due(now=None, *, limit=50):
    """Обработать наступившие расписания; вернуть число созданных задач."""
    now = now or _now()
    schedule_ids = list(
        TaskTemplateSchedule.objects.filter(state=TaskTemplateSchedule.State.ACTIVE, next_run_at__lte=now)
        .filter(Q(retry_not_before__isnull=True) | Q(retry_not_before__lte=now))
        .order_by("next_run_at", "pk").values_list("pk", flat=True)[:limit]
    )
    created = 0
    for schedule_id in schedule_ids:
        try:
            created += _run_one(schedule_id, now)
        except Exception:  # noqa: BLE001 — сбой одного расписания не останавливает остальные
            LOGGER.exception("Ошибка планового запуска %s", schedule_id)
            with transaction.atomic():
                schedule = TaskTemplateSchedule.objects.select_for_update().filter(pk=schedule_id).first()
                if schedule is not None:
                    schedule.retry_not_before = now + RETRY_DELAY
                    schedule.save(update_fields=["retry_not_before"])
    return created
