"""Срез 025, этап 1: перенос старых отметок и граф миграции (SPEC-025, FR-1049)."""
import importlib
from datetime import date, datetime, timedelta, timezone as dt_timezone

import pytest

from tests import factories

pytestmark = pytest.mark.django_db


def _copy():
    from apps.org.models import Absence, AbsenceReleaseTicket, AbsenceSettings

    AbsenceReleaseTicket.objects.all().delete()
    Absence.objects.all().delete()
    AbsenceSettings.objects.filter(pk=1).update(legacy_migrated_at=None)
    module = importlib.import_module("apps.org.migrations.0003_absences")

    class Schema:
        class connection:
            alias = "default"

    module.copy_legacy(__import__("django.apps", fromlist=["apps"]).apps, Schema)


def _user(**fields):
    user = factories.make_user()
    for name, value in fields.items():
        setattr(user, name, value)
    user.save(update_fields=list(fields))
    return user


def test_null_author_and_timestamp():
    from apps.org.models import Absence

    user = _user(unavailable_until=date(2026, 12, 10), unavailable_at=None, unavailable_note="до врача")
    _copy()
    row = Absence.objects.get(user=user)
    assert row.author_id is None
    assert row.start_date == date.today()
    assert row.end_date == date(2026, 12, 10)
    assert row.reason == "до врача"
    assert row.legacy_stage == "preliminary"
    assert row.migrated_from_at is None
    assert row.created_at is not None


def test_future_end_starts_at_migration_date_and_archives_past():
    from apps.org.models import Absence

    future = _user(unavailable_until=date.today() + timedelta(days=5))
    past = _user(unavailable_until=date(2020, 1, 2), unavailable_at=datetime(2020, 1, 1, 9, tzinfo=dt_timezone.utc))
    _copy()
    current = Absence.objects.get(user=future)
    assert current.start_date == date.today()
    archived = Absence.objects.get(user=past)
    assert archived.start_date == archived.end_date == date(2020, 1, 2)
    assert archived.release_applied_at is not None


def test_split_366_without_gaps():
    from apps.org.models import Absence

    start = date.today()
    end = start + timedelta(days=400)
    user = _user(unavailable_until=end)
    _copy()
    rows = list(Absence.objects.filter(user=user).order_by("start_date"))
    assert len(rows) == 2
    assert rows[0].start_date == start
    assert rows[0].end_date == start + timedelta(days=365)
    assert rows[1].start_date == rows[0].end_date + timedelta(days=1)
    assert rows[1].end_date == end


def test_repeat_uses_marker_without_duplicates():
    from apps.org.models import Absence

    user = _user(unavailable_until=date.today() + timedelta(days=3))
    _copy()
    _copy()
    assert Absence.objects.filter(user=user).count() == 1


def test_clean_database_graph():
    from django.db import connections
    from django.db.migrations.loader import MigrationLoader

    loader = MigrationLoader(connections["default"], ignore_no_migrations=True)
    dependencies = loader.disk_migrations[("org", "0003_absences")].dependencies
    assert ("org", "0002_initial_data") in dependencies
    assert ("core", "0020_groups_permissions") in dependencies
