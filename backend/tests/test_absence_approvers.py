"""Срез 025, этап 2: допустимые согласующие (SPEC-025, FR-1042)."""
import pytest

from apps.org.services import approvers
from tests import factories, support, support_org

pytestmark = pytest.mark.django_db


def _staff(**extra):
    return support.make_employee(**extra)


def test_direct_head_and_deputy():
    tree = support_org.make_tree({"Отдел": {}})
    employee, head, deputy = _staff(), _staff(), _staff()
    support_org.make_member(employee, tree["Отдел"])
    support_org.make_member(head, tree["Отдел"], mark="head")
    support_org.make_member(deputy, tree["Отдел"], mark="deputy")
    people = approvers.eligible_approvers(employee)
    assert [p.pk for p in people] == sorted([head.pk, deputy.pk])


def test_multiple_memberships_union_of_direct_heads():
    tree = support_org.make_tree({"Первый": {}, "Второй": {}})
    employee, first, second = _staff(), _staff(), _staff()
    support_org.make_member(employee, tree["Первый"])
    support_org.make_member(employee, tree["Второй"])
    support_org.make_member(first, tree["Первый"], mark="head")
    support_org.make_member(second, tree["Второй"], mark="head")
    assert {p.pk for p in approvers.eligible_approvers(employee)} == {first.pk, second.pk}


def test_excludes_employee_and_author_then_falls_back():
    tree = support_org.make_tree({"Отдел": {"Команда": {}}})
    employee, author, higher = _staff(), _staff(), _staff()
    support_org.make_member(employee, tree["Команда"])
    support_org.make_member(employee, tree["Отдел"], mark="head")  # сам сотрудник — руководитель
    support_org.make_member(author, tree["Отдел"], mark="head")
    support_org.make_member(higher, support_org.root_unit(), mark="head")
    people = approvers.eligible_approvers(employee, author=author)
    assert [p.pk for p in people] == [higher.pk]


def test_admin_fallback_and_empty_set():
    tree = support_org.make_tree({"Без руководителя": {}})
    employee = _staff()
    support_org.make_member(employee, tree["Без руководителя"])
    assert approvers.eligible_approvers(employee) == []
    admin = support.make_admin()
    assert [p.pk for p in approvers.eligible_approvers(employee)] == [admin.pk]


def test_dismissed_head_is_not_approver():
    tree = support_org.make_tree({"Отдел": {}})
    employee, head = _staff(), _staff(state="dismissed")
    support_org.make_member(employee, tree["Отдел"])
    support_org.make_member(head, tree["Отдел"], mark="head")
    assert approvers.eligible_approvers(employee) == []


def test_inherited_unit_org_manage_is_approver():
    tree = support_org.make_tree({"Без руководителя": {}})
    employee, admin = _staff(), _staff()
    support_org.make_member(employee, tree["Без руководителя"])
    support_org.make_member(admin, tree["Без руководителя"])
    role = factories.make_role(permissions=("org.manage",))
    support_org.make_unit_role(tree["Без руководителя"], role)
    assert [p.pk for p in approvers.eligible_approvers(employee)] == [admin.pk]


def test_dismissed_unit_admin_is_not_approver():
    tree = support_org.make_tree({"Без руководителя": {}})
    employee, admin = _staff(), _staff(state="dismissed")
    support_org.make_member(employee, tree["Без руководителя"])
    support_org.make_member(admin, tree["Без руководителя"])
    role = factories.make_role(permissions=("org.manage",))
    support_org.make_unit_role(tree["Без руководителя"], role)
    assert approvers.eligible_approvers(employee) == []


def test_child_role_does_not_make_parent_member_approver():
    parent = support_org.make_tree({"Родитель": {}})
    child = support_org.make_tree({"Ребёнок": {}}, parent=parent["Родитель"])["Ребёнок"]
    employee, parent_member = _staff(), _staff()
    support_org.make_member(employee, child)
    support_org.make_member(parent_member, parent["Родитель"])
    role = factories.make_role(permissions=("org.manage",))
    support_org.make_unit_role(child, role)
    assert approvers.eligible_approvers(employee) == []
