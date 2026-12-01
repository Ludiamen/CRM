"""Срез 021: сервис групп, участников и заявок (T-21005…T-21008; FR-979…987, NFR-771)."""
import datetime

import pytest
from django.utils import timezone

from tests import support, support_tasks

pytestmark = pytest.mark.django_db


def services():
    from apps.groups.services import access, groups, members
    return access, groups, members


def _user(name="Сотрудник"):
    return support_tasks.staff_user(full_name=name)


def _create(owner, title="Группа", **extra):
    _, groups, _ = services()
    return groups.create(owner, title=title, **extra)


def _error(call, code):
    from apps.groups.services.groups import GroupError
    with pytest.raises(GroupError) as error:
        call()
    assert getattr(error.value, "code", None) == code, error.value


def test_create_owner_and_duplicate_title():
    owner = _user("Владелец")
    group = _create(owner, title="Проект Альфа", kind="project", privacy="closed",
                    deadline=datetime.date(2026, 12, 31))
    assert group.owner == owner
    assert group.members.get(user=owner).role == "owner"
    _error(lambda: _create(owner, title="проект альфа"), "group_title_taken")
    outsider = support.make_employee()
    _error(lambda: _create(outsider, title="Без права"), "groups_forbidden")


def test_open_join_and_closed_direct_card():
    access, _, members = services()
    owner = _user("Владелец")
    outsider = _user("Незнакомец")
    open_group = _create(owner, title="Открытая", privacy="open")
    assert access.can_view(outsider, open_group) is True
    members.join(outsider, open_group)
    assert access.is_member(outsider, open_group) is True

    closed = _create(owner, title="Закрытая", privacy="closed")
    assert access.can_view(outsider, closed) is False
    assert access.can_view_card(outsider, closed) is True
    _error(lambda: members.join(outsider, closed), "group_closed")
    request = members.request_join(outsider, closed, message="Хочу в команду")
    assert request.user == outsider
    _error(lambda: members.request_join(outsider, closed, message="Ещё"), "group_request_exists")
    members.approve_request(owner, closed, outsider)
    assert access.can_view(outsider, closed) is True


def test_invite_accept_decline_and_duplicate():
    _, _, members = services()
    owner = _user("Владелец")
    guest = _user("Гость")
    other = _user("Другой")
    group = _create(owner, title="Приглашения", privacy="closed")
    invite = members.invite(owner, group, guest)
    assert invite.user == guest
    _error(lambda: members.invite(owner, group, guest), "group_invite_exists")
    members.accept_invite(guest, group)
    assert group.members.filter(user=guest, role="member").exists()
    assert not group.invites.filter(user=guest).exists()
    _error(lambda: members.accept_invite(other, group), "group_invite_missing")

    members.invite(owner, group, other)
    members.decline_invite(other, group)
    assert not group.invites.filter(user=other).exists()
    assert not group.members.filter(user=other).exists()


def test_request_approve_reject_and_duplicate():
    _, _, members = services()
    owner = _user("Владелец")
    first = _user("Первый")
    second = _user("Второй")
    group = _create(owner, title="Заявки", privacy="closed")
    members.request_join(first, group, message="Текст")
    members.approve_request(owner, group, first)
    assert group.members.filter(user=first).exists()
    members.request_join(second, group)
    members.reject_request(owner, group, second)
    assert not group.members.filter(user=second).exists()
    assert not group.requests.filter(user=second).exists()


def test_moderator_rights_and_owner_protection():
    _, groups, members = services()
    owner = _user("Владелец")
    moderator = _user("Модератор")
    member = _user("Участник")
    group = _create(owner, title="Роли", privacy="open")
    members.join(moderator, group)
    members.join(member, group)
    members.set_moderator(owner, group, moderator)
    assert group.members.get(user=moderator).role == "moderator"
    _error(lambda: groups.update(moderator, group, title="Нельзя"), "group_edit_forbidden")
    members.invite(moderator, group, _user("Приглашённый"))
    members.remove_member(moderator, group, member)
    assert not group.members.filter(user=member).exists()
    _error(lambda: members.remove_member(moderator, group, owner), "group_owner_protected")
    second = _user("Второй модератор")
    members.join(second, group)
    members.set_moderator(owner, group, second)
    _error(lambda: members.remove_member(moderator, group, second), "group_moderator_protected")
    members.remove_member(owner, group, moderator)
    assert not group.members.filter(user=moderator).exists()
    _error(lambda: members.set_moderator(moderator, group, member), "group_role_forbidden")


