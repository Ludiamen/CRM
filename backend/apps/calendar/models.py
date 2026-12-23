"""Модели среза 016 «Календарь и встречи» (PLAN-016, «Модель данных»).

Шесть таблиц: календарь, событие, участник, планёрка, пункт повестки, пункт протокола.
Внешние ключи — только на `core.User` и `org.Unit`; задачи и уведомления приходят службами.
Имена ограничений и индексов — `calendar_*`; `db_table` не задаётся, таблицы — по умолчанию Django.
"""
from django.db import models
from django.db.models import Q

from apps.core.models._util import now


class Calendar(models.Model):
    """Календарь сотрудника, узла структуры или компании; владелец зависит от вида."""

    class Kind(models.TextChoices):
        USER = "user", "Личный"
        COMPANY = "company", "Компании"
        UNIT = "unit", "Подразделения"

    kind = models.CharField("вид", max_length=16, choices=Kind.choices)
    owner_user = models.ForeignKey("core.User", verbose_name="сотрудник", on_delete=models.PROTECT,
                                   null=True, blank=True, related_name="calendars")
    owner_unit = models.ForeignKey("org.Unit", verbose_name="узел", on_delete=models.CASCADE,
                                   null=True, blank=True, related_name="calendars")
    title = models.CharField("название", max_length=150, blank=True, default="")
    created_at = models.DateTimeField("создан", default=now)

    class Meta:
        default_permissions = ()
        constraints = [
            models.CheckConstraint(
                condition=(Q(kind="user", owner_user__isnull=False, owner_unit__isnull=True)
                           | Q(kind="unit", owner_unit__isnull=False, owner_user__isnull=True)
                           | Q(kind="company", owner_user__isnull=True, owner_unit__isnull=True)),
                name="calendar_calendar_owner_kind"),
            models.UniqueConstraint(fields=["kind", "owner_user"], condition=Q(owner_user__isnull=False),
                                    name="calendar_calendar_kind_user_uniq"),
            models.UniqueConstraint(fields=["kind", "owner_unit"], condition=Q(owner_unit__isnull=False),
                                    name="calendar_calendar_kind_unit_uniq"),
            models.UniqueConstraint(fields=["kind"], condition=Q(kind="company"),
                                    name="calendar_calendar_company_uniq"),
        ]

    def __str__(self):
        return self.title or f"{self.get_kind_display()}: {self.pk}"


class Event(models.Model):
    """Событие календаря: обычная встреча, пометка или серия простого повтора."""

    class State(models.TextChoices):
        ACTIVE = "active", "Активно"
        CANCELLED = "cancelled", "Отменено"

    class Recurrence(models.TextChoices):
        NONE = "none", "Не повторяется"
        DAILY = "daily", "Ежедневно"
        WEEKLY = "weekly", "Еженедельно"
        MONTHLY = "monthly", "Ежемесячно"

    calendar = models.ForeignKey(Calendar, verbose_name="календарь", on_delete=models.CASCADE,
                                 related_name="events")
    title = models.CharField("название", max_length=300)
    description = models.TextField("описание", max_length=10_000, blank=True, default="")
    place = models.CharField("место", max_length=255, blank=True, default="")
    room = models.ForeignKey("calendar.Room", verbose_name="переговорная", on_delete=models.PROTECT,
                             null=True, blank=True, related_name="events")
    start_at = models.DateTimeField("начало")
    end_at = models.DateTimeField("конец")
    all_day = models.BooleanField("весь день", default=False)
    organizer = models.ForeignKey("core.User", verbose_name="организатор", on_delete=models.PROTECT,
                                  related_name="organized_events")
    state = models.CharField("состояние", max_length=16, choices=State.choices, default=State.ACTIVE)
    cancel_reason = models.CharField("причина отмены", max_length=300, blank=True, default="")
    recurrence = models.CharField("повтор", max_length=16, choices=Recurrence.choices,
                                  default=Recurrence.NONE)
    recurrence_until = models.DateField("повторять до", null=True, blank=True)
    revision = models.PositiveIntegerField("ревизия", default=1)
    created_at = models.DateTimeField("создано", default=now)
    updated_at = models.DateTimeField("изменено", default=now)

    class Meta:
        default_permissions = ()
        constraints = [
            models.CheckConstraint(condition=Q(end_at__gt=models.F("start_at")),
                                   name="calendar_event_end_after_start"),
            models.CheckConstraint(condition=Q(revision__gte=1), name="calendar_event_revision_positive"),
            models.CheckConstraint(
                condition=(Q(recurrence="none", recurrence_until__isnull=True)
                           | (~Q(recurrence="none") & Q(recurrence_until__isnull=False))),
                name="calendar_event_recurrence_until"),
        ]
        indexes = [
            models.Index(fields=["calendar", "start_at"], name="calendar_event_calendar_start"),
            models.Index(fields=["organizer", "start_at"], name="calendar_event_organizer_start"),
            models.Index(fields=["start_at"], name="calendar_event_start"),
            models.Index(fields=["recurrence"], name="calendar_event_recurrence"),
        ]
        ordering = ["start_at", "pk"]

    def __str__(self):
        return self.title


