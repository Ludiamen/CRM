"""Срез 025, этап 1: реальный апгрейд схемы с историческими apps (FR-1049, NFR-797)."""
import importlib
import uuid
from datetime import date, datetime, timedelta
from unittest import mock
from zoneinfo import ZoneInfo

import pytest
from django.db import connections
from django.db.migrations.executor import MigrationExecutor
from psycopg import sql

MOSCOW = ZoneInfo("Europe/Moscow")


@pytest.fixture(name="real_db")
def real_db_fixture(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock():
        yield


@pytest.fixture(name="migration_db")
def migration_db_fixture(real_db):
    owner = connections["migrate"]
    saved_name = owner.settings_dict["NAME"]
    probe = f"crm_mig025_{uuid.uuid4().hex[:12]}"
    created = False
    owner.close()
    try:
        with owner._nodb_cursor() as cursor:
            cursor.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(probe)))
        created = True
        owner.settings_dict["NAME"] = probe
        yield owner
    finally:
        owner.close()
        try:
            if created:
                with owner._nodb_cursor() as cursor:
                    cursor.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(probe)))
        finally:
            owner.settings_dict["NAME"] = saved_name


def _copy_current(alias="migrate"):
    module = importlib.import_module("apps.org.migrations.0003_absences")

    class Schema:
        class connection:
            pass

    Schema.connection.alias = alias
    module.copy_legacy(__import__("django.apps", fromlist=["apps"]).apps, Schema)


def test_real_upgrade_with_legacy_row(migration_db):
    from apps.org.models import Absence, AbsenceSettings

    owner = migration_db
    executor = MigrationExecutor(owner)
    executor.migrate([("org", "0002_initial_data"), ("core", "0020_groups_permissions")])
    old_apps = executor.loader.project_state(
        [("org", "0002_initial_data"), ("core", "0020_groups_permissions")]).apps
    User = old_apps.get_model("core", "User")
    author = User.objects.using("migrate").create(email="author-upgrade@example.com", full_name="Автор")
    stamp = datetime(2026, 12, 1, 10, 30, tzinfo=MOSCOW)
    user = User.objects.using("migrate").create(
        email="real-upgrade@example.com", full_name="Апгрейд",
        unavailable_until=date(2027, 1, 10), unavailable_at=stamp,
        unavailable_by_id=author.pk, unavailable_note="историческая отметка",
    )
    executor.loader.build_graph()
    with mock.patch("django.utils.timezone.localdate", return_value=date(2026, 12, 4)):
        executor.migrate([("org", "0003_absences")])
    row = Absence.objects.using("migrate").get(user_id=user.pk)
    assert row.reason == "историческая отметка"
    assert row.author_id == author.pk
    assert row.created_at == stamp
    assert row.migrated_from_at == stamp
    assert row.start_date == date(2026, 12, 4)
    assert row.end_date == date(2027, 1, 10)
    assert row.legacy_stage == "preliminary"
    assert AbsenceSettings.objects.using("migrate").get(pk=1).legacy_migrated_at is not None
    with owner.cursor() as cursor:
        columns = {column.name for column in owner.introspection.get_table_description(cursor, "core_user")}
    assert {"unavailable_until", "unavailable_note", "unavailable_by_id", "unavailable_at"} <= columns


def test_rollback_in_isolated_database(migration_db):
    from apps.org.models import Absence, AbsenceSettings

    owner = migration_db
    executor = MigrationExecutor(owner)
    executor.migrate([("org", "0003_absences"), ("core", "0020_groups_permissions")])
    User = __import__("django.apps", fromlist=["apps"]).apps.get_model("core", "User")
    user = User.objects.using("migrate").create(
        email="rollback-legacy@example.com", full_name="Откат",
        unavailable_until=date(2027, 1, 10),
    )
    AbsenceSettings.objects.using("migrate").filter(pk=1).update(legacy_migrated_at=None)
    with pytest.raises(RuntimeError):
        from django.db import transaction

        with transaction.atomic(using="migrate"):
            _copy_current()
            raise RuntimeError("rollback")
    assert not Absence.objects.using("migrate").filter(user_id=user.pk).exists()
    assert AbsenceSettings.objects.using("migrate").get(pk=1).legacy_migrated_at is None