def test_transfer_owner_changes_roles():
    _, groups, members = services()
    owner = _user("Старый")
    new_owner = _user("Новый")
    group = _create(owner, title="Передача", privacy="closed")
    members.invite(owner, group, new_owner)
    members.accept_invite(new_owner, group)
    groups.transfer_owner(owner, group, new_owner)
    group.refresh_from_db()
    assert group.owner == new_owner
    assert group.members.get(user=new_owner).role == "owner"
    assert group.members.get(user=owner).role == "member"
    _error(lambda: groups.transfer_owner(new_owner, group, new_owner), "group_transfer_forbidden")


def test_leave_owner_requires_transfer():
    _, _, members = services()
    owner = _user("Владелец")
    group = _create(owner, title="Выход", privacy="open")
    _error(lambda: members.leave(owner, group), "group_owner_transfer_required")
    member = _user("Участник")
    members.join(member, group)
    members.leave(member, group)
    assert not group.members.filter(user=member).exists()


def test_archive_and_restore_read_only():
    _, groups, members = services()
    owner = _user("Владелец")
    outsider = _user("Незнакомец")
    group = _create(owner, title="Архив", privacy="open")
    groups.archive(owner, group)
    group.refresh_from_db()
    assert group.archived_at is not None
    _error(lambda: members.join(outsider, group), "group_archived")
    _error(lambda: groups.update(owner, group, title="Нельзя"), "group_archived")
    _error(lambda: members.invite(owner, group, outsider), "group_archived")
    groups.restore(owner, group)
    group.refresh_from_db()
    assert group.archived_at is None
    members.join(outsider, group)


def test_delete_only_archived_empty_group():
    _, groups, _ = services()
    owner = _user("Владелец")
    group = _create(owner, title="Удаление", privacy="open")
    _error(lambda: groups.delete(owner, group), "group_not_archived")
    groups.archive(owner, group)
    task = support_tasks.make_task(author=owner, assignee=owner, group=group)
    _error(lambda: groups.delete(owner, group), "group_has_tasks")
    task.delete()
    groups.delete(owner, group)
    group.refresh_from_db()
    assert group.deleted_at is not None
    _error(lambda: groups.delete(owner, group), "group_missing")


def test_audit_no_request_text_and_notifications():
    from apps.core.models import AuditEvent
    from apps.notify.models import Notification
    from apps.groups import notify_kinds  # noqa: F401 — регистрация видов

    owner = _user("Владелец")
    guest = _user("Гость")
    group = _create(owner, title="Журнал", privacy="closed")
    _, _, members = services()
    members.invite(owner, group, guest)
    assert Notification.objects.filter(user=guest, kind="groups.invited").exists()
    members.request_join(_user("Заявитель"), group, message="секретный текст")
    assert Notification.objects.filter(user=owner, kind="groups.requested").exists()
    requested = AuditEvent.objects.filter(action="groups.requested").first()
    assert requested is not None
    assert "секретный текст" not in str(requested.before) + str(requested.after)


def test_groups_use_required_and_revoked():
    """P1-01: без `groups.use` нельзя видеть, вступать и запрашивать; отзыв снимает доступ."""
    access, _, members = services()
    owner = _user("Владелец")
    group = _create(owner, title="Право", privacy="open")
    without = support.make_employee()
    assert access.can_view(without, group) is False
    assert access.can_view_card(without, group) is False
    _error(lambda: members.join(without, group), "groups_forbidden")

    member = support.make_with_permissions("groups.use", "groups.create")
    members.join(member, group)
    assert access.can_view(member, group) is True
    member.roles.clear()
    member.refresh_from_db()
    from apps.core.services import permissions
    permissions.forget_users([member.pk], publish=False)
    assert access.can_view(member, group) is False
    _error(lambda: members.leave(member, group), "groups_forbidden")


