"""Модели рабочих групп и проектов (срез 021; CAP-49, SPEC-021)."""
from django.core.validators import MaxLengthValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from apps.core.models._util import now


class Group(models.Model):
    """Группа или проект: владелец, конфиденциальность, участники и задачи."""

    class Kind(models.TextChoices):
        GROUP = "group", "Группа"
        PROJECT = "project", "Проект"

    class Privacy(models.TextChoices):
        OPEN = "open", "Открытая"
        CLOSED = "closed", "Закрытая"

    title = models.CharField("название", max_length=200)
    description = models.TextField("описание", max_length=5000, blank=True, default="",
                                    validators=[MaxLengthValidator(5000)])
    kind = models.CharField("вид", max_length=8, choices=Kind.choices, default=Kind.GROUP)
    privacy = models.CharField("конфиденциальность", max_length=8, choices=Privacy.choices,
                               default=Privacy.OPEN)
    deadline = models.DateField("срок проекта", null=True, blank=True)
    owner = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="owned_groups")
    created_at = models.DateTimeField(default=now)
    updated_at = models.DateTimeField(default=now)
    archived_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        default_permissions = ()
        indexes = [
            models.Index(fields=["owner"], name="groups_group_owner"),
            models.Index(fields=["deleted_at"], name="groups_group_deleted"),
            models.Index(fields=["archived_at"], name="groups_group_archived"),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(kind__in=["group", "project"]), name="groups_kind_valid"),
            models.CheckConstraint(condition=Q(privacy__in=["open", "closed"]), name="groups_privacy_valid"),
            models.CheckConstraint(condition=Q(kind="project") | Q(deadline__isnull=True),
                                   name="groups_project_deadline"),
            models.UniqueConstraint(Lower("title"), condition=Q(deleted_at__isnull=True),
                                    name="groups_group_title_uniq"),
        ]

    def __str__(self):
        return self.title


class GroupMember(models.Model):
    """Участник группы: владелец, модератор или участник."""

    class Role(models.TextChoices):
        OWNER = "owner", "Владелец"
        MODERATOR = "moderator", "Модератор"
        MEMBER = "member", "Участник"

    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name="members")
    user = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="group_memberships")
    role = models.CharField("роль", max_length=9, choices=Role.choices, default=Role.MEMBER)
    created_at = models.DateTimeField(default=now)

    class Meta:
        default_permissions = ()
        indexes = [models.Index(fields=["user"], name="groups_member_user")]
        constraints = [
            models.UniqueConstraint(fields=["group", "user"], name="groups_member_uniq"),
            models.UniqueConstraint(fields=["group"], condition=Q(role="owner"),
                                    name="groups_group_owner_uniq"),
            models.CheckConstraint(condition=Q(role__in=["owner", "moderator", "member"]),
                                   name="groups_member_role"),
        ]


class GroupInvite(models.Model):
    """Приглашение сотрудника в группу."""

    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name="invites")
    user = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="group_invites")
    invited_by = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="sent_group_invites")
    created_at = models.DateTimeField(default=now)

    class Meta:
        default_permissions = ()
        constraints = [models.UniqueConstraint(fields=["group", "user"], name="groups_invite_uniq")]


class GroupRequest(models.Model):
    """Заявка на вступление в закрытую группу."""

    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name="requests")
    user = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="group_requests")
    message = models.CharField("текст заявки", max_length=500, blank=True, default="")
    created_at = models.DateTimeField(default=now)

    class Meta:
        default_permissions = ()
        constraints = [models.UniqueConstraint(fields=["group", "user"], name="groups_request_uniq")]
