"""Срез 026, этап 2: получатели рабочего отчёта (SPEC-026, FR-1061, NFR-802)."""
import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.org.services import approvers, reports
from tests import support, support_org

pytestmark = pytest.mark.django_db


def _staff(**extra):
    return support.make_employee(**extra)


def test_direct_head_and_deputy():
    tree = support_org.make_tree({"Отдел": {}})
    employee, head, deputy = _staff(), _staff(), _staff()
    support_org.make_member(employee, tree["Отдел"])
    support_org.make_member(head, tree["Отдел"], mark="head")
    support_org.make_member(deputy, tree["Отдел"], mark="deputy")
    rows = reports.recipients_for(employee)
    assert {(row["user"].pk, row["basis"]) for row in rows} == {(head.pk, "head"), (deputy.pk, "deputy")}
    assert all(row["unit"].pk == tree["Отдел"].pk for row in rows)


def test_invited_head_does_not_stop_fallback():
    tree = support_org.make_tree({"Отдел": {"Команда": {"team:Группа": {}}}})
    employee, invited, parent_head = _staff(), _staff(state="invited"), _staff()
    support_org.make_member(employee, tree["Группа"])
    support_org.make_member(invited, tree["Группа"], mark="head")
    support_org.make_member(parent_head, tree["Отдел"], mark="head")
    rows = reports.recipients_for(employee)
    assert [row["user"].pk for row in rows] == [parent_head.pk]
    assert rows[0]["basis"] == "head"


def test_upstream_level_and_admin_fallback():
    tree = support_org.make_tree({"Верх": {"Низ": {}}})
    employee, head = _staff(), _staff()
    support_org.make_member(employee, tree["Низ"])
    support_org.make_member(head, tree["Верх"], mark="deputy")
    rows = reports.recipients_for(employee)
    assert [(row["user"].pk, row["basis"]) for row in rows] == [(head.pk, "deputy")]

    empty = support_org.make_tree({"Без руководителя": {}})["Без руководителя"]
    lonely = _staff()
    support_org.make_member(lonely, empty)
    assert reports.recipients_for(lonely) == []
    admin = support.make_admin()
    rows = reports.recipients_for(lonely)
    assert [(row["user"].pk, row["basis"], row["unit"]) for row in rows] == [(admin.pk, "manage", None)]


def test_dedup_strongest_basis_and_path():
    tree = support_org.make_tree({"Первый": {}, "Второй": {}})
    employee, boss = _staff(), _staff()
    support_org.make_member(employee, tree["Первый"])
    support_org.make_member(employee, tree["Второй"])
    support_org.make_member(boss, tree["Первый"], mark="deputy")
    support_org.make_member(boss, tree["Второй"], mark="head")
    rows = reports.recipients_for(employee)
    assert len(rows) == 1
    assert rows[0]["basis"] == "head"
    assert rows[0]["unit"].pk == tree["Второй"].pk


def test_batch_many_no_per_user_queries():
    tree = support_org.make_tree({"Отдел": {}})
    head = _staff()
    support_org.make_member(head, tree["Отдел"], mark="head")
    small = [_staff() for _ in range(3)]
    large = [_staff() for _ in range(20)]
    for person in small + large:
        support_org.make_member(person, tree["Отдел"])
    with CaptureQueriesContext(connection) as few:
        reports.recipients_for_many([person.pk for person in small])
    with CaptureQueriesContext(connection) as many:
        reports.recipients_for_many([person.pk for person in large])
    assert set(reports.recipients_for_many([person.pk for person in small])) == {person.pk for person in small}
    assert all(rows and rows[0]["user"].pk == head.pk for rows in
               reports.recipients_for_many([person.pk for person in large]).values())
    assert len(many.captured_queries) == len(few.captured_queries)
    assert len(many.captured_queries) <= 6


def test_eligible_approvers_025_unchanged():
    tree = support_org.make_tree({"Отдел": {}})
    employee, invited, head = _staff(), _staff(state="invited"), _staff()
    support_org.make_member(employee, tree["Отдел"])
    support_org.make_member(invited, tree["Отдел"], mark="head")
    support_org.make_member(head, tree["Отдел"], mark="head")
    assert {person.pk for person in approvers.eligible_approvers(employee)} == {invited.pk, head.pk}


def test_allowed_states_none_keeps_025_policy():
    tree = support_org.make_tree({"Отдел": {}})
    employee, invited = _staff(), _staff(state="invited")
    support_org.make_member(employee, tree["Отдел"])
    support_org.make_member(invited, tree["Отдел"], mark="head")
    rows = approvers.eligible_with_basis(employee, allowed_states=None)
    assert [(row["user"].pk, row["basis"]) for row in rows] == [(invited.pk, "head")]
    assert reports.recipients_for(employee) == []