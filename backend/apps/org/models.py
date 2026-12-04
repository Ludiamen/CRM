"""Модели оргструктуры: Unit, Membership, UnitRole, WorkCalendar, CalendarYear, SpecialDay, CalendarUpload, StaffImport (PLAN-002, «Где живёт код»)."""
from datetime import time

from django.db import models
from django.db.models import Q, Value

from apps.core.models._util import now


def default_work_weekdays():
    """Рабочие дни по умолчанию: понедельник — пятница (0 — понедельник)."""
    return [0, 1, 2, 3, 4]


class Unit(models.Model):
    """Узел структуры: отдел или команда; дерево на материализованном пути (FR-101…107)."""

    class Kind(models.TextChoices):
        DEPARTMENT = "department", "отдел"
        TEAM = "team", "команда"

    kind = models.CharField("вид", max_length=20, choices=Kind.choices)
    name = models.CharField("название", max_length=150)
    name_key = models.CharField("название для сравнения", max_length=150)
    description = models.TextField("описание", blank=True)
    parent = models.ForeignKey(
        "self", verbose_name="родитель", on_delete=models.PROTECT, null=True, blank=True, related_name="children")
    is_root = models.BooleanField("корень", default=False)
    path = models.TextField("путь", db_collation="C")
    depth = models.PositiveIntegerField("глубина")
    created_at = models.DateTimeField("создан", default=now)

    class Meta:
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=["parent", "name_key"], name="org_unit_parent_name_key_uniq"),
            models.UniqueConstraint(fields=["is_root"], condition=Q(is_root=True), name="org_unit_single_root"),
            models.CheckConstraint(
                condition=Q(is_root=True, parent__isnull=True) | Q(is_root=False, parent__isnull=False),
                name="org_unit_root_has_no_parent"),
        ]
        indexes = [models.Index(fields=["path"], name="org_unit_path_like", opclasses=["text_pattern_ops"])]


class Membership(models.Model):
    """Членство сотрудника в узле с пометкой руководителя или заместителя (FR-110…114)."""

    class Mark(models.TextChoices):
        NONE = "", "нет"
        HEAD = "head", "руководитель"
        DEPUTY = "deputy", "заместитель"

    user = models.ForeignKey("core.User", verbose_name="сотрудник", on_delete=models.PROTECT, related_name="memberships")
    unit = models.ForeignKey(Unit, verbose_name="узел", on_delete=models.PROTECT, related_name="memberships")
    mark = models.CharField("пометка", max_length=10, choices=Mark.choices, blank=True, default="")
    created_at = models.DateTimeField("создано", default=now)
    created_by = models.ForeignKey("core.User", verbose_name="кем создано", on_delete=models.PROTECT, related_name="+")

    class Meta:
        default_permissions = ()
        constraints = [models.UniqueConstraint(fields=["user", "unit"], name="org_membership_user_unit_uniq")]


class UnitRole(models.Model):
    """Роль узла: даётся всем участникам узла (FR-120, FR-121)."""

    unit = models.ForeignKey(Unit, verbose_name="узел", on_delete=models.CASCADE, related_name="unit_roles")
    role = models.ForeignKey("core.Role", verbose_name="роль", on_delete=models.PROTECT, related_name="unit_roles")

    class Meta:
        default_permissions = ()
        constraints = [models.UniqueConstraint(fields=["unit", "role"], name="org_unitrole_unit_role_uniq")]


class WorkCalendar(models.Model):
    """Одна строка: рабочие дни недели и границы рабочего дня (FR-143)."""

    work_weekdays = models.JSONField("рабочие дни недели", default=default_work_weekdays)
    day_start = models.TimeField("начало рабочего дня", default=time(9, 0))
    day_end = models.TimeField("конец рабочего дня", default=time(18, 0))
    updated_at = models.DateTimeField("изменён", default=now)

    class Meta:
        default_permissions = ()
        # вторую строку не даёт уникальный индекс по константе (дополнение 28)
        constraints = [models.UniqueConstraint(Value(1), name="org_workcalendar_single_row")]


