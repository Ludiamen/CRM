"""Модели среза 009 «Задачи» (PLAN-009, «Модель данных» → «Приложение `tasks`»).

Восемь таблиц: задача, участник, категория, колонка личного плана, напоминание, комментарий, файл, настройки.
Внешние ключи — только на `core.User` и `core.StoredFile`; узлы структуры и уведомления приходят службами.
Имена ограничений и индексов — CONTRACT-009, 2.1. Номер задачи — `pk`.
"""
import uuid

from django.db import models
from django.db.models import Q

from apps.core.models._util import now

# Типы источника задачи (SPEC-024, FR-1027): запись и комментарий ленты, сообщение чата.
TASK_SOURCE_TYPES = ("feed.post", "feed.comment", "im.message")


class Task(models.Model):
    """Задача: название, описание, срок-дата, постановщик и исполнитель, статус, категория, колонка плана."""

    class Status(models.TextChoices):
        NEW = "new", "Новая"
        IN_PROGRESS = "in_progress", "В работе"
        WAITING = "waiting", "Ждёт"
        DONE = "done", "Готово"

    title = models.CharField("название", max_length=300)
    description = models.TextField("описание", max_length=10_000, blank=True, default="")
    deadline = models.DateField("срок", null=True, blank=True)
    author = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="authored_tasks")
    assignee = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="assigned_tasks")
    status = models.CharField("статус", max_length=16, choices=Status.choices, default=Status.NEW)
    category = models.ForeignKey("tasks.TaskCategory", on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="tasks")
    plan_column = models.ForeignKey("tasks.PlanColumn", on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="tasks")
    created_at = models.DateTimeField(default=now)
    updated_at = models.DateTimeField(default=now)
    completed_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    # Связь с заявкой сервис-деска — номером без внешнего ключа (SPEC-012, FR-776).
    ticket_number = models.PositiveIntegerField("номер заявки", null=True, blank=True)
    # Источник задачи — тип и номер без внешнего ключа (SPEC-024, FR-1027/1035).
    source_type = models.CharField("тип источника", max_length=20, blank=True, default="")
    source_id = models.PositiveIntegerField("номер источника", null=True, blank=True)
    group = models.ForeignKey("groups.Group", on_delete=models.SET_NULL, null=True, blank=True,
                              related_name="tasks")
    collab = models.ForeignKey("collabs.Collab", on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="tasks")
    planned_minutes = models.PositiveIntegerField("плановые трудозатраты, минут", null=True, blank=True)
    tracking_enabled = models.BooleanField("учитывать время", default=True)
    parent = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="subtasks")

    class Meta:
        default_permissions = ()
        indexes = [
            models.Index(fields=["assignee", "status"], name="tasks_task_assignee_status"),
            models.Index(fields=["deadline"], name="tasks_task_deadline"),
            models.Index(fields=["author"], name="tasks_task_author"),
            models.Index(fields=["plan_column"], name="tasks_task_plan_column"),
            models.Index(fields=["category"], name="tasks_task_category"),
            models.Index(fields=["deleted_at"], name="tasks_task_deleted_at"),
            models.Index(fields=["ticket_number", "deleted_at"], name="tasks_task_ticket_number"),
            models.Index(fields=["group", "status"], name="tasks_task_group_status"),
            models.Index(fields=["collab", "status"], name="tasks_task_collab_status"),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(ticket_number__isnull=True) | Q(ticket_number__gt=0),
                                   name="tasks_task_ticket_number_positive"),
            models.CheckConstraint(
                condition=Q(planned_minutes__isnull=True)
                | (Q(planned_minutes__gte=0) & Q(planned_minutes__lte=60000)),
                name="tasks_time_plan_range"),
            models.CheckConstraint(
                condition=Q(source_type="", source_id__isnull=True)
                | (Q(source_type__in=TASK_SOURCE_TYPES) & Q(source_id__isnull=False) & Q(source_id__gt=0)),
                name="tasks_source_pair_chk"),
            models.CheckConstraint(
                condition=Q(group__isnull=True) | Q(collab__isnull=True),
                name="tasks_task_scope_chk"),
        ]

    def __str__(self):
        return f"#{self.pk} {self.title}"


