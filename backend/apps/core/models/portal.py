"""Портал и поиск (PLAN-027, «Модель данных»; SPEC-027, FR-1078…FR-1101).

Модели среза 027: стоп-лист IP, реестр модулей, личное избранное, личная
настройка меню, пользовательские поля и значения, счётчики поисковых фраз.
Задачи и лента чужих моделей здесь не упоминаются: сущности и цели
подключаются точками расширения.
"""
from django.db import models

from ._util import now


class IPRule(models.Model):
    """Ручное правило стоп-листа: адрес или подсеть, причина, необязательный срок."""

    address = models.CharField("адрес или подсеть", max_length=64, unique=True)
    comment = models.CharField("причина", max_length=255, blank=True)
    expires_at = models.DateTimeField("действует до", null=True, blank=True)
    created_by = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(default=now)

    class Meta:
        default_permissions = ()
        ordering = ("address",)
        indexes = [models.Index(fields=["expires_at"], name="core_iprule_expires")]

    def __str__(self):
        return self.address


class PortalModule(models.Model):
    """Состояние модуля портала: выключенный скрыт из меню, поиска и уведомлений."""

    code = models.CharField(max_length=32, unique=True)
    title = models.CharField(max_length=100)
    order = models.PositiveIntegerField(default=50)
    is_system = models.BooleanField(default=False)
    enabled = models.BooleanField(default=True)
    url_prefixes = models.JSONField(default=list, blank=True)

    class Meta:
        default_permissions = ()
        ordering = ("order", "title")

    def __str__(self):
        return self.code


class Favorite(models.Model):
    """Личная закладка: страница портала или объект, зарегистрированный модулем."""

    class Kind(models.TextChoices):
        PAGE = "page", "страница"
        OBJECT = "object", "объект"

    user = models.ForeignKey("core.User", on_delete=models.CASCADE, related_name="favorites")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    target_key = models.CharField("ключ цели", max_length=255)
    title = models.CharField(max_length=255)
    url = models.CharField(max_length=500)
    created_at = models.DateTimeField(default=now)

    class Meta:
        default_permissions = ()
        ordering = ("-created_at",)
        constraints = [models.UniqueConstraint(fields=["user", "target_key"], name="core_favorite_user_target")]
        indexes = [models.Index(fields=["user", "-created_at"], name="core_favorite_user_at")]

    def __str__(self):
        return self.target_key


class MenuSetting(models.Model):
    """Личный порядок и скрытие пунктов левого меню."""

    user = models.OneToOneField("core.User", on_delete=models.CASCADE, related_name="menu_setting")
    hidden = models.JSONField(default=list, blank=True)
    order = models.JSONField(default=list, blank=True)
    updated_at = models.DateTimeField(default=now)

    class Meta:
        default_permissions = ()


class CustomField(models.Model):
    """Определение пользовательского поля сущности (сотрудник или задача)."""

    class Kind(models.TextChoices):
        TEXT = "text", "текст"
        MULTILINE = "multiline", "многострочный текст"
        NUMBER = "number", "число"
        DATE = "date", "дата"
        BOOL = "bool", "да/нет"
        CHOICE = "choice", "выбор из списка"

    entity = models.CharField(max_length=32)
    code = models.CharField(max_length=64)
    title = models.CharField(max_length=120)
    kind = models.CharField(max_length=16, choices=Kind.choices)
    choices = models.JSONField(default=list, blank=True)
    required = models.BooleanField(default=False)
    order = models.PositiveIntegerField(default=100)
    active = models.BooleanField(default=True)
    created_by = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(default=now)

    class Meta:
        default_permissions = ()
        ordering = ("entity", "order", "code")
        constraints = [models.UniqueConstraint(fields=["entity", "code"], name="core_customfield_entity_code")]
        indexes = [models.Index(fields=["entity", "active", "order"], name="core_customfield_lookup")]

    def __str__(self):
        return f"{self.entity}.{self.code}"


class CustomFieldValue(models.Model):
    """Значение пользовательского поля у записи сущности."""

    field = models.ForeignKey(CustomField, on_delete=models.CASCADE, related_name="values")
    object_type = models.CharField(max_length=32)
    object_id = models.PositiveBigIntegerField()
    value = models.JSONField(null=True, blank=True)
    updated_at = models.DateTimeField(default=now)

    class Meta:
        default_permissions = ()
        constraints = [models.UniqueConstraint(fields=["field", "object_type", "object_id"],
                                              name="core_customvalue_unique")]
        indexes = [models.Index(fields=["object_type", "object_id"], name="core_customvalue_object")]


class QueryStat(models.Model):
    """Обезличенный счётчик поисковой фразы: без сотрудника, IP и посещений."""

    phrase = models.CharField(max_length=200, unique=True)
    count = models.PositiveIntegerField(default=0)
    zero_count = models.PositiveIntegerField(default=0)
    first_seen = models.DateTimeField(default=now)
    last_seen = models.DateTimeField(default=now)

    class Meta:
        default_permissions = ()
        ordering = ("-last_seen",)
        indexes = [models.Index(fields=["-last_seen"], name="core_querystat_seen")]

    def __str__(self):
        return self.phrase