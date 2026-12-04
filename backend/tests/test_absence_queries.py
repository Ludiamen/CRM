"""Срез 025, этап 4: бюджет запросов области видимости (NFR-792)."""
from datetime import date, timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.org.models import Absence, AbsenceType
from apps.org.services import absence_visibility
from tests import support, support_org

pytestmark = pytest.mark.django_db


def _rows(user, count):
    kind = AbsenceType.objects.get(code="sick_leave")
    start = date(2027, 3, 1)
    for index in range(count):
        Absence.objects.create(user=user, type=kind, start_date=start + timedelta(days=index * 2),
                               end_date=start + timedelta(days=index * 2), state="approved", author=user)


def test_scope_queries_do_not_grow_with_rows():
    tree = support_org.make_tree({"Отдел": {}})
    viewer = support.make_employee()
    support_org.make_member(viewer, tree["Отдел"], mark="head")
    employee = support.make_employee()
    support_org.make_member(employee, tree["Отдел"])
    _rows(employee, 3)
    absence_visibility.visible_ids(viewer)
    with CaptureQueriesContext(connection) as small:
        absence_visibility.visible_ids(viewer)
    _rows(employee, 20)
    with CaptureQueriesContext(connection) as large:
        absence_visibility.visible_ids(viewer)
    assert len(small) == len(large) <= 6