class TaskLink(models.Model):
    """Направленная связь задачи с предшественником; даты задач не пересчитывает."""

    class Type(models.TextChoices):
        START_START = "ss", "Начало ↔ Начало"
        START_FINISH = "sf", "Начало → Завершение"
        FINISH_START = "fs", "Завершение → Начало"
        FINISH_FINISH = "ff", "Завершение ↔ Завершение"

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="outgoing_links")
    depends_on = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="incoming_links")
    type = models.CharField("тип", max_length=2, choices=Type.choices, default=Type.FINISH_START)
    created_by = models.ForeignKey("core.User", on_delete=models.PROTECT)
    created_at = models.DateTimeField(default=now)

    class Meta:
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=["task", "depends_on"], name="tasks_link_pair_uniq"),
            models.CheckConstraint(condition=~Q(task=models.F("depends_on")), name="tasks_link_not_self"),
            models.CheckConstraint(condition=Q(type__in=["ss", "sf", "fs", "ff"]),
                                   name="tasks_link_type_valid"),
        ]
        indexes = [
            models.Index(fields=["depends_on"], name="tasks_link_depends_on"),
            models.Index(fields=["task"], name="tasks_link_task"),
        ]


class TaskChecklist(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="checklists")
    title = models.CharField("название", max_length=300)

    class Meta:
        default_permissions = ()


class TaskChecklistItem(models.Model):
    checklist = models.ForeignKey(TaskChecklist, on_delete=models.CASCADE, related_name="items")
    title = models.CharField("название", max_length=300)
    done = models.BooleanField("выполнен", default=False)

    class Meta:
        default_permissions = ()
        ordering = ("pk",)


class TaskMember(models.Model):
    """Соисполнитель или наблюдатель задачи; исполнитель хранится в `Task.assignee`."""

    class Role(models.TextChoices):
        COEXECUTOR = "coexecutor", "соисполнитель"
        OBSERVER = "observer", "наблюдатель"

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="members")
    user = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="task_memberships")
    role = models.CharField("роль", max_length=16, choices=Role.choices, default=Role.COEXECUTOR)

    class Meta:
        default_permissions = ()
        constraints = [models.UniqueConstraint(fields=["task", "user"], name="tasks_member_task_user_uniq")]
        indexes = [models.Index(fields=["user"], name="tasks_member_user")]


class TaskCategory(models.Model):
    """Категория задач: стабильный ключ фиксированного справочника (SPEC-046/категории)."""

    class Key(models.TextChoices):
        SYSTEMS = "systems", "1С и другие ИС"
        WORKPLACE = "workplace", "Рабочие места и техника"
        INFRA = "infra", "Серверы и сети"
        TELECOM = "telecom", "Связь и ГЛОНАСС"
        SECURITY = "security", "Доступы и ИБ"
        FINANCE = "finance", "Закупки и бюджет"
        REPORTING = "reporting", "Отчётность и аналитика"
        MANAGEMENT = "management", "Управление отделом"

    key = models.CharField("ключ", max_length=32, choices=Key.choices, unique=True, null=True, blank=True)
    title = models.CharField("название", max_length=100, unique=True)
    position = models.PositiveIntegerField("порядок", default=0)

    class Meta:
        default_permissions = ()
        ordering = ["position", "pk"]
        indexes = [models.Index(fields=["position"], name="tasks_category_position")]

    def __str__(self):
        return self.title


class TaskTemplate(models.Model):
    owner = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="task_templates")
    title = models.CharField("название", max_length=300)
    description = models.TextField("описание", max_length=10_000, blank=True, default="")
    assignee = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="assigned_task_templates")
    category = models.ForeignKey(TaskCategory, on_delete=models.SET_NULL, null=True, blank=True)
    checklist_data = models.JSONField(default=list, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    group = models.ForeignKey("groups.Group", on_delete=models.SET_NULL, null=True, blank=True,
                              related_name="task_templates")

    class Meta:
        default_permissions = ()
        indexes = [
            models.Index(fields=["owner", "deleted_at"], name="tasks_template_owner_deleted"),
            models.Index(fields=["group"], name="tasks_template_group"),
        ]


class TaskTemplateMember(models.Model):
    template = models.ForeignKey(TaskTemplate, on_delete=models.CASCADE, related_name="members")
    user = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="task_template_memberships")

    class Meta:
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=["template", "user"], name="tasks_template_member_unique"),
        ]