class CalendarYear(models.Model):
    """Год, для которого загружен производственный календарь (FR-145, FR-146)."""

    year = models.PositiveIntegerField("год", unique=True)
    loaded_at = models.DateTimeField("загружен", default=now)
    loaded_by = models.ForeignKey("core.User", verbose_name="кем загружен", on_delete=models.PROTECT, related_name="+")
    file_name = models.CharField("имя файла", max_length=255)
    totals = models.JSONField("итоги", default=dict)

    class Meta:
        default_permissions = ()


class SpecialDay(models.Model):
    """Особый день календаря: праздник, перенос, сокращённый день (FR-144, FR-145)."""

    class Kind(models.TextChoices):
        HOLIDAY = "holiday", "праздник"
        DAY_OFF = "day_off", "перенесённый выходной"
        WORKDAY = "workday", "перенесённый рабочий день"
        SHORT = "short", "сокращённый"

    class Origin(models.TextChoices):
        FILE = "file", "из файла"
        MANUAL = "manual", "вручную"

    date = models.DateField("дата", unique=True)
    kind = models.CharField("вид", max_length=20, choices=Kind.choices)
    origin = models.CharField("происхождение", max_length=20, choices=Origin.choices)
    changed_by = models.ForeignKey("core.User", verbose_name="кем изменён", on_delete=models.PROTECT, related_name="+")
    changed_at = models.DateTimeField("изменён", default=now)

    class Meta:
        default_permissions = ()