class EventParticipant(models.Model):
    """Участник события: организатор или приглашённый с ответом и комментарием."""

    class Status(models.TextChoices):
        ORGANIZER = "organizer", "Организатор"
        PENDING = "pending", "Ожидает ответа"
        ACCEPTED = "accepted", "Да"
        MAYBE = "maybe", "Возможно"
        DECLINED = "declined", "Нет"

    event = models.ForeignKey(Event, verbose_name="событие", on_delete=models.CASCADE, related_name="participants")
    user = models.ForeignKey("core.User", verbose_name="сотрудник", on_delete=models.PROTECT,
                             related_name="event_participations")
    status = models.CharField("ответ", max_length=16, choices=Status.choices, default=Status.PENDING)
    comment = models.CharField("комментарий", max_length=500, blank=True, default="")
    invited_at = models.DateTimeField("приглашён", default=now)
    answered_at = models.DateTimeField("ответ дан", null=True, blank=True)
    answer_count = models.PositiveIntegerField("ответов", default=0)

    class Meta:
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=["event", "user"], name="calendar_participant_event_user_uniq"),
            models.UniqueConstraint(fields=["event"], condition=Q(status="organizer"),
                                    name="calendar_participant_one_organizer"),
        ]
        indexes = [
            models.Index(fields=["user", "status"], name="calendar_part_user_status"),
            models.Index(fields=["event", "status"], name="calendar_part_event_status"),
        ]

    def __str__(self):
        return f"{self.event_id}: {self.user_id}"


class Meeting(models.Model):
    """Планёрка: расширение события повесткой и протоколом."""

    class State(models.TextChoices):
        PREPARATION = "preparation", "Подготовка"
        ONGOING = "ongoing", "Идёт"
        FINISHED = "finished", "Завершена"

    event = models.OneToOneField(Event, verbose_name="событие", on_delete=models.CASCADE, related_name="meeting")
    state = models.CharField("состояние", max_length=16, choices=State.choices, default=State.PREPARATION)
    started_at = models.DateTimeField("начата", null=True, blank=True)
    finished_at = models.DateTimeField("завершена", null=True, blank=True)

    class Meta:
        default_permissions = ()
        constraints = [
            models.CheckConstraint(
                condition=(Q(state="finished", finished_at__isnull=False)
                           | (~Q(state="finished") & Q(finished_at__isnull=True))),
                name="calendar_meeting_finished_at"),
        ]
        indexes = [models.Index(fields=["state"], name="calendar_meeting_state")]

    def __str__(self):
        return f"Планёрка события {self.event_id}"


class AgendaItem(models.Model):
    """Пункт повестки планёрки; задача — номером без внешнего ключа в `tasks`."""

    meeting = models.ForeignKey(Meeting, verbose_name="планёрка", on_delete=models.CASCADE, related_name="agenda")
    position = models.PositiveIntegerField("порядок", default=0)
    title = models.CharField("вопрос", max_length=300)
    description = models.TextField("описание", max_length=2_000, blank=True, default="")
    responsible = models.ForeignKey("core.User", verbose_name="ответственный", on_delete=models.SET_NULL,
                                    null=True, blank=True, related_name="+")
    due_date = models.DateField("срок", null=True, blank=True)
    task_number = models.PositiveIntegerField("номер задачи", null=True, blank=True)
    done = models.BooleanField("исполнено", default=False)

    class Meta:
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=["meeting", "position"], name="calendar_agenda_meeting_position_uniq"),
            models.CheckConstraint(condition=Q(task_number__isnull=True) | Q(task_number__gt=0),
                                   name="calendar_agenda_task_positive"),
        ]
        indexes = [
            models.Index(fields=["meeting", "position"], name="calendar_agenda_meeting"),
            models.Index(fields=["responsible"], name="calendar_agenda_responsible"),
        ]
        ordering = ["position", "pk"]

    def __str__(self):
        return self.title


class ProtocolItem(models.Model):
    """Пункт протокола планёрки; `outside` — вопрос вне повестки."""

    meeting = models.ForeignKey(Meeting, verbose_name="планёрка", on_delete=models.CASCADE, related_name="protocol")
    position = models.PositiveIntegerField("порядок", default=0)
    text = models.TextField("текст", max_length=4_000)
    outside = models.BooleanField("вне повестки", default=False)

    class Meta:
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=["meeting", "position"], name="calendar_protocol_meeting_position_uniq"),
        ]
        indexes = [models.Index(fields=["meeting", "position"], name="calendar_protocol_meeting")]
        ordering = ["position", "pk"]

    def __str__(self):
        return f"Пункт протокола {self.pk}"