def test_archive_blocks_all_membership_mutations():
    """P1-02: архивная группа не меняет состав, приглашения, заявки и роли."""
    _, groups, members = services()
    owner = _user("Владелец")
    guest = _user("Гость")
    moderator = _user("Модератор")
    group = _create(owner, title="Архив состава", privacy="closed")
    members.invite(owner, group, guest)
    members.request_join(_user("Заявитель"), group, message="Заявка")
    members.invite(owner, group, moderator)
    members.accept_invite(moderator, group)
    members.set_moderator(owner, group, moderator)
    groups.archive(owner, group)
    _error(lambda: members.decline_invite(guest, group), "group_archived")
    _error(lambda: members.cancel_request(group.requests.first().user, group), "group_archived")
    _error(lambda: members.reject_request(owner, group, group.requests.first().user), "group_archived")
    _error(lambda: members.remove_member(owner, group, moderator), "group_archived")
    _error(lambda: members.unset_moderator(owner, group, moderator), "group_archived")
    _error(lambda: members.leave(moderator, group), "group_archived")
    assert group.members.filter(user=moderator, role="moderator").exists()


def test_update_duplicate_title_is_group_error():
    """P2-06: переименование в занятое название — `group_title_taken`, без сырого IntegrityError."""
    _, groups, _ = services()
    owner = _user("Владелец")
    _create(owner, title="Альфа")
    second = _create(owner, title="Бета")
    _error(lambda: groups.update(owner, second, title="альфа"), "group_title_taken")
    second.refresh_from_db()
    assert second.title == "Бета"


def test_approve_request_removes_invite():
    """P2-07: после одобрения заявки не остаётся приглашения."""
    _, _, members = services()
    owner = _user("Владелец")
    guest = _user("Гость")
    group = _create(owner, title="Заявка и приглашение", privacy="closed")
    members.request_join(guest, group)
    members.invite(owner, group, guest)
    members.approve_request(owner, group, guest)
    assert not group.invites.filter(user=guest).exists()
    assert not group.requests.filter(user=guest).exists()


def test_audit_shape_and_cancel_request():
    """P2-08/R2-04: отмена заявки и удаление участника пишут настоящие pk и решение."""
    from apps.core.models import AuditEvent

    _, groups, members = services()
    owner = _user("Владелец")
    guest = _user("Гость")
    group = _create(owner, title="Аудит", privacy="closed")
    request = members.request_join(guest, group, message="Текст")
    request_pk = request.pk
    members.cancel_request(guest, group)
    event = AuditEvent.objects.filter(action="groups.requested", object_id=str(request_pk),
                                      after__decision="cancelled").first()
    assert event is not None
    members.request_join(guest, group)
    request = group.requests.get(user=guest)
    members.approve_request(owner, group, guest)
    event = AuditEvent.objects.filter(action="groups.request_decided", object_id=str(request.pk)).first()
    assert event is not None and event.after["decision"] == "approved"
    member_pk = group.members.get(user=guest).pk
    members.remove_member(owner, group, guest)
    event = AuditEvent.objects.filter(action="groups.member_removed", object_id=str(member_pk)).first()
    assert event is not None and event.object_type == "groups.member"


def test_soft_deleted_task_blocks_group_delete():
    """P2-09: удалённая задача (deleted_at) всё ещё мешает удалению группы."""
    _, groups, _ = services()
    owner = _user("Владелец")
    group = _create(owner, title="Скрытая задача", privacy="open")
    groups.archive(owner, group)
    task = support_tasks.make_task(author=owner, assignee=owner, group=group,
                                   deleted_at=timezone.now())
    _error(lambda: groups.delete(owner, group), "group_has_tasks")
    task.delete()


def test_closed_group_hidden_from_list_and_search():
    """P1-01/P2-09: закрытая чужая группа не входит в видимый список."""
    access, _, _ = services()
    owner = _user("Владелец")
    outsider = _user("Чужой")
    closed = _create(owner, title="Скрытая", privacy="closed")
    assert closed not in access.visible_groups(outsider)
    assert closed in access.visible_groups(owner)


