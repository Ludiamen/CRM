"""Срез 025, этап 1: перенос старых отметок и граф миграции (SPEC-025, FR-1049)."""
import importlib
from datetime import date, datetime, timedelta
from unittest import mock
from zoneinfo import ZoneInfo

import pytest
from django.db import connections, transaction
from django.db.migrations.loader import MigrationLoader

from tests import factories

pytestmark = pytest.mark.django_db

MIGRATION_DAY = date(2026, 12, 4)
MOSCOW = ZoneInfo("Europe/Moscow")


def _prepare():
    from apps.org.models import Absence, AbsenceReleaseTicket, AbsenceSettings

    AbsenceReleaseTicket.objects.all().delete()
    Absence.objects.all().delete()
    AbsenceSettings.objects.filter(pk=1).update(legacy_migrated_at=None)


def _copy(day=MIGRATION_DAY):
    module = importlib.import_module("apps.org.migrations.0003_absences")

    class Schema:
        class connection:
            alias = "default"

    with mock.patch.object(module.timezone, "localdate", return_value=day):
        module.copy_legacy(__import__("django.apps", fromlist=["apps"]).apps, Schema)


def _user(**fields):
    user = factories.make_user()
    for name, value in fields.items():
        setattr(user, name, value)
    user.save(update_fields=list(fields))
    return user


def test_null_author_and_timestamp():
    from apps.org.models import Absence

    _prepare()
    user = _user(unavailable_until=date(2026, 12, 10), unavailable_at=None, unavailable_note="до врача")
    _copy()
    row = Absence.objects.get(user=user)
    assert row.author_id is None
    assert row.start_date == MIGRATION_DAY
    assert row.end_date == date(2026, 12, 10)
    assert row.reason == "до врача"
    assert row.legacy_stage == "preliminary"
    assert row.migrated_from_at is None
    assert row.created_at is not None


def test_future_end_starts_at_migration_date_and_archives_past():
    from apps.org.models import Absence

    _prepare()
    future = _user(unavailable_until=date(2026, 12, 9))
    past = _user(unavailable_until=date(2020, 1, 2), unavailable_at=datetime(2020, 1, 1, 9, tzinfo=MOSCOW))
    _copy()
    current = Absence.objects.get(user=future)
    assert current.start_date == MIGRATION_DAY
    archived = Absence.objects.get(user=past)
    assert archived.start_date == archived.end_date == date(2020, 1, 2)
    assert archived.release_applied_at is not None


def test_split_366_without_gaps():
    from apps.org.models import Absence

    _prepare()
    end = MIGRATION_DAY + timedelta(days=400)
    user = _user(unavailable_until=end)
    _copy()
    rows = list(Absence.objects.filter(user=user).order_by("start_date"))
    assert len(rows) == 2
    assert rows[0].start_date == MIGRATION_DAY
    assert rows[0].end_date == MIGRATION_DAY + timedelta(days=365)
    assert rows[1].start_date == rows[0].end_date + timedelta(days=1)
    assert rows[1].end_date == end


def test_date_max_end_does_not_overflow():
    from apps.org.models import Absence

    _prepare()
    user = _user(unavailable_until=date.max)
    day = date.max - timedelta(days=5)
    _copy(day=day)
    row = Absence.objects.get(user=user)
    assert row.start_date == day
    assert row.end_date == date.max


def test_short_range_in_last_year_is_continuous():
    from apps.org.models import Absence

    _prepare()
    day = date(9999, 12, 20)
    user = _user(unavailable_until=date.max)
    _copy(day=day)
    row = Absence.objects.get(user=user)
    assert row.start_date == day and row.end_date == date.max


def test_repeat_uses_marker_without_duplicates():
    from apps.org.models import Absence, AbsenceSettings

    _prepare()
    user = _user(unavailable_until=MIGRATION_DAY + timedelta(days=3))
    _copy()
    before = list(Absence.objects.filter(user=user).order_by("pk").values_list("pk", "start_date", "end_date"))
    marker = AbsenceSettings.objects.get(pk=1).legacy_migrated_at
    _copy()
    after = list(Absence.objects.filter(user=user).order_by("pk").values_list("pk", "start_date", "end_date"))
    assert after == before
    assert AbsenceSettings.objects.get(pk=1).legacy_migrated_at == marker


def test_upgrade_from_historical_apps():
    from apps.org.models import Absence, AbsenceSettings

    _prepare()
    loader = MigrationLoader(connections["default"], ignore_no_migrations=True)
    state = loader.project_state([("org", "0003_absences")])
    User = state.apps.get_model("core", "User")
    user = User.objects.create(email="legacy-upgrade@example.com", full_name="Легаси",
                               unavailable_until=date(2026, 12, 10), unavailable_note="старая отметка")
    module = importlib.import_module("apps.org.migrations.0003_absences")

    class Schema:
        class connection:
            alias = "default"

    with mock.patch.object(module.timezone, "localdate", return_value=MIGRATION_DAY):
        module.copy_legacy(state.apps, Schema)
    row = Absence.objects.get(user_id=user.pk)
    assert row.reason == "старая отметка"
    assert row.created_at is not None
    assert row.legacy_stage == "preliminary"
    assert AbsenceSettings.objects.get(pk=1).legacy_migrated_at is not None


def test_preliminary_marked_and_marker():
    from apps.org.models import Absence, AbsenceSettings

    _prepare()
    user = _user(unavailable_until=MIGRATION_DAY + timedelta(days=2))
    _copy()
    assert Absence.objects.get(user=user).legacy_stage == "preliminary"
    assert AbsenceSettings.objects.get(pk=1).legacy_migrated_at is not None


def test_no_core_0021_before_cutover():
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "apps" / "core" / "migrations" / "0021_remove_unavailability.py"
    assert not path.exists()


def test_clean_database_graph():
    loader = MigrationLoader(connections["default"], ignore_no_migrations=True)
    dependencies = loader.disk_migrations[("org", "0003_absences")].dependencies
    assert ("org", "0002_initial_data") in dependencies
    assert ("core", "0020_groups_permissions") in dependencies
