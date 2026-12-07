"""Модели коллаб с внешними гостями (SPEC-033, PLAN-033, «Модель данных»).

Коллаба — отдельная сущность: сотрудник-владелец, участники с ролями,
приглашения гостей, один чат (`messenger.Chat`, вид `group`) и мягкое
удаление. Чат, задачи и диск подключаются связями и службами, а не
копируются: `Collab.chat` — OneToOne, `Task.collab` и `Disk.collab` живут в
своих приложениях. Имена ограничений и индексов заданы PLAN-033 и на них
опираются тесты среза.
"""
from django.core.validators import MaxLengthValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from apps.core.models._util import now


class Collab(models.Model):
    """Рабочее пространство с сотрудниками и гостями: название, описание, владелец, чат."""

    title = models.CharField("название", max_length=200)
    description = models.TextField("описание", max_length=5000, blank=True, default="",
                                   validators=[MaxLengthValidator(5000)])
    owner = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="owned_collabs")
    chat = models.OneToOneField("messenger.Chat", on_delete=models.PROTECT, related_name="collab")
    created_at = models.DateTimeField(default=now)
    updated_at = models.DateTimeField(default=now)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        default_permissions = ()
        indexes = [
            models.Index(fields=["deleted_at"], name="collabs_collab_deleted"),
            models.Index(fields=["owner"], name="collabs_collab_owner"),
        ]
        constraints = [
            models.UniqueConstraint(Lower("title"), condition=Q(deleted_at__isnull=True),
                                    name="collabs_collab_title_uniq"),
        ]

    def __str__(self):
        return self.title


class CollabMember(models.Model):
    """Участник коллабы: владелец, модератор или участник (гость — всегда участник)."""

    class Role(models.TextChoices):
        OWNER = "owner", "Владелец"
        MODERATOR = "moderator", "Модератор"
        MEMBER = "member", "Участник"

    collab = models.ForeignKey(Collab, on_delete=models.CASCADE, related_name="members")
    user = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="collab_memberships")
    role = models.CharField("роль", max_length=9, choices=Role.choices, default=Role.MEMBER)
    created_at = models.DateTimeField(default=now)

    class Meta:
        default_permissions = ()
        indexes = [
            models.Index(fields=["user"], name="collabs_member_user"),
            models.Index(fields=["collab", "role"], name="collabs_member_role_idx"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["collab", "user"], name="collabs_member_uniq"),
            models.UniqueConstraint(fields=["collab"], condition=Q(role="owner"),
                                    name="collabs_collab_owner_uniq"),
            models.CheckConstraint(condition=Q(role__in=["owner", "moderator", "member"]),
                                   name="collabs_member_role"),
        ]


class CollabInvite(models.Model):
    """Приглашение гостя: почта, коллаба, роль, автор, код (хэш и Fernet), срок и состояние."""

    collab = models.ForeignKey(Collab, on_delete=models.CASCADE, related_name="invites")
    email = models.EmailField("почта гостя", max_length=254)
    user = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="collab_invites")
    role = models.CharField("роль", max_length=9, choices=CollabMember.Role.choices,
                            default=CollabMember.Role.MEMBER)
    invited_by = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="sent_collab_invites")
    token_hash = models.CharField("хэш кода", max_length=64, unique=True)
    code_encrypted = models.TextField("зашифрованный код")
    expires_at = models.DateTimeField("действует до")
    used_at = models.DateTimeField("использовано", null=True, blank=True)
    revoked_at = models.DateTimeField("отозвано", null=True, blank=True)
    created_at = models.DateTimeField(default=now)

    class Meta:
        default_permissions = ()
        indexes = [
            models.Index(fields=["collab", "-created_at"], name="collabs_invite_created"),
            models.Index(fields=["email"], name="collabs_invite_email"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["collab", "email"],
                                    condition=Q(used_at__isnull=True, revoked_at__isnull=True),
                                    name="collabs_invite_live_uniq"),
        ]

    def __str__(self):
        return f"{self.collab_id}: {self.email}"