def test_service_validation_bounds_and_aliases():
    """P2-09: границы полей и публичные имена `set_privacy`/`member_role`."""
    access, groups, _ = services()
    owner = _user("Владелец")
    _error(lambda: groups.create(owner, title=""), "group_title_invalid")
    _error(lambda: groups.create(owner, title="x" * 201), "group_title_invalid")
    _error(lambda: groups.create(owner, title="Описание", description="x" * 5001), "group_description_invalid")
    group = _create(owner, title="Псевдонимы")
    groups.set_privacy(owner, group, "closed")
    group.refresh_from_db()
    assert group.privacy == "closed"
    assert access.member_role(owner, group) == "owner"


def test_stale_actor_and_target_state_after_block():
    """R2-01: после блокировки в другом запросе старый объект не даёт доступ и не приглашает."""
    access, groups, members = services()
    owner = _user("Владелец")
    guest = _user("Гость")
    group = _create(owner, title="Блокировка", privacy="closed")
    members.invite(owner, group, guest)
    support.model("core.User").objects.filter(pk=owner.pk).update(state="blocked")
    assert access.has_use(owner, fresh=True) is False
    assert access.can_view(owner, group) is False
    _error(lambda: groups.create(owner, title="После блокировки"), "groups_forbidden")
    fresh_owner = _user("Второй владелец")
    second = _create(fresh_owner, title="Блокировка цели", privacy="closed")
    support.model("core.User").objects.filter(pk=guest.pk).update(state="dismissed")
    _error(lambda: members.invite(fresh_owner, second, guest), "group_user_inactive")


def test_create_with_only_groups_create():
    """R2-05: `groups.create` достаточно для создания; `groups.use` не требуется."""
    access, groups, _ = services()
    user = support.make_with_permissions("groups.create")
    group = groups.create(user, title="Только создание")
    assert group.owner == user
    assert access.can_view(user, group) is False


def test_invite_existing_member_without_groups_use_rejected():
    """R2-06: членство проверяется по строке состава, а не по текущему доступу."""
    access, _, members = services()
    owner = _user("Владелец")
    member = _user("Участник")
    group = _create(owner, title="Член без права", privacy="closed")
    members.invite(owner, group, member)
    members.accept_invite(member, group)
    member.roles.clear()
    member.refresh_from_db()
    from apps.core.services import permissions
    permissions.forget_users([member.pk], publish=False)
    assert access.is_member(member, group) is False
    _error(lambda: members.invite(owner, group, member), "group_already_member")


def test_cancel_invite_unset_moderator_and_audit_rollback(monkeypatch):
    """R2-04/P2-08: успешные отмены, снятие модератора и откат при сбое аудита."""
    from apps.core.models import AuditEvent
    from apps.groups.models import Group

    _, groups, members = services()
    owner = _user("Владелец")
    guest = _user("Гость")
    group = _create(owner, title="Отмены", privacy="open")
    invite = members.invite(owner, group, guest)
    invite_pk = invite.pk
    members.cancel_invite(owner, group, guest)
    assert AuditEvent.objects.filter(action="groups.invited", object_id=str(invite_pk),
                                      after__decision="cancelled").exists()
    members.join(guest, group)
    members.set_moderator(owner, group, guest)
    members.unset_moderator(owner, group, guest)
    assert group.members.get(user=guest).role == "member"

    import apps.groups.services.groups as module

    def fail(*args, **kwargs):
        raise RuntimeError("audit down")

    monkeypatch.setattr(module.audit, "record", fail)
    before = Group.objects.count()
    with pytest.raises(RuntimeError):
        module.create(owner, title="Откат")
    assert Group.objects.count() == before


def test_notification_failure_rolls_back_invite(monkeypatch):
    """R2-04: сбой уведомления откатывает приглашение и аудит."""
    from apps.core.models import AuditEvent
    from apps.groups.models import GroupInvite

    _, _, members = services()
    owner, guest = _user("Владелец"), _user("Гость")
    group = _create(owner, title="Сбой уведомления", privacy="closed")

    import apps.groups.services.members as module

    def fail(*args, **kwargs):
        raise RuntimeError("notify down")

    monkeypatch.setattr(module.dispatch, "create", fail)
    with pytest.raises(RuntimeError):
        members.invite(owner, group, guest)
    assert not GroupInvite.objects.filter(group=group, user=guest).exists()
    assert not AuditEvent.objects.filter(action="groups.invited", after__group=group.pk).exists()