class TaskTemplateSchedule(models.Model):
    class State(models.TextChoices):
        ACTIVE = "active", "Включено"
        PAUSED = "paused", "Приостановлено"
        FINISHED = "finished", "Завершено"

    template = models.OneToOneField(TaskTemplate, on_delete=models.CASCADE, related_name="schedule")
    rule_data = models.JSONField()
    state = models.CharField(max_length=8, choices=State.choices)
    enabled_since = models.DateTimeField()
    processed_at = models.DateTimeField(null=True, blank=True)
    next_run_at = models.DateTimeField(null=True, blank=True)
    retry_not_before = models.DateTimeField(null=True, blank=True)
    success_count = models.PositiveIntegerField(default=0)
    pause_reason = models.CharField(max_length=48, blank=True, default="")

    class Meta:
        default_permissions = ()
        indexes = [models.Index(fields=["state", "next_run_at"], name="tasks_schedule_next")]


class TaskTemplateRun(models.Model):
    class Result(models.TextChoices):
        CREATED = "created", "Создана задача"
        DENIED = "denied", "Запуск приостановлен"

    schedule = models.ForeignKey(TaskTemplateSchedule, on_delete=models.CASCADE, related_name="runs")
    scheduled_at = models.DateTimeField()
    result = models.CharField(max_length=8, choices=Result.choices)
    task = models.ForeignKey(Task, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    reason = models.CharField(max_length=48, blank=True, default="")

    class Meta:
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=["schedule", "scheduled_at"], name="tasks_template_run_unique"),
        ]


class PlanColumn(models.Model):
    """Личная колонка «Моего плана» сотрудника."""

    user = models.ForeignKey("core.User", on_delete=models.CASCADE, related_name="task_plan_columns")
    title = models.CharField("название", max_length=100)
    position = models.PositiveIntegerField("порядок", default=0)

    class Meta:
        default_permissions = ()
        ordering = ["position", "pk"]
        constraints = [models.UniqueConstraint(fields=["user", "title"], name="tasks_plan_user_title_uniq")]
        indexes = [models.Index(fields=["user", "position"], name="tasks_plan_user_position")]

    def __str__(self):
        return f"{self.user_id}: {self.title}"


class TaskReminder(models.Model):
    """Напоминание о задаче: автоматическое (`auto*`) или ручное, со своим моментом."""

    class Kind(models.TextChoices):
        AUTO_SOON = "auto_soon", "скоро просрочена"
        AUTO_DUE = "auto_due", "срок наступил"
        AUTO_OVERDUE = "auto_overdue", "просрочена"
        MANUAL = "manual", "ручное"

    class State(models.TextChoices):
        PENDING = "pending", "ждёт"
        SENT = "sent", "отправлено"
        CANCELLED = "cancelled", "отменено"

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="reminders")
    user = models.ForeignKey("core.User", on_delete=models.CASCADE, related_name="task_reminders")
    kind = models.CharField("вид", max_length=16, choices=Kind.choices)
    moment = models.DateTimeField("момент")
    days = models.PositiveSmallIntegerField("за N рабочих дней", null=True, blank=True)
    state = models.CharField("состояние", max_length=16, choices=State.choices, default=State.PENDING)
    postponed_to = models.DateTimeField("отложено до", null=True, blank=True)
    created_at = models.DateTimeField(default=now)

    class Meta:
        default_permissions = ()
        indexes = [models.Index(fields=["state", "moment"], name="tasks_reminder_state_moment")]
        constraints = [
            models.UniqueConstraint(
                fields=["task", "user", "kind"],
                condition=Q(kind__startswith="auto") & ~Q(state="cancelled"),
                name="tasks_reminder_auto_uniq",
            ),
        ]


