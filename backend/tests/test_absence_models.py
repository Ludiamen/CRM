"""Срез 025, этап 1: модели отсутствий, типы, настройки и сброс (SPEC-025, FR-1037…FR-1039)."""
from datetime import date, timedelta

import pytest
from django.db import IntegrityError, transaction

from tests import factories

pytestmark = pytest.mark.django_db(databases=["default", "migrate"])


def _type(code="vacation"):
    from apps.org.models import AbsenceType

    return AbsenceType.objects.get(code=code)


def _absence(user, **fields):
    from apps.org.models import Absence

    values = {"user": user, "type": _type(), "start_date": date(2026, 12, 10),
              "end_date": date(2026, 12, 12), "author": user, "state": "approved"}
    values.update(fields)
    return Absence.objects.create(**values)


def test_types_seeded_and_system_hidden():
    from apps.org.models import AbsenceType

    codes = list(AbsenceType.objects.values_list("code", flat=True))
    assert codes == ["vacation", "business_trip", "sick_leave", "unpaid_leave", "unavailable"]
    assert AbsenceType.objects.get(code="vacation").requires_approval is True
    assert AbsenceType.objects.get(code="sick_leave").requires_approval is False
    assert AbsenceType.objects.get(code="unavailable").system is True
    assert AbsenceType.objects.get(code="unavailable").active is True


def test_settings_defaults_and_ranges():
    from apps.org.models import AbsenceSettings

    settings = AbsenceSettings.objects.get(pk=1)
    assert settings.reason_retention_months == 12
    assert settings.history_retention_months == 36
    with pytest.raises(IntegrityError), transaction.atomic():
        AbsenceSettings.objects.create(pk=2)
    with pytest.raises(IntegrityError), transaction.atomic():
        AbsenceSettings.objects.filter(pk=1).update(reason_retention_months=0)
    with pytest.raises(IntegrityError), transaction.atomic():
        AbsenceSettings.objects.filter(pk=1).update(history_retention_months=11)


def test_absence_dates_and_state_constraints():
    user = factories.make_user()
    with pytest.raises(IntegrityError), transaction.atomic():
        _absence(user, start_date=date(2026, 12, 12), end_date=date(2026, 12, 10))
    with pytest.raises(IntegrityError), transaction.atomic():
        _absence(user, state="unknown")
    _absence(user)


def test_absence_author_nullable_only_for_legacy():
    from apps.org.models import Absence

    user = factories.make_user()
    row = _absence(user, author=None, state="approved")
    assert row.author_id is None
    assert Absence.objects.filter(pk=row.pk).exists()


def test_release_ticket_unique():
    from apps.org.models import AbsenceReleaseTicket

    row = _absence(factories.make_user())
    AbsenceReleaseTicket.objects.create(absence=row, epoch=1, ticket_id=10, outcome="returned")
    with pytest.raises(IntegrityError), transaction.atomic():
        AbsenceReleaseTicket.objects.create(absence=row, epoch=1, ticket_id=10, outcome="skipped")


def test_stand_reset_absences():
    from apps.org import stand
    from apps.org.models import Absence, AbsenceSettings, AbsenceType
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.using("migrate").create(email="stand-absence@example.com", full_name="Стенд")
    _absence = Absence.objects.using("migrate").create(
        user=user, type=AbsenceType.objects.using("migrate").get(code="vacation"),
        start_date=date(2026, 12, 10), end_date=date(2026, 12, 12), author=user, state="approved")
    AbsenceSettings.objects.using("migrate").filter(pk=1).update(reason_retention_months=5)
    stand.stand_reset()
    assert Absence.objects.using("migrate").count() == 0
    assert AbsenceType.objects.using("migrate").count() == 5
    assert AbsenceType.objects.using("migrate").get(code="unavailable").system is True
    assert AbsenceSettings.objects.using("migrate").get(pk=1).reason_retention_months == 12
    stand.stand_reset()
    assert AbsenceSettings.objects.using("migrate").filter().count() == 1
    assert AbsenceSettings.objects.using("migrate").get(pk=1).history_retention_months == 36
