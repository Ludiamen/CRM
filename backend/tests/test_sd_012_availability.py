"""T-12202: недоступность через отсутствия и возврат заявок (FR-765, FR-1048)."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.org.services import absences
from apps.org.services.errors import OrgError
from tests import support, support_org
from tests.support_servicedesk import make_queue, make_rule, make_ticket

pytestmark = pytest.mark.django_db


def _member(queue, name):
    user = support.make_employee(full_name=name)
    support_org.make_member(user, queue.unit)
    return user


def test_employee_absence_makes_unavailable_and_cancel_restores():
    from apps.org.services import availability

    user = support.make_employee()
    today = timezone.localdate()
    row = absences.create(user, user=user, type_code="sick_leave", start_date=today,
                          end_date=today + timedelta(days=3))
    assert availability.is_unavailable(user) is True
    absences.cancel(user, row, version=row.version)
    assert availability.is_unavailable(user) is False


def test_foreign_employee_cannot_create_but_head_can():
    queue = make_queue()
    head = support.make_employee(full_name="Руководитель")
    support_org.make_member(head, queue.unit, mark="head")
    worker = _member(queue, "Сотрудник")
    foreign = support.make_employee()
    today = timezone.localdate()
    with pytest.raises(OrgError):
        absences.create(foreign, user=worker, type_code="sick_leave", start_date=today, end_date=today)
    row = absences.create(head, user=worker, type_code="sick_leave", start_date=today, end_date=today)
    assert row.state == "approved"


def test_activation_returns_open_tickets_to_queue(django_capture_on_commit_callbacks):
    queue = make_queue()
    worker = _member(queue, "Исполнитель")
    colleague = _member(queue, "Коллега")
    make_rule(queue, "evenly")
    ticket = make_ticket(queue=queue, kind="in_progress", assignee=worker)
    today = timezone.localdate()
    with django_capture_on_commit_callbacks(execute=True):
        row = absences.create(worker, user=worker, type_code="sick_leave", start_date=today, end_date=today)
    ticket.refresh_from_db()
    assert ticket.assignee_id == colleague.pk
    row.refresh_from_db()
    assert row.release_applied_epoch == row.release_epoch