class TaskComment(models.Model):
    """Комментарий карточки: своя модель (правка и мягкое удаление), не `core.Comment`."""

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="task_comments")
    text = models.TextField("текст", max_length=10_000)
    created_at = models.DateTimeField(default=now)
    edited_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        default_permissions = ()
        ordering = ["created_at", "pk"]
        indexes = [models.Index(fields=["task", "created_at"], name="tasks_comment_task_created")]


class TaskFile(models.Model):
    """Вложение задачи или комментария; строка `core.StoredFile` — назначение `task`. Номер — UUID."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="files")
    comment = models.ForeignKey(TaskComment, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="files")
    file = models.OneToOneField("core.StoredFile", on_delete=models.PROTECT, related_name="task_file")
    name = models.CharField("имя", max_length=255)
    uploaded_by = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="task_files")
    created_at = models.DateTimeField(default=now)

    class Meta:
        default_permissions = ()
        indexes = [
            models.Index(fields=["task"], name="tasks_file_task"),
            models.Index(fields=["comment"], name="tasks_file_comment"),
        ]


class TaskSettings(models.Model):
    """Настройки задач: срок хранения (одна строка `pk=1`)."""

    retention_years = models.PositiveSmallIntegerField("срок хранения, лет", default=3)
    updated_at = models.DateTimeField(null=True, blank=True)
    updated_by = models.ForeignKey("core.User", on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+")

    class Meta:
        default_permissions = ()


class TimeEntry(models.Model):
    """Запись времени: ручная строка или закрытый/активный таймер."""

    class Source(models.TextChoices):
        TIMER = "timer", "Таймер"
        MANUAL = "manual", "Вручную"

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="time_entries")
    user = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="time_entries")
    source = models.CharField("способ", max_length=8, choices=Source.choices)
    work_date = models.DateField("дата")
    minutes = models.PositiveIntegerField("минуты", null=True, blank=True)
    note = models.CharField("заметка", max_length=500, blank=True, default="")
    started_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    token = models.UUIDField(null=True, blank=True)

    class Meta:
        default_permissions = ()
        indexes = [
            models.Index(fields=["task", "work_date"], name="tasks_time_task_date"),
            models.Index(fields=["user", "ended_at"], name="tasks_time_user_end"),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(source__in=["timer", "manual"]),
                                   name="tasks_time_source_valid"),
            models.CheckConstraint(
                condition=(~Q(source="manual")
                           | (Q(started_at__isnull=True) & Q(ended_at__isnull=False)
                              & Q(minutes__isnull=False) & Q(minutes__gte=1) & Q(minutes__lte=1440)
                              & Q(token__isnull=True))),
                name="tasks_time_manual_shape"),
            models.CheckConstraint(
                condition=(~Q(source="timer") | Q(ended_at__isnull=False)
                           | (Q(started_at__isnull=False) & Q(minutes__isnull=True)
                              & Q(token__isnull=False))),
                name="tasks_time_timer_active"),
            models.CheckConstraint(
                condition=(~Q(source="timer") | Q(ended_at__isnull=True)
                           | (Q(started_at__isnull=False) & Q(ended_at__gt=models.F("started_at"))
                              & Q(minutes__isnull=False) & Q(minutes__gte=1)
                              & Q(token__isnull=False))),
                name="tasks_time_timer_closed"),
            models.UniqueConstraint(
                fields=["user"], condition=Q(source="timer", ended_at__isnull=True),
                name="tasks_time_active_user_uniq"),
        ]


class TimerSlot(models.Model):
    """Слот таймера сотрудника: версия, активная запись и последний закрытый токен."""

    user = models.OneToOneField("core.User", on_delete=models.CASCADE, related_name="timer_slot")
    version = models.PositiveIntegerField(default=0)
    active_entry = models.ForeignKey(TimeEntry, on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name="+")
    last_token = models.UUIDField(null=True, blank=True)
    last_closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        default_permissions = ()


class TimeClosureRequest(models.Model):
    """Заявка на закрытие таймера по моменту отзыва доступа."""

    timer = models.ForeignKey(TimeEntry, on_delete=models.CASCADE, related_name="closure_requests")
    token = models.UUIDField()
    user = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="time_closure_requests")
    revoked_at = models.DateTimeField()
    created_at = models.DateTimeField(default=now)

    class Meta:
        default_permissions = ()
