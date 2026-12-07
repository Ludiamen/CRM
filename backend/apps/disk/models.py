"""Диск: хранилища, папки, файлы, версии, корзина и публичные ссылки (SPEC-031).

Файлы лежат в закрытом томе ядра (`core.StoredFile`); здесь только записи
хранилища, папок, версий и ссылок. Связи с группой и сотрудником — через
идентификаторы, чужие модели не импортируются.
"""
from django.core.validators import MaxLengthValidator, MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from apps.core.models._util import now


class Disk(models.Model):
    """Хранилище: личное, общее, группы или коллабы."""

    class Kind(models.TextChoices):
        PERSONAL = "personal", "Личный"
        COMMON = "common", "Общий"
        GROUP = "group", "Группы"
        COLLAB = "collab", "Коллабы"

    kind = models.CharField("вид", max_length=8, choices=Kind.choices)
    owner = models.ForeignKey("core.User", null=True, blank=True, on_delete=models.PROTECT,
                              related_name="personal_disks")
    group = models.ForeignKey("groups.Group", null=True, blank=True, on_delete=models.CASCADE,
                              related_name="disks")
    collab = models.ForeignKey("collabs.Collab", null=True, blank=True, on_delete=models.CASCADE,
                               related_name="disks")
    created_at = models.DateTimeField(default=now)

    class Meta:
        default_permissions = ()
        constraints = [
            models.CheckConstraint(
                condition=(Q(kind="personal", owner__isnull=False, group__isnull=True, collab__isnull=True)
                           | Q(kind="common", owner__isnull=True, group__isnull=True, collab__isnull=True)
                           | Q(kind="group", owner__isnull=True, group__isnull=False, collab__isnull=True)
                           | Q(kind="collab", owner__isnull=True, group__isnull=True, collab__isnull=False)),
                name="disk_kind_owner"),
            models.UniqueConstraint(fields=["owner"], condition=Q(kind="personal"),
                                    name="disk_personal_uniq"),
            models.UniqueConstraint(fields=["group"], condition=Q(kind="group"),
                                    name="disk_group_uniq"),
            models.UniqueConstraint(fields=["collab"], condition=Q(kind="collab"),
                                    name="disk_collab_uniq"),
            models.UniqueConstraint(fields=["kind"], condition=Q(kind="common"),
                                    name="disk_common_uniq"),
        ]

    def __str__(self):
        return self.get_kind_display()


class DiskFolder(models.Model):
    """Папка хранилища; удаление помечает только саму папку."""

    disk = models.ForeignKey(Disk, on_delete=models.CASCADE, related_name="folders")
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE,
                               related_name="children")
    name = models.CharField("название", max_length=200)
    description = models.TextField("описание", max_length=2000, blank=True, default="",
                                    validators=[MaxLengthValidator(2000)])
    created_by = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(default=now)
    updated_at = models.DateTimeField(default=now)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        default_permissions = ()
        indexes = [
            models.Index(fields=["disk", "parent", "deleted_at"], name="disk_folder_tree_idx"),
            models.Index(fields=["disk", "deleted_at"], name="disk_folder_trash_idx"),
        ]
        constraints = [
            models.UniqueConstraint(Lower("name"), "disk", "parent",
                                    condition=Q(deleted_at__isnull=True), nulls_distinct=False,
                                    name="disk_folder_name_uniq"),
        ]

    def __str__(self):
        return self.name


class DiskFile(models.Model):
    """Файл хранилища; текущая версия появляется после проверки антивирусом."""

    disk = models.ForeignKey(Disk, on_delete=models.CASCADE, related_name="files")
    folder = models.ForeignKey(DiskFolder, null=True, blank=True, on_delete=models.CASCADE,
                               related_name="files")
    name = models.CharField("название", max_length=255)
    description = models.TextField("описание", max_length=2000, blank=True, default="",
                                    validators=[MaxLengthValidator(2000)])
    current_version = models.ForeignKey("DiskVersion", null=True, blank=True, on_delete=models.SET_NULL,
                                        related_name="+")
    size = models.PositiveBigIntegerField("размер, байт", default=0)
    content_type = models.CharField("тип содержимого", max_length=255, blank=True, default="")
    created_by = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(default=now)
    updated_at = models.DateTimeField(default=now)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        default_permissions = ()
        indexes = [
            models.Index(fields=["disk", "folder", "deleted_at"], name="disk_file_tree_idx"),
            models.Index(fields=["disk", "deleted_at"], name="disk_file_trash_idx"),
        ]
        constraints = [
            models.UniqueConstraint(Lower("name"), "disk", "folder",
                                    condition=Q(deleted_at__isnull=True), nulls_distinct=False,
                                    name="disk_file_name_uniq"),
        ]

    def __str__(self):
        return self.name


class DiskVersion(models.Model):
    """Версия файла: содержимое в `StoredFile`, состояние проверки отдельно."""

    class State(models.TextChoices):
        PENDING = "pending", "Проверяется"
        ACTIVE = "active", "Активная"
        QUARANTINED = "quarantined", "Карантин"

    file = models.ForeignKey(DiskFile, on_delete=models.CASCADE, related_name="versions")
    stored_file = models.ForeignKey("core.StoredFile", on_delete=models.PROTECT, related_name="+")
    number = models.PositiveIntegerField("номер")
    state = models.CharField("состояние", max_length=12, choices=State.choices, default=State.PENDING)
    size = models.PositiveBigIntegerField("размер, байт")
    content_type = models.CharField("тип содержимого", max_length=255)
    uploaded_by = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(default=now)

    class Meta:
        default_permissions = ()
        indexes = [models.Index(fields=["file", "-number"], name="disk_version_file_idx")]
        constraints = [
            models.UniqueConstraint(fields=["file", "number"], name="disk_version_number_uniq"),
            models.UniqueConstraint(fields=["file"], condition=Q(state="pending"),
                                    name="disk_version_pending_uniq"),
        ]

    def __str__(self):
        return f"{self.file_id} v{self.number}"


class ExternalLink(models.Model):
    """Публичная ссылка на файл или папку; токен хранится хешем и шифром."""

    disk = models.ForeignKey(Disk, on_delete=models.CASCADE, related_name="links")
    file = models.ForeignKey(DiskFile, null=True, blank=True, on_delete=models.CASCADE,
                             related_name="links")
    folder = models.ForeignKey(DiskFolder, null=True, blank=True, on_delete=models.CASCADE,
                               related_name="links")
    token_hash = models.CharField("хеш токена", max_length=64, unique=True)
    code_encrypted = models.TextField("зашифрованный токен")
    created_by = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(default=now)
    revoked_at = models.DateTimeField(null=True, blank=True)
    downloads = models.PositiveIntegerField("скачиваний", default=0)

    class Meta:
        default_permissions = ()
        constraints = [
            models.CheckConstraint(
                condition=(Q(file__isnull=False, folder__isnull=True)
                           | Q(file__isnull=True, folder__isnull=False)),
                name="disk_link_one_target"),
        ]

    def __str__(self):
        return f"link:{self.pk}"


class DiskSettings(models.Model):
    """Настройки диска: одна строка, значения — данные."""

    public_links_enabled = models.BooleanField("публичные ссылки включены", default=True)
    version_limit = models.PositiveIntegerField(
        "предел истории, версий", default=50,
        validators=[MinValueValidator(1), MaxValueValidator(1000)])
    trash_days = models.PositiveIntegerField(
        "срок корзины, дней", default=30,
        validators=[MinValueValidator(1), MaxValueValidator(365)])
    updated_at = models.DateTimeField(default=now)

    class Meta:
        default_permissions = ()