class CalendarUpload(models.Model):
    """Предпросмотр загрузки календаря; неподтверждённый стирается через сутки (FR-145)."""

    class State(models.TextChoices):
        PREVIEW = "preview", "предпросмотр"
        APPLIED = "applied", "применён"

    year = models.PositiveIntegerField("год")
    file_name = models.CharField("имя файла", max_length=255)
    days = models.JSONField("дни", default=list)
    totals = models.JSONField("итоги", default=dict)
    created_by = models.ForeignKey("core.User", verbose_name="кем создан", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField("создан", default=now)
    state = models.CharField("состояние", max_length=20, choices=State.choices, default=State.PREVIEW)

    class Meta:
        default_permissions = ()


class StaffImport(models.Model):
    """Загрузка сотрудников из файла: предпросмотр и итог (FR-136…142)."""

    class FileFormat(models.TextChoices):
        CSV = "csv", "CSV"
        XLSX = "xlsx", "XLSX"

    class State(models.TextChoices):
        PREVIEW = "preview", "предпросмотр"
        DONE = "done", "выполнена"

    created_by = models.ForeignKey("core.User", verbose_name="кем создана", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField("создана", default=now)
    file_name = models.CharField("имя файла", max_length=255)
    file_format = models.CharField("формат файла", max_length=10, choices=FileFormat.choices)
    state = models.CharField("состояние", max_length=20, choices=State.choices, default=State.PREVIEW)
    send_invites = models.BooleanField("отправить приглашения", default=False)
    rows = models.JSONField("строки", default=list)
    summary = models.JSONField("итоги", default=dict)

    class Meta:
        default_permissions = ()


class AbsenceType(models.Model):
    """Тип отсутствия: пользовательский или системный (SPEC-025, FR-1037)."""

    code = models.SlugField("код", max_length=32, unique=True)
    title = models.CharField("название", max_length=64)
    order = models.PositiveSmallIntegerField("порядок", default=0)
    active = models.BooleanField("активен", default=True)
    requires_approval = models.BooleanField("требует согласования", default=False)
    system = models.BooleanField("системный", default=False)
    created_at = models.DateTimeField("создан", default=now)
    updated_at = models.DateTimeField("изменён", default=now)

    class Meta:
        default_permissions = ()
        ordering = ["order", "pk"]
        verbose_name = "тип отсутствия"
        verbose_name_plural = "типы отсутствий"

    def __str__(self) -> str:
        return self.title


class AbsenceSettings(models.Model):
    """Одна строка настроек сроков хранения отсутствий (FR-1053)."""

    reason_retention_months = models.PositiveSmallIntegerField("срок причины, месяцев", default=12)
    history_retention_months = models.PositiveSmallIntegerField("срок истории, месяцев", default=36)
    legacy_migrated_at = models.DateTimeField("старые отметки перенесены", null=True, blank=True)
    updated_at = models.DateTimeField("изменены", default=now)
    updated_by = models.ForeignKey("core.User", verbose_name="кем изменены", on_delete=models.SET_NULL,
                                   null=True, blank=True, related_name="+")

    class Meta:
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(Value(1), name="org_absencesettings_single_row"),
            models.CheckConstraint(
                condition=Q(reason_retention_months__gte=1, reason_retention_months__lte=120),
                name="org_absencesettings_reason_range"),
            models.CheckConstraint(
                condition=Q(history_retention_months__gte=12, history_retention_months__lte=120),
                name="org_absencesettings_history_range"),
        ]
        verbose_name = "настройки отсутствий"
        verbose_name_plural = "настройки отсутствий"


class Absence(models.Model):
    """Отсутствие сотрудника: заявка, согласование, занятость (SPEC-025, FR-1038…FR-1049)."""

    class State(models.TextChoices):
        PENDING = "pending", "на согласовании"
        APPROVED = "approved", "согласовано"
        REJECTED = "rejected", "отклонено"
        CANCELLED = "cancelled", "отменено"

    class LegacyStage(models.TextChoices):
        PRELIMINARY = "preliminary", "предварительная копия"
        FINAL = "final", "финальная сверка"

    user = models.ForeignKey("core.User", verbose_name="сотрудник", on_delete=models.PROTECT, related_name="absences")
    type = models.ForeignKey(AbsenceType, verbose_name="тип", on_delete=models.PROTECT, related_name="absences")
    start_date = models.DateField("начало")
    end_date = models.DateField("окончание")
    state = models.CharField("состояние", max_length=16, choices=State.choices, default=State.PENDING)
    author = models.ForeignKey("core.User", verbose_name="автор", on_delete=models.PROTECT,
                               null=True, blank=True, related_name="+")
    reason = models.CharField("причина", max_length=500, blank=True, default="")
    approver = models.ForeignKey("core.User", verbose_name="согласующий", on_delete=models.SET_NULL,
                                 null=True, blank=True, related_name="+")
    decided_at = models.DateTimeField("решено", null=True, blank=True)
    decision_comment = models.CharField("комментарий решения", max_length=500, blank=True, default="")
    version = models.PositiveIntegerField("версия", default=1)
    migrated = models.BooleanField("перенесено", default=False)
    migrated_from_at = models.DateTimeField("старая отметка", null=True, blank=True)
    legacy_stage = models.CharField("стадия переноса", max_length=16, choices=LegacyStage.choices,
                                    null=True, blank=True)
    release_applied_at = models.DateTimeField("заявки возвращены", null=True, blank=True)
    release_epoch = models.PositiveIntegerField("эпоха возврата", default=1)
    release_applied_epoch = models.PositiveIntegerField("эпоха возврата выполнена", null=True, blank=True)
    created_at = models.DateTimeField("создано", default=now)
    updated_at = models.DateTimeField("изменено", default=now)

    class Meta:
        default_permissions = ()
        ordering = ["start_date", "pk"]
        verbose_name = "отсутствие"
        verbose_name_plural = "отсутствия"
        indexes = [
            models.Index(fields=["user", "start_date", "end_date"], name="org_absence_user_dates"),
            models.Index(fields=["state", "end_date"], name="org_absence_state_end"),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(end_date__gte=models.F("start_date")),
                                   name="org_absence_dates_order"),
            models.CheckConstraint(condition=Q(state__in=("pending", "approved", "rejected", "cancelled")),
                                   name="org_absence_state"),
            models.CheckConstraint(
                condition=Q(legacy_stage__isnull=True) | Q(legacy_stage__in=("preliminary", "final")),
                name="org_absence_legacy_stage"),
        ]

    def __str__(self) -> str:
        return f"{self.user_id}: {self.start_date}–{self.end_date}"


