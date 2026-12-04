"""Срез 025, этап 3: занятость, обрезка окна и preliminary (SPEC-025, FR-1048)."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from apps.org.models import Absence, AbsenceType
from apps.org.services import availability
from tests import support

pytestmark = pytest.mark.django_db
MOSCOW = ZoneInfo("Europe/Moscow")
DAY = date(2027, 2, 10)


def _row(user, start, end, *, state="approved", stage=None):
    return Absence.objects.create(user=user, type=AbsenceType.objects.get(code="sick_leave"),
                                  start_date=start, end_date=end, state=state, author=user,
                                  legacy_stage=stage)


def test_pending_and_preliminary_are_not_busy():
    user = support.make_employee()
    _row(user, DAY, DAY, state="pending")
    _row(user, DAY, DAY, stage="preliminary")
    assert availability.is_unavailable(user, DAY) is False
    assert availability.unavailable_ids([user.pk], DAY) == set()


def test_approved_covers_inclusive_dates():
    user = support.make_employee()
    _row(user, DAY, DAY + timedelta(days=2))
    assert availability.is_unavailable(user, DAY)
    assert availability.is_unavailable(user, DAY + timedelta(days=2))
    assert not availability.is_unavailable(user, DAY + timedelta(days=3))
    assert availability.unavailable_ids([user.pk], DAY) == {user.pk}


def test_busy_ranges_clip_window_and_merge():
    user = support.make_employee()
    _row(user, DAY - timedelta(days=2), DAY + timedelta(days=1))
    start = datetime.combine(DAY, datetime.min.time(), tzinfo=MOSCOW)
    end = start + timedelta(days=3)
    assert availability.busy_ranges([user.pk], start, end) == {user.pk: [(DAY, DAY + timedelta(days=1))]}
