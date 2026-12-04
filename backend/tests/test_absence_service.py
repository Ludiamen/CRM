"""Срез 025, этап 2: создание, переходы и решение по отсутствиям (SPEC-025, FR-1039…FR-1047)."""
from datetime import date, timedelta

import pytest

from apps.org.services import absences
from apps.org.services.errors import OrgError
from tests import support, support_org

pytestmark = pytest.mark.django_db

D1, D2 = date(2027, 1, 10), date(2027, 1, 12)


def _staff(**extra):
    return support.make_employee(**extra)


def _org():
    tree = support_org.make_tree({"Отдел": {}})
    employee, head, deputy = _staff(), _staff(), _staff()
    support_org.make_member(employee, tree["Отдел"])
    support_org.make_member(head, tree["Отдел"], mark="head")
    support_org.make_member(deputy, tree["Отдел"], mark="deputy")
    return employee, head, deputy


def _vacation(actor, employee, start=D1, end=D2, code="vacation"):
    return absences.create(actor, user=employee, type_code=code, start_date=start, end_date=end)


def test_employee_creates_pending_vacation():
    employee, head, _ = _org()
    row = _vacation(employee, employee)
    assert row.state == "pending" and row.author_id == employee.pk and row.approver_id is None


def test_sick_and_unpaid_approved():
    employee, _, _ = _org()
    for index, code in enumerate(("sick_leave", "unpaid_leave")):
        start = D1 + timedelta(days=index * 3)
        row = _vacation(employee, employee, start, start + timedelta(days=1), code=code)
        assert row.state == "approved"
        assert row.decided_at is not None and row.approver_id is None


def test_head_created_vacation_still_pending():
    employee, head, _ = _org()
    row = _vacation(head, employee)
    assert row.state == "pending"
    assert row.author_id == head.pk


def test_overlap_rejected_and_cancelled_ignored():
    employee, head, _ = _org()
    row = _vacation(employee, employee)
    with pytest.raises(OrgError) as error:
        _vacation(employee, employee, D1 + timedelta(days=1), D2 + timedelta(days=1))
    assert error.value.code == "overlap"
    absences.cancel(employee, row, version=row.version)
    _vacation(employee, employee, D1 + timedelta(days=1), D2 + timedelta(days=1))


def test_no_approver_blocks_vacation():
    tree = support_org.make_tree({"Без руководителя": {}})
    employee = _staff()
    support_org.make_member(employee, tree["Без руководителя"])
    with pytest.raises(OrgError) as error:
        _vacation(employee, employee)
    assert error.value.code == "no_approver"


def test_foreign_target_rejected():
    employee, _, _ = _org()
    stranger = _staff()
    with pytest.raises(OrgError) as error:
        _vacation(stranger, employee)
    assert error.value.code == "forbidden"


def test_pending_edit_and_type_change():
    employee, head, _ = _org()
    row = _vacation(employee, employee)
    changed = absences.update(employee, row, version=row.version, type_code="vacation",
                              start_date=D1 + timedelta(days=1), end_date=D2 + timedelta(days=1), reason="уточнил")
    assert changed.state == "pending" and changed.version == 2
    approved = absences.update(employee, changed, version=changed.version, type_code="sick_leave",
                               start_date=D1, end_date=D2)
    assert approved.state == "approved" and approved.approver_id is None


def test_approved_edit_returns_to_pending():
    employee, head, _ = _org()
    row = _vacation(employee, employee)
    approved = absences.decide(head, row, version=row.version, approve=True)
    assert approved.state == "approved"
    changed = absences.update(employee, approved, version=approved.version, type_code="vacation",
                              start_date=D1 + timedelta(days=2), end_date=D2 + timedelta(days=2))
    assert changed.state == "pending" and changed.approver_id is None


def test_reject_requires_comment_and_approve_records_actor():
    employee, head, _ = _org()
    row = _vacation(employee, employee)
    with pytest.raises(OrgError) as error:
        absences.decide(head, row, version=row.version, approve=False)
    assert error.value.code == "comment_required"
    approved = absences.decide(head, row, version=row.version, approve=True)
    assert approved.approver_id == head.pk and approved.decided_at is not None


