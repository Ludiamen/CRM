"""Срез 025, этап 1: реальный апгрейд схемы с историческими apps (FR-1049, NFR-797)."""
import importlib
from datetime import date

import pytest
from django.db import connections, transaction
from django.db.migrations.executor import MigrationExecutor
from psycopg import sql


@pytest.fixture(name="real_db")
def real_db_fixture(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock():
        yield


def _copy_current(alias="migrate"):
    module = importlib.import_module("apps.org.migrations.0003_absences")

    class Schema:
        class connection:
            pass

    Schema.connection.alias = alias
    module.copy_legacy(__import__("django.apps", fromlist=["apps"]).apps, Schema)


def test_real_upgrade_with_legacy_row(real_db):
    from apps.org.models import Absence, AbsenceSettings

    owner = connections["migrate"]
    saved_name = owner.settings_dict["NAME"]
    owner.close()
    probe = "crm_migration_025"
    with owner._nodb_cursor() as cursor:
        cursor.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(probe)))
        cursor.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(probe)))
    owner.settings_dict["NAME"] = probe
    try:
        executor = MigrationExecutor(owner)
        executor.migrate([("org", "0002_initial_data"), ("core", "0020_groups_permissions")])
        old_apps = executor.loader.project_state(
            [("org", "0002_initial_data"), ("core", "0020_groups_permissions")]).apps
        User = old_apps.get_model("core", "User")
        user = User.objects.using("migrate").create(
            email="real-upgrade@example.com", full_name="Апгрейд",
            unavailable_until=date(2026, 12, 10), unavailable_note="историческая отметка",
        )
        executor.loader.build_graph()
        executor.migrate([("org", "0003_absences")])
        row = Absence.objects.using("migrate").get(user_id=user.pk)
        assert row.reason == "историческая отметка"
        assert row.legacy_stage == "preliminary"
        assert AbsenceSettings.objects.using("migrate").get(pk=1).legacy_migrated_at is not None
        columns = {field.name for field in User._meta.fields}
        assert "unavailable_until" in columns
    finally:
        owner.close()
        with owner._nodb_cursor() as cursor:
            cursor.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(probe)))
        owner.settings_dict["NAME"] = saved_name


def test_rollback_restores_marker_and_rows(real_db):
    from apps.org.models import Absence, AbsenceSettings
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.using("migrate").create(
        email="rollback-legacy@example.com", full_name="Откат",
        unavailable_until=date(2026, 12, 10),
    )
    AbsenceSettings.objects.using("migrate").filter(pk=1).update(legacy_migrated_at=None)
    with pytest.raises(RuntimeError):
        with transaction.atomic(using="migrate"):
            _copy_current()
            raise RuntimeError("rollback")
    assert not Absence.objects.using("migrate").filter(user_id=user.pk).exists()
    assert AbsenceSettings.objects.using("migrate").get(pk=1).legacy_migrated_at is None
