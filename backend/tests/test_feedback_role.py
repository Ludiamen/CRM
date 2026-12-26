"""Срез 045: роль «Развитие портала» и назначение Василькову (FR-1309, FR-1312)."""
import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from tests import factories, support
from tests.support import model

pytestmark = pytest.mark.django_db


def test_setup_feedback_role_is_idempotent_and_preserves_roles():
    admin = support.make_admin()
    existing = factories.make_role(name="Внешняя роль", permissions=("audit.view",))
    target = support.make_employee(email="vasilkov@gazpromvrn.ru", full_name="Васильков Максим Владимирович",
                                   roles=[existing])
    call_command("setup_feedback_role")
    role = model("core.Role").objects.get(name="Развитие портала")
    assert role.is_builtin is False
    assert support.model("core.Role").objects.filter(is_builtin=True).count() == 3
    assert list(role.permissions.values_list("code", flat=True)) == ["feedback.manage"]
    target.refresh_from_db()
    assert set(target.roles.values_list("name", flat=True)) == {"Внешняя роль", "Развитие портала"}
    assert model("core.AuditEvent").objects.filter(action="role.created").exists()
    call_command("setup_feedback_role")
    target.refresh_from_db()
    assert model("core.Role").objects.filter(name="Развитие портала").count() == 1
    assert set(target.roles.values_list("name", flat=True)) == {"Внешняя роль", "Развитие портала"}


def test_setup_feedback_role_requires_single_vasilkov_and_permission():
    support.make_admin()
    support.make_employee(email="vasilkov@gazpromvrn.ru")
    support.make_employee(email="vasilkov2@gazpromvrn.ru")
    with pytest.raises(CommandError):
        call_command("setup_feedback_role")


def test_role_opens_backlog_and_polls_but_not_feed_moderation():
    admin = support.make_admin()
    target = support.make_employee(email="vasilkov@gazpromvrn.ru")
    call_command("setup_feedback_role")
    client = support.logged_in(target)
    assert client.get("/feedback/backlog/").status_code == 200
    assert client.get("/polls/new/").status_code == 200
    assert client.get("/settings/feed/").status_code == 403
    assert client.get("/polls/").status_code == 200
    assert client.get("/feedback/").status_code == 200