class Room(models.Model):
    """Переговорная комната: справочник для брони в событиях (PLAN-041, CAP-55)."""

    name = models.CharField("название", max_length=150)
    capacity = models.PositiveSmallIntegerField("вместимость", default=1)
    place = models.CharField("место", max_length=255, blank=True, default="")
    equipment = models.CharField("оборудование", max_length=1000, blank=True, default="")
    archived = models.BooleanField("в архиве", default=False)
    created_at = models.DateTimeField("создана", default=now)
    updated_at = models.DateTimeField("изменена", default=now)

    class Meta:
        default_permissions = ()
        verbose_name = "переговорная"
        verbose_name_plural = "переговорные"
        ordering = ["name", "pk"]
        constraints = [
            models.CheckConstraint(condition=Q(capacity__gte=1) & Q(capacity__lte=1000),
                                   name="calendar_room_capacity_range"),
        ]

    def __str__(self) -> str:
        return self.name


class PublicLink(models.Model):
    """Публичная ссылка на свободные слоты сотрудника (CAP-108, ADR-0041)."""

    owner = models.ForeignKey("core.User", verbose_name="владелец", on_delete=models.CASCADE,
                              related_name="public_links")
    token_hash = models.CharField("хэш токена", max_length=64, unique=True)
    token_encrypted = models.TextField("токен (шифр)", blank=True, default="")
    expires_at = models.DateTimeField("действует до")
    revoked_at = models.DateTimeField("отозвана", null=True, blank=True)
    created_at = models.DateTimeField("создана", default=now)

    class Meta:
        default_permissions = ()
        verbose_name = "публичная ссылка"
        verbose_name_plural = "публичные ссылки"
        ordering = ["-created_at", "-pk"]

    def __str__(self) -> str:
        return f"ссылка {self.owner_id}"


class PublicBooking(models.Model):
    """Заявка гостя по публичной ссылке (CAP-108)."""

    class State(models.TextChoices):
        PENDING = "pending", "ждёт подтверждения"
        CONFIRMED = "confirmed", "подтверждена"
        CANCELLED = "cancelled", "отменена"
        EXPIRED = "expired", "истекла"

    link = models.ForeignKey(PublicLink, on_delete=models.CASCADE, related_name="bookings")
    start_at = models.DateTimeField("начало")
    end_at = models.DateTimeField("конец")
    name = models.CharField("имя гостя", max_length=150)
    email_encrypted = models.TextField("почта гостя (шифр)", blank=True, default="")
    topic = models.CharField("тема", max_length=500)
    state = models.CharField("состояние", max_length=16, choices=State.choices, default=State.PENDING)
    confirm_hash = models.CharField("хэш подтверждения", max_length=64)
    cancel_hash = models.CharField("хэш отмены", max_length=64)
    confirm_encrypted = models.TextField("токен подтверждения (шифр)", blank=True, default="")
    cancel_encrypted = models.TextField("токен отмены (шифр)", blank=True, default="")
    expires_at = models.DateTimeField("заявка до")
    event = models.ForeignKey(Event, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField("создана", default=now)

    class Meta:
        default_permissions = ()
        verbose_name = "заявка по ссылке"
        verbose_name_plural = "заявки по ссылкам"
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.UniqueConstraint(fields=["link", "start_at"], condition=Q(state__in=("pending", "confirmed")),
                                    name="calendar_booking_slot_uniq"),
        ]
        indexes = [
            models.Index(fields=["state", "expires_at"], name="calendar_booking_state_expires"),
        ]

    def __str__(self) -> str:
        return f"заявка {self.pk}"


class ExternalCalendar(models.Model):
    """Внешний календарь сотрудника: HTTPS-ссылка ICS/CalDAV, только занятость (CAP-56)."""

    owner = models.ForeignKey("core.User", verbose_name="владелец", on_delete=models.CASCADE,
                              related_name="external_calendars")
    url = models.CharField("адрес", max_length=500)
    username = models.CharField("логин", max_length=150, blank=True, default="")
    password_hash = models.CharField("хэш пароля", max_length=64, blank=True, default="")
    password_encrypted = models.TextField("пароль (шифр)", blank=True, default="")
    enabled = models.BooleanField("включён", default=True)
    last_sync_at = models.DateTimeField("последняя синхронизация", null=True, blank=True)
    last_error = models.CharField("ошибка", max_length=300, blank=True, default="")
    created_at = models.DateTimeField("создан", default=now)
    updated_at = models.DateTimeField("изменён", default=now)

    class Meta:
        default_permissions = ()
        verbose_name = "внешний календарь"
        verbose_name_plural = "внешние календари"
        ordering = ["pk"]


class ExternalBusy(models.Model):
    """Интервал внешней занятости `[start_at, end_at)` (без названий и участников)."""

    calendar = models.ForeignKey(ExternalCalendar, on_delete=models.CASCADE, related_name="intervals")
    start_at = models.DateTimeField("начало")
    end_at = models.DateTimeField("конец")

    class Meta:
        default_permissions = ()
        ordering = ["start_at"]
        indexes = [models.Index(fields=["calendar", "start_at"], name="calendar_extbusy_start")]
