"""Срез 025, этап 5: уведомления отсутствий (SPEC-025, FR-1050, NFR-796)."""
from datetime import date

import pytest

from apps.org.services import absences
from tests import support, support_org

pytestmark = pytest.mark.django_db


def _org():
    tree = support_org.make_tree({"Отдел": {}})
    employee, head = support.make_employee(), support.make_employee()
    support_org.make_member(employee, tree["Отдел"])
    support_org.make_member(head, tree["Отдел"], mark="head")
    return employee, head


def test_requested_and_decided_are_once_per_version(django_capture_on_commit_callbacks):
    from apps.notify.models import Notification

    employee, head = _org()
    with django_capture_on_commit_callbacks(execute=True):
        row = absences.create(employee, user=employee, type_code="vacation",
                              start_date=date(2027, 1, 10), end_date=date(2027, 1, 11))
    requested = Notification.objects.filter(user=head, kind="org.absence_requested", object_ref__contains=f":{row.pk}:")
    assert requested.count() == 1
    with django_capture_on_commit_callbacks(execute=True):
        absences.decide(head, row, version=row.version, approve=True)
    assert Notification.objects.filter(user=employee, kind="org.absence_decided",
                                       object_ref__contains=f":{row.pk}:").count() == 1


def test_external_text_has_no_type_or_reason():
    from apps.org import notify_kinds

    kind = next(item for item in notify_kinds.notification_kinds() if item.code == "org.absence_decided")
    text = kind.external_text_of("org.absence:1:2:decided")
    assert "Решение" in text and "боль" not in text and "отпуск" not in text
