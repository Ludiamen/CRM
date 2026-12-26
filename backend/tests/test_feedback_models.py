"""Срез 045: модели, ограничения, право, меню и миграции обратной связи (FR-1309, FR-1312)."""
import pytest
from django.db import IntegrityError, transaction

from tests import support
from tests.support import model

pytestmark = pytest.mark.django_db


def _user():
    return support.make_employee()


def _item(user=None):
    return model("feedback.FeedbackItem").objects.create(
        author=user or _user(), kind="remark", title="Замечание", text="Текст")


def test_models_choices_constraints_and_unique_support():
    FeedbackItem = model("feedback.FeedbackItem")
    FeedbackSupport = model("feedback.FeedbackSupport")
    user = _user()
    item = _item(user)
    assert item.status == "new" and item.rank == 0
    with pytest.raises(IntegrityError), transaction.atomic():
        FeedbackItem.objects.create(author=user, kind="other", title="т", text="т")
    with pytest.raises(IntegrityError), transaction.atomic():
        FeedbackItem.objects.create(author=user, kind="idea", title="т", text="т", status="other")
    FeedbackSupport.objects.create(item=item, user=_user())
    with pytest.raises(IntegrityError), transaction.atomic():
        FeedbackSupport.objects.create(item=item, user=user)
    assert FeedbackSupport.objects.filter(item=item).count() == 1


def test_feedback_manage_permission_only_on_portal_admin_and_three_builtin_roles():
    Permission, Role = model("core.Permission"), model("core.Role")
    permission = Permission.objects.get(code="feedback.manage")
    assert permission.title == "Вести обратную связь, backlog и опросы"
    role = Role.objects.get(name=support.ADMIN_ROLE, is_builtin=True)
    assert permission in role.permissions.all()
    assert Role.objects.filter(is_builtin=True).count() == 3
    assert [r.name for r in Role.objects.filter(permissions=permission).distinct()] == [support.ADMIN_ROLE]
    for name in (support.MANAGER_ROLE, support.STAFF_ROLE):
        assert permission not in Role.objects.get(name=name).permissions.all()


def test_menu_has_feedback_item_for_every_employee():
    from apps.core.services import permissions

    employee = support.make_employee()
    items = permissions.menu_for(employee)
    feedback = [item for item in items if item["url"] == "/feedback/"]
    assert len(feedback) == 1
    assert feedback[0]["title"] == "Обратная связь" and feedback[0]["order"] == 9
    assert feedback[0]["icon"] == "icons/feedback.html"
    assert len(permissions.menu_for(support.make_admin())) == 38


def test_stored_file_purpose_and_poll_option_link():
    StoredFile = model("core.StoredFile")
    assert "feedback" in StoredFile.Purpose.values
    PollOption = model("polls.PollOption")
    field = PollOption._meta.get_field("feedback_item")
    assert field.null and field.remote_field.on_delete.__name__ == "SET_NULL"
    assert field.remote_field.related_name == "poll_options"