def test_stale_version_rejected():
    employee, head, _ = _org()
    row = _vacation(employee, employee)
    with pytest.raises(OrgError) as error:
        absences.decide(head, row, version=row.version + 1, approve=True)
    assert error.value.code == "stale_version"


def test_rejected_and_cancelled_immutable():
    employee, head, _ = _org()
    row = _vacation(employee, employee)
    rejected = absences.decide(head, row, version=row.version, approve=False, comment="нет")
    with pytest.raises(OrgError):
        absences.update(employee, rejected, version=rejected.version, type_code="vacation",
                        start_date=D1, end_date=D2)
    with pytest.raises(OrgError):
        absences.cancel(employee, rejected, version=rejected.version)
    another = _vacation(employee, employee, D2 + timedelta(days=1), D2 + timedelta(days=2))
    assert absences.cancel(employee, another, version=another.version).state == "cancelled"


def test_audit_has_no_type_reason_or_comment():
    import json

    employee, head, _ = _org()
    row = _vacation(employee, employee, code="sick_leave")
    event = support.model("core.AuditEvent").objects.filter(
        action="absence.created", object_id=str(row.pk)).latest("pk")
    text = json.dumps(event.after, ensure_ascii=False)
    assert "sick" not in text and "боль" not in text and "причина" not in text


def test_type_change_normalizes_decision_fields():
    employee, head, _ = _org()
    row = _vacation(employee, employee)
    changed = absences.update(employee, row, version=row.version, type_code="sick_leave",
                              start_date=D1, end_date=D2)
    assert changed.state == "approved"
    assert changed.approver_id is None and changed.decided_at is not None
    assert changed.decision_comment == ""


def test_preliminary_copy_does_not_block_overlap():
    from apps.org.models import Absence, AbsenceType

    employee, _, _ = _org()
    Absence.objects.create(user=employee, type=AbsenceType.objects.get(code="unavailable"),
                           start_date=D1, end_date=D2, state="approved", legacy_stage="preliminary")
    row = _vacation(employee, employee)
    assert row.pk


def test_parent_head_cannot_create_for_child_member():
    parent = support_org.make_tree({"Родитель": {}})
    child = support_org.make_tree({"Ребёнок": {}}, parent=parent["Родитель"])["Ребёнок"]
    employee, head = _staff(), _staff()
    support_org.make_member(employee, child)
    support_org.make_member(head, parent["Родитель"], mark="head")
    with pytest.raises(OrgError) as error:
        _vacation(head, employee)
    assert error.value.code == "forbidden"


def test_admin_edit_and_cancel_policy():
    employee, head, _ = _org()
    admin = support.make_admin()
    row = _vacation(employee, employee)
    with pytest.raises(OrgError) as error:
        absences.update(admin, row, version=row.version, type_code="vacation", start_date=D1, end_date=D2)
    assert error.value.code == "forbidden"
    assert absences.cancel(admin, row, version=row.version).state == "cancelled"
    another = _vacation(employee, employee, D2 + timedelta(days=1), D2 + timedelta(days=2))
    approved = absences.decide(head, another, version=another.version, approve=True)
    assert absences.update(admin, approved, version=approved.version, type_code="vacation",
                           start_date=D1, end_date=D2).state == "pending"


def test_resync_pending_counts_without_per_row_queries(django_assert_max_num_queries):
    employee, head, _ = _org()
    _vacation(employee, employee)
    with django_assert_max_num_queries(40):
        assert absences.resync_pending() == 1


def test_epoch_preserved_when_current_coverage_remains():
    from datetime import date

    employee, head, _ = _org()
    today = date.today()
    row = _vacation(employee, employee, today, today, code="sick_leave")
    assert row.release_epoch == 1
    edited = absences.update(employee, row, version=row.version, type_code="sick_leave",
                             start_date=today, end_date=today + timedelta(days=1), reason="продлил")
    assert edited.release_epoch == 1
    moved = absences.update(employee, edited, version=edited.version, type_code="sick_leave",
                            start_date=today + timedelta(days=5), end_date=today + timedelta(days=6))
    assert moved.release_epoch == 2
