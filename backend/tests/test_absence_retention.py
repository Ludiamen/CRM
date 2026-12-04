"""Срез 025, этап 5: сроки хранения отсутствий (SPEC-025, FR-1053, NFR-799)."""
from datetime import date

import pytest

from apps.org.models import Absence, AbsenceSettings, AbsenceType
from apps.org.tasks import _add_months, purge_history, purge_reasons
from tests import support

pytestmark = pytest.mark.django_db


def _row(reason="причина", comment="комментарий", end=date(2020, 1, 31)):
    user = support.make_employee()
    return Absence.objects.create(user=user, type=AbsenceType.objects.get(code="sick_leave"),
                                  start_date=end, end_date=end, state="approved", author=user,
                                  reason=reason, decision_comment=comment)


def test_calendar_month_clamps_day():
    assert _add_months(date(2024, 1, 31), 1) == date(2024, 2, 29)
    assert _add_months(date(2024, 2, 29), 12) == date(2025, 2, 28)


def test_purge_reasons_and_history_are_idempotent():
    row = _row()
    settings = AbsenceSettings.objects.get(pk=1)
    settings.reason_retention_months, settings.history_retention_months = 12, 36
    settings.save(update_fields=["reason_retention_months", "history_retention_months"])
    assert purge_reasons() == 1
    assert purge_reasons() == 0
    row.refresh_from_db()
    assert row.reason == "" and row.decision_comment == ""
    assert purge_history() == 1
    assert purge_history() == 0
    assert not Absence.objects.filter(pk=row.pk).exists()
