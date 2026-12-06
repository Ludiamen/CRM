"""Жизненный цикл группы (срез 021; SPEC-021, FR-979…983, FR-986…987)."""
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from apps.core import extensions
from apps.core.models import User
from apps.core.services import audit, permissions
from apps.groups.models import Group, GroupMember
from apps.groups.services import access

EDITABLE = ("title", "description", "privacy", "deadline")
GROUP_LOCK = 0x67_19_01


def _advisory(shared=False):
    """Рекомендательная блокировка групп: exclusive до строк."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock_shared(%s)" if shared else
                       "SELECT pg_advisory_xact_lock(%s)", [GROUP_LOCK])


def _require_use(actor):
    if not access.has_use(actor, fresh=True):
        raise GroupError("groups_forbidden", "group", "Недостаточно прав для работы с группами")


class GroupError(ValueError):
    def __init__(self, code: str, field: str, message: str):
        super().__init__(message)
        self.code, self.field, self.message = code, field, message


def _clean_title(value) -> str:
    text = (value or "").strip()
    if not 1 <= len(text) <= 200:
        raise GroupError("group_title_invalid", "title", "Название группы — от 1 до 200 знаков")
    return text


def _clean_description(value) -> str:
    text = (value or "").strip()
    if len(text) > 5000:
        raise GroupError("group_description_invalid", "description", "Описание — не длиннее 5000 знаков")
    return text


def _clean_kind(value) -> str:
    if value not in Group.Kind.values:
        raise GroupError("group_kind_invalid", "kind", "Неизвестный вид группы")
    return value


def _clean_privacy(value) -> str:
    if value not in Group.Privacy.values:
        raise GroupError("group_privacy_invalid", "privacy", "Неизвестная конфиденциальность")
    return value


def _clean_deadline(kind, value):
    if value in (None, ""):
        return None
    if kind != Group.Kind.PROJECT:
        raise GroupError("group_deadline_invalid", "deadline", "Срок задаётся только проекту")
    return value


def _locked(group_id):
    group = Group.objects.select_for_update().filter(pk=group_id).first()
    if group is None or group.deleted_at is not None:
        raise GroupError("group_missing", "group", "Группа не найдена")
    return group


def _require_create(actor) -> None:
    state = User.objects.filter(pk=actor.pk).values_list("state", flat=True).first()
    if state != "active" or "groups.create" not in permissions.permissions_of(actor, fresh=True):
        raise GroupError("groups_forbidden", "group", "Недостаточно прав для создания группы")


def _require_owner(actor, group) -> None:
    _require_use(actor)
    if not access.can_edit(actor, group):
        raise GroupError("group_edit_forbidden", "group", "Недостаточно прав")


def _require_active(group) -> None:
    if group.archived_at is not None:
        raise GroupError("group_archived", "group", "Группа в архиве")


def create(actor, *, title, kind="group", privacy="open", description="", deadline=None) -> Group:
    title = _clean_title(title)
    description = _clean_description(description)
    kind = _clean_kind(kind)
    privacy = _clean_privacy(privacy)
    deadline = _clean_deadline(kind, deadline)
    with transaction.atomic():
        _advisory(False)
        _require_create(actor)
        if Group.objects.filter(deleted_at__isnull=True, title__iexact=title).exists():
            raise GroupError("group_title_taken", "title", "Группа с таким названием уже существует")
        try:
            group = Group.objects.create(title=title, description=description, kind=kind, privacy=privacy,
                                         deadline=deadline, owner=actor)
        except IntegrityError:
            raise GroupError("group_title_taken", "title", "Группа с таким названием уже существует") from None
        GroupMember.objects.create(group=group, user=actor, role=GroupMember.Role.OWNER)
        audit.record("groups.created", actor=actor, object_type="groups.group", object_id=group.pk,
                     after={"title": title, "kind": kind, "privacy": privacy})
    return group


def update(actor, group, **fields) -> Group:
    with transaction.atomic():
        _advisory(False)
        locked = _locked(group.pk)
        _require_owner(actor, locked)
        _require_active(locked)
        changes = {key: value for key, value in fields.items() if key in EDITABLE}
        before, after = {}, {}
        if "title" in changes:
            title = _clean_title(changes["title"])
            if title != locked.title:
                before["title"], after["title"] = locked.title, title
                locked.title = title
        if "description" in changes:
            description = _clean_description(changes["description"])
            if description != locked.description:
                before["description"], after["description"] = locked.description, description
                locked.description = description
        if "privacy" in changes:
            privacy = _clean_privacy(changes["privacy"])
            if privacy != locked.privacy:
                before["privacy"], after["privacy"] = locked.privacy, privacy
                locked.privacy = privacy
        if "deadline" in changes:
            deadline = _clean_deadline(locked.kind, changes["deadline"])
            if deadline != locked.deadline:
                before["deadline"] = locked.deadline.isoformat() if locked.deadline else ""
                after["deadline"] = deadline.isoformat() if deadline else ""
                locked.deadline = deadline
        if after:
            locked.updated_at = timezone.now()
            try:
                with transaction.atomic():
                    locked.save()
            except IntegrityError:
                raise GroupError("group_title_taken", "title", "Группа с таким названием уже существует") from None
            audit.record("groups.changed", actor=actor, object_type="groups.group", object_id=locked.pk,
                         before=before, after=after)
            if "privacy" in after:
                audit.record("groups.privacy_changed", actor=actor, object_type="groups.group",
                             object_id=locked.pk, before={"privacy": before["privacy"]},
                             after={"privacy": after["privacy"]})
    return locked


def set_privacy(actor, group, privacy) -> Group:
    """Сменить конфиденциальность владельцем."""
    return update(actor, group, privacy=privacy)


def archive(actor, group) -> Group:
    with transaction.atomic():
        _advisory(False)
        locked = _locked(group.pk)
        _require_owner(actor, locked)
        if locked.archived_at is None:
            locked.archived_at = timezone.now()
            locked.updated_at = locked.archived_at
            locked.save(update_fields=["archived_at", "updated_at"])
            audit.record("groups.archived", actor=actor, object_type="groups.group", object_id=locked.pk)
    return locked


def restore(actor, group) -> Group:
    with transaction.atomic():
        _advisory(False)
        locked = _locked(group.pk)
        _require_owner(actor, locked)
        if locked.archived_at is not None:
            locked.archived_at = None
            locked.updated_at = timezone.now()
            locked.save(update_fields=["archived_at", "updated_at"])
            audit.record("groups.restored", actor=actor, object_type="groups.group", object_id=locked.pk)
    return locked


def delete(actor, group) -> Group:
    with transaction.atomic():
        _advisory(False)
        locked = _locked(group.pk)
        _require_owner(actor, locked)
        if locked.archived_at is None:
            raise GroupError("group_not_archived", "group", "Сначала добавьте группу в архив")
        if locked.tasks.exists():
            raise GroupError("group_has_tasks", "group", "В группе есть задачи: перенесите или удалите их")
        for guard in extensions.registered("group_delete_guards"):
            reason = guard(locked)
            if reason:
                raise GroupError("group_has_disk", "group", reason)
        locked.deleted_at = timezone.now()
        locked.updated_at = locked.deleted_at
        locked.save(update_fields=["deleted_at", "updated_at"])
        audit.record("groups.deleted", actor=actor, object_type="groups.group", object_id=locked.pk,
                     before={"title": locked.title})
    return locked


def transfer_owner(actor, group, user) -> Group:
    with transaction.atomic():
        _advisory(False)
        locked = _locked(group.pk)
        _require_owner(actor, locked)
        _require_active(locked)
        target = GroupMember.objects.filter(group=locked, user=user).first()
        if target is None or target.user_id == locked.owner_id:
            raise GroupError("group_transfer_forbidden", "user", "Передать владение можно участнику группы")
        old = GroupMember.objects.get(group=locked, user=locked.owner)
        old.role = GroupMember.Role.MEMBER
        old.save(update_fields=["role"])
        target.role = GroupMember.Role.OWNER
        target.save(update_fields=["role"])
        locked.owner = user
        locked.updated_at = timezone.now()
        locked.save(update_fields=["owner", "updated_at"])
        audit.record("groups.owner_transferred", actor=actor, object_type="groups.group", object_id=locked.pk,
                     before={"owner": old.user_id}, after={"owner": user.pk})
    return locked