class AbsenceReleaseTicket(models.Model):
    """Прогресс возврата заявок конкретной эпохи отсутствия (SPEC-025, FR-1048)."""

    class Outcome(models.TextChoices):
        RETURNED = "returned", "возвращена"
        SKIPPED = "skipped", "пропущена"

    absence = models.ForeignKey(Absence, verbose_name="отсутствие", on_delete=models.CASCADE,
                                related_name="release_tickets")
    epoch = models.PositiveIntegerField("эпоха")
    ticket_id = models.PositiveBigIntegerField("заявка")
    outcome = models.CharField("исход", max_length=16, choices=Outcome.choices)
    processed_at = models.DateTimeField("обработана", default=now)

    class Meta:
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=["absence", "epoch", "ticket_id"],
                                    name="org_absencerelease_absence_epoch_ticket_uniq"),
        ]
        verbose_name = "возврат заявки"
        verbose_name_plural = "возвраты заявки"


class WorkReport(models.Model):
    """Недельный рабочий отчёт сотрудника (SPEC-026, FR-1059…FR-1070)."""

    class State(models.TextChoices):
        SUBMITTED = "submitted", "сдан"
        CONFIRMED = "confirmed", "подтверждён"

    class Rating(models.TextChoices):
        POSITIVE = "positive", "положительная"
        NEGATIVE = "negative", "отрицательная"
        NONE = "none", "без оценки"

    author = models.ForeignKey("core.User", verbose_name="автор", on_delete=models.PROTECT,
                               related_name="work_reports")
    week_start = models.DateField("начало недели")
    week_end_exclusive = models.DateField("следующий понедельник")
    text = models.TextField("текст")
    plans = models.TextField("планы", blank=True, default="")
    state = models.CharField("состояние", max_length=16, choices=State.choices, default=State.SUBMITTED)
    submitted_at = models.DateTimeField("сдан", default=now)
    is_late = models.BooleanField("с опозданием", default=False)
    confirmer = models.ForeignKey("core.User", verbose_name="подтвердил", on_delete=models.SET_NULL,
                                  null=True, blank=True, related_name="+")
    confirmed_at = models.DateTimeField("подтверждён", null=True, blank=True)
    rating = models.CharField("оценка", max_length=16, choices=Rating.choices, default=Rating.NONE)
    comment = models.CharField("комментарий", max_length=500, blank=True, default="")
    version = models.PositiveIntegerField("версия", default=1)
    text_cleared_at = models.DateTimeField("текст очищен", null=True, blank=True)
    created_at = models.DateTimeField("создан", default=now)
    updated_at = models.DateTimeField("изменён", default=now)

    class Meta:
        default_permissions = ()
        ordering = ["-week_start", "-pk"]
        verbose_name = "рабочий отчёт"
        verbose_name_plural = "рабочие отчёты"
        constraints = [
            models.UniqueConstraint(fields=["author", "week_start"], name="org_workreport_author_week_uniq"),
            models.CheckConstraint(condition=Q(week_end_exclusive__gt=models.F("week_start")),
                                   name="org_workreport_week_order"),
            models.CheckConstraint(condition=Q(state__in=("submitted", "confirmed")), name="org_workreport_state"),
            models.CheckConstraint(condition=Q(rating__in=("positive", "negative", "none")),
                                   name="org_workreport_rating"),
        ]
        indexes = [
            models.Index(fields=["author", "-week_start"], name="org_workreport_author_week"),
            models.Index(fields=["state", "week_end_exclusive"], name="org_workreport_state_week"),
            models.Index(fields=["week_end_exclusive", "text_cleared_at"], name="org_workreport_week_cleared"),
        ]

    def __str__(self) -> str:
        return f"{self.author_id}: {self.week_start}"


class WorkReportRecipient(models.Model):
    """Снимок получателя отчёта на первую сдачу (SPEC-026, FR-1061)."""

    class Basis(models.TextChoices):
        HEAD = "head", "руководитель"
        DEPUTY = "deputy", "заместитель"
        MANAGE = "manage", "управление структурой"

    report = models.ForeignKey(WorkReport, verbose_name="отчёт", on_delete=models.CASCADE,
                               related_name="recipients")
    user = models.ForeignKey("core.User", verbose_name="получатель", on_delete=models.PROTECT, related_name="+")
    basis = models.CharField("основание", max_length=16, choices=Basis.choices)
    unit = models.ForeignKey(Unit, verbose_name="узел", on_delete=models.SET_NULL, null=True, blank=True,
                             related_name="+")

    class Meta:
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=["report", "user"], name="org_workreportrecipient_report_user_uniq"),
            models.CheckConstraint(condition=Q(basis__in=("head", "deputy", "manage")),
                                   name="org_workreportrecipient_basis"),
        ]
        indexes = [models.Index(fields=["user", "report"], name="org_wrrecipient_user_report")]
        verbose_name = "получатель отчёта"
        verbose_name_plural = "получатели отчёта"


