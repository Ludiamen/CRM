"""FR-894, FR-895, FR-898: контрактные тесты среза 016 (этап 2).

До реализации этапа помечены `xfail`: тест падает по причине отсутствия службы, а не синтаксиса.
После задачи этапа маркер снимается вместе с реализацией.
"""
import pytest

pytestmark = pytest.mark.django_db


def test_personal_event_is_private():
    from apps.calendar.services import access
    from tests import support

    owner = support.make_employee()
    stranger = support.make_employee()
    from django.utils import timezone

    now = timezone.now()
    event = support.model("calendar.Event").objects.create(
        calendar=support.model("calendar.Calendar").objects.create(kind="user", owner_user=owner),
        title="Личное", start_at=now, end_at=now + timezone.timedelta(hours=1), organizer=owner)
    assert access.can_view_event(owner, event)
    assert not access.can_view_event(stranger, event)


def _event(owner, *, kind="user", unit=None, title="Встреча"):
    from django.utils import timezone

    from tests import support

    now = timezone.now()
    if kind == "user":
        calendar = support.model("calendar.Calendar").objects.get_or_create(kind="user", owner_user=owner)[0]
    elif kind == "unit":
        calendar = support.model("calendar.Calendar").objects.get_or_create(kind="unit", owner_unit=unit)[0]
    else:
        calendar = support.model("calendar.Calendar").objects.get_or_create(kind="company")[0]
    return support.model("calendar.Event").objects.create(
        calendar=calendar, title=title, start_at=now, end_at=now + timezone.timedelta(hours=1),
        organizer=owner)


def test_participant_of_personal_event_sees_only_that_event():
    from apps.calendar.services import access
    from tests import support

    owner = support.make_employee()
    guest = support.make_employee()
    first = _event(owner, title="Первая")
    second = _event(owner, title="Вторая")
    support.model("calendar.EventParticipant").objects.create(event=first, user=guest, status="pending")
    assert access.can_view_event(guest, first)
    assert not access.can_view_event(guest, second)


def test_unit_event_visible_to_subtree_and_parent_manager():
    from apps.calendar.services import access
    from tests import support, support_org

    head = support.make_employee()
    member = support.make_employee()
    parent_head = support.make_employee()
    outsider = support.make_employee()
    parent = support_org.make_unit("Родительский")
    unit = support_org.make_unit("Дочерний", parent=parent)
    other = support_org.make_unit("Соседний")
    support_org.make_member(head, unit, mark="head")
    support_org.make_member(member, unit)
    support_org.make_member(parent_head, parent, mark="head")
    support_org.make_member(outsider, other)
    event = _event(head, kind="unit", unit=unit)
    assert access.can_view_event(member, event)
    assert access.can_view_event(parent_head, event)
    assert not access.can_view_event(outsider, event)
    assert access.can_edit_event(parent_head, event)


def test_admin_cannot_see_personal_event():
    from apps.calendar.services import access
    from tests import support

    owner = support.make_employee()
    admin = support.make_with_permissions("meetings.manage")
    event = _event(owner)
    assert not access.can_view_event(admin, event)


def test_company_event_visible_to_staff_and_editable_by_manager_right():
    from apps.calendar.services import access
    from tests import support

    staff = support.make_employee()
    manager = support.make_with_permissions("meetings.manage")
    event = _event(manager, kind="company")
    assert access.can_view_event(staff, event)
    assert access.can_edit_event(manager, event)
    assert not access.can_edit_event(staff, event)
