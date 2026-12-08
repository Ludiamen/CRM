"""Модели интеграции Zabbix (PLAN-034, T-34001; FR-1201, FR-1202, FR-1205).

Одна строка настроек и журнал принятых событий. Тело запроса не хранится —
только SHA-256; открытый токен в базе не хранится, только SHA-256.
"""
from django.db import models
from django.utils import timezone


def now():
    """Время по умолчанию берётся при каждом обращении (подмена времени в тестах)."""
    return timezone.now()


class ZabbixSettings(models.Model):
    """Настройка интеграции: одна строка `pk=1`, создаётся миграцией."""

    enabled = models.BooleanField("включена", default=False)
    queue = models.ForeignKey("org.Unit", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                              verbose_name="очередь")
    token_hash = models.CharField("хэш токена", max_length=64, unique=True, null=True, blank=True)
    allowed_ips = models.JSONField("разрешённые адреса", default=list)
    updated_by = models.ForeignKey("core.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+",
                                   verbose_name="кто изменил")
    updated_at = models.DateTimeField("изменены", auto_now=True)

    class Meta:
        default_permissions = ()
        verbose_name = "настройки Zabbix"
        verbose_name_plural = "настройки Zabbix"


class ZabbixEvent(models.Model):
    """Принятое событие Zabbix (FR-1205): уникальный `event_id` — основа идемпотентности."""

    class State(models.TextChoices):
        PROBLEM = "problem", "проблема"
        RESOLVED = "resolved", "восстановлено"

    class Result(models.TextChoices):
        OPENED = "opened", "заявка открыта"
        CLOSED = "closed", "заявка закрыта"

    event_id = models.CharField("идентификатор события", max_length=128, unique=True)
    state = models.CharField("состояние", max_length=16, choices=State.choices)
    host = models.CharField("хост", max_length=255)
    trigger = models.CharField("триггер", max_length=1000)
    severity = models.CharField("важность", max_length=16)
    occurred_at = models.DateTimeField("время события")
    ticket = models.ForeignKey("servicedesk.Ticket", on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="+", verbose_name="заявка")
    result = models.CharField("результат", max_length=16, choices=Result.choices)
    payload_hash = models.CharField("хэш тела", max_length=64)
    created_at = models.DateTimeField("создано", default=now)

    class Meta:
        default_permissions = ()
        verbose_name = "событие Zabbix"
        verbose_name_plural = "события Zabbix"
        constraints = [
            models.CheckConstraint(condition=models.Q(state__in=("problem", "resolved")),
                                   name="zabbix_event_state_chk"),
            models.CheckConstraint(condition=models.Q(result__in=("opened", "closed")),
                                   name="zabbix_event_result_chk"),
        ]
        indexes = [
            models.Index(fields=["host", "trigger", "-occurred_at"], name="zabbix_event_lookup"),
            models.Index(fields=["created_at"], name="zabbix_event_created"),
        ]