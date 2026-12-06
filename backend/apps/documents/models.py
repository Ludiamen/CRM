"""Генератор документов: шаблоны и созданные документы (SPEC-031, CAP-109).

Шаблон и результат лежат в `StoredFile`; модель хранит только связь,
раздел данных и авторов. Задач и заявок здесь нет: раздел один —
сотрудник.
"""
from django.core.validators import MaxLengthValidator
from django.db import models

from apps.core.models._util import now


class DocumentTemplate(models.Model):
    """Загруженный шаблон `.docx`/`.xlsx` с полями подстановки."""

    class Provider(models.TextChoices):
        EMPLOYEE = "employee", "Сотрудник"

    title = models.CharField("название", max_length=200)
    provider = models.CharField("раздел", max_length=16, choices=Provider.choices,
                                default=Provider.EMPLOYEE)
    file = models.ForeignKey("core.StoredFile", on_delete=models.PROTECT, related_name="+")
    active = models.BooleanField("активен", default=True)
    created_by = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(default=now)
    updated_at = models.DateTimeField(default=now)

    class Meta:
        default_permissions = ()
        ordering = ("title", "pk")

    def __str__(self):
        return self.title


class GeneratedDocument(models.Model):
    """Созданный документ: шаблон, сотрудник, автор и файл результата."""

    template = models.ForeignKey(DocumentTemplate, on_delete=models.PROTECT, related_name="documents")
    employee = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="+")
    created_by = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="+")
    file = models.ForeignKey("core.StoredFile", on_delete=models.PROTECT, related_name="+")
    name = models.CharField("имя файла", max_length=255, validators=[MaxLengthValidator(255)])
    created_at = models.DateTimeField(default=now)

    class Meta:
        default_permissions = ()
        ordering = ("-created_at", "-pk")
        indexes = [
            models.Index(fields=["created_by", "-created_at"], name="doc_user_created_idx"),
            models.Index(fields=["template", "-created_at"], name="doc_template_created_idx"),
        ]

    def __str__(self):
        return self.name