class WorkReportSettings(models.Model):
    """Сроки хранения рабочих отчётов (SPEC-026, FR-1070)."""

    text_retention_months = models.PositiveSmallIntegerField("срок текста, месяцев", default=12)
    history_retention_months = models.PositiveSmallIntegerField("срок истории, месяцев", default=36)
    updated_at = models.DateTimeField("изменены", default=now)
    updated_by = models.ForeignKey("core.User", verbose_name="кем изменены", on_delete=models.SET_NULL,
                                   null=True, blank=True, related_name="+")

    class Meta:
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(Value(1), name="org_workreportsettings_single_row"),
            models.CheckConstraint(condition=Q(text_retention_months__gte=1, text_retention_months__lte=120),
                                   name="org_workreportsettings_text_range"),
            models.CheckConstraint(condition=Q(history_retention_months__gte=12, history_retention_months__lte=120),
                                   name="org_workreportsettings_history_range"),
        ]
        verbose_name = "настройки рабочих отчётов"
        verbose_name_plural = "настройки рабочих отчётов"


class AnnouncementSettings(models.Model):
    """Переключатели автосообщений о приёме и увольнении (SPEC-026, FR-1073)."""

    chat_on_hire = models.BooleanField("чат при приёме", default=True)
    feed_on_hire = models.BooleanField("лента при приёме", default=True)
    chat_on_dismiss = models.BooleanField("чат при увольнении", default=True)
    updated_at = models.DateTimeField("изменены", default=now)
    updated_by = models.ForeignKey("core.User", verbose_name="кем изменены", on_delete=models.SET_NULL,
                                   null=True, blank=True, related_name="+")

    class Meta:
        default_permissions = ()
        constraints = [models.UniqueConstraint(Value(1), name="org_announcementsettings_single_row")]
        verbose_name = "настройки автосообщений"
        verbose_name_plural = "настройки автосообщений"


class AnnouncementLog(models.Model):
    """Результат доставки автосообщения по переходу и каналу (SPEC-026, FR-1077)."""

    class Event(models.TextChoices):
        HIRE = "hire", "приём"
        DISMISS = "dismiss", "увольнение"

    class Channel(models.TextChoices):
        CHAT = "chat", "общий чат"
        FEED = "feed", "лента"

    class Status(models.TextChoices):
        PENDING = "pending", "ожидает"
        POSTED = "posted", "отправлено"
        SKIPPED = "skipped", "пропущено"
        FAILED = "failed", "ошибка"

    transition_id = models.UUIDField("переход")
    event = models.CharField("событие", max_length=16, choices=Event.choices)
    channel = models.CharField("канал", max_length=8, choices=Channel.choices)
    status = models.CharField("состояние", max_length=16, choices=Status.choices, default=Status.PENDING)
    user = models.ForeignKey("core.User", verbose_name="сотрудник", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField("создана", default=now)

    class Meta:
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=["transition_id", "channel"],
                                    name="org_announcementlog_transition_channel_uniq"),
            models.CheckConstraint(condition=Q(event__in=("hire", "dismiss")), name="org_announcementlog_event"),
            models.CheckConstraint(condition=Q(channel__in=("chat", "feed")), name="org_announcementlog_channel"),
            models.CheckConstraint(condition=Q(status__in=("pending", "posted", "skipped", "failed")),
                                   name="org_announcementlog_status"),
        ]
        indexes = [models.Index(fields=["transition_id"], name="org_announcementlog_transition"),
                   models.Index(fields=["created_at"], name="org_announcementlog_created")]
        verbose_name = "журнал автосообщений"
        verbose_name_plural = "журнал автосообщений"
