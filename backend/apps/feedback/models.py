"""Модели обратной связи (SPEC-045)."""
from django.db import models
from django.db.models import Q
from django.utils import timezone


class FeedbackItem(models.Model):
    class Kind(models.TextChoices):
        REMARK = "remark", "Замечание"
        IDEA = "idea", "Предложение"

    class Status(models.TextChoices):
        NEW = "new", "Новое"
        REVIEW = "review", "На рассмотрении"
        ACCEPTED = "accepted", "Принято"
        IN_PROGRESS = "in_progress", "В работе"
        DONE = "done", "Сделано"
        REJECTED = "rejected", "Отклонено"

    author = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="+")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    title = models.CharField(max_length=200)
    text = models.TextField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.NEW)
    release_label = models.CharField(max_length=100, blank=True, default="")
    rank = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        default_permissions = ()
        ordering = ("-created_at", "-id")
        constraints = [
            models.CheckConstraint(condition=Q(kind__in=["remark", "idea"]), name="feedback_item_kind_chk"),
            models.CheckConstraint(
                condition=Q(status__in=["new", "review", "accepted", "in_progress", "done", "rejected"]),
                name="feedback_item_status_chk",
            ),
        ]
        indexes = [
            models.Index(fields=["status", "release_label", "rank", "id"], name="feedback_item_queue_idx"),
            models.Index(fields=["author", "-created_at", "-id"], name="feedback_item_author_idx"),
            models.Index(fields=["-created_at", "-id"], name="feedback_item_new_idx"),
        ]


class FeedbackLink(models.Model):
    item = models.ForeignKey(FeedbackItem, on_delete=models.CASCADE, related_name="links")
    url = models.CharField(max_length=500)
    label = models.CharField(max_length=200, blank=True, default="")
    order = models.PositiveIntegerField(default=0)

    class Meta:
        default_permissions = ()
        ordering = ("order", "id")


class FeedbackAttachment(models.Model):
    item = models.ForeignKey(FeedbackItem, on_delete=models.CASCADE, related_name="attachments")
    file = models.OneToOneField("core.StoredFile", on_delete=models.PROTECT, related_name="+")
    name = models.CharField(max_length=255)
    thumb = models.CharField(max_length=255, blank=True, default="")
    uploaded_by = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="+")
    uploaded_at = models.DateTimeField(default=timezone.now)

    class Meta:
        default_permissions = ()
        ordering = ("id",)


class FeedbackSupport(models.Model):
    item = models.ForeignKey(FeedbackItem, on_delete=models.CASCADE, related_name="supports")
    user = models.ForeignKey("core.User", on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        default_permissions = ()
        constraints = [models.UniqueConstraint(fields=["item", "user"], name="feedback_support_item_user_uniq")]
        indexes = [models.Index(fields=["item", "-created_at"], name="feedback_support_item_time")]

class FeedbackComment(models.Model):
    """Комментарий к обращению (SPEC-046)."""

    item = models.ForeignKey(FeedbackItem, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="+")
    text = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)
    edited_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        default_permissions = ()
        ordering = ("created_at", "id")
        indexes = [models.Index(fields=["item", "created_at", "id"], name="feedback_comment_item_idx")]
