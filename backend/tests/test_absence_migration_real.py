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



def test_cutover_reconcile_and_remove_fields(migration_db):
    from apps.org.models import Absence, AbsenceType

    owner = migration_db
    executor = MigrationExecutor(owner)
    executor.migrate([("org", "0002_initial_data"), ("core", "0020_groups_permissions")])
    state = executor.loader.project_state(
        [("org", "0002_initial_data"), ("core", "0020_groups_permissions")])
    apps_state = state.apps if hasattr(state, "apps") else state
    User = apps_state.get_model("core", "User")
    author = User.objects.using("migrate").create(email="author-cutover@example.com", full_name="Автор")
    stamp = datetime(2026, 12, 1, 10, 30, tzinfo=MOSCOW)
    user = User.objects.using("migrate").create(
        email="cutover@example.com", full_name="Cutover",
        unavailable_until=date(2027, 1, 10), unavailable_note="старая",
        unavailable_by_id=author.pk, unavailable_at=stamp,
    )
    removed = User.objects.using("migrate").create(
        email="removed-cutover@example.com", full_name="Снятая",
        unavailable_until=date(2027, 1, 10),
    )
    edge = User.objects.using("migrate").create(
        email="edge-cutover@example.com", full_name="Граница",
        unavailable_until=date(2028, 12, 31),
    )
    executor.loader.build_graph()
    with mock.patch("django.utils.timezone.localdate", return_value=date(2026, 12, 4)):
        executor.migrate([("org", "0003_absences")])
    User.objects.using("migrate").filter(pk=user.pk).update(
        unavailable_until=date(2027, 1, 20), unavailable_note="продлено")
    User.objects.using("migrate").filter(pk=removed.pk).update(unavailable_until=None)
    normal = Absence.objects.using("migrate").create(
        user_id=user.pk, type=AbsenceType.objects.using("migrate").get(code="sick_leave"),
        start_date=date(2027, 2, 1), end_date=date(2027, 2, 1), state="approved",
    )
    executor.loader.build_graph()
    with mock.patch("django.utils.timezone.localdate", return_value=date(2026, 12, 4)):
        executor.migrate([("core", "0021_remove_unavailability")])
    rows = list(Absence.objects.using("migrate").filter(user_id=user.pk).order_by("start_date"))
    final = [row for row in rows if row.legacy_stage == "final"]
    assert final and final[-1].end_date == date(2027, 1, 20)
    assert final[0].author_id == author.pk
    assert final[0].created_at == stamp and final[0].migrated_from_at == stamp
    assert not any(row.legacy_stage == "preliminary" for row in rows)
    assert Absence.objects.using("migrate").filter(pk=normal.pk).exists()
    assert not Absence.objects.using("migrate").filter(user_id=removed.pk).exists()
    edge_rows = list(Absence.objects.using("migrate").filter(user_id=edge.pk).order_by("start_date"))
    assert edge_rows and edge_rows[-1].end_date == date(2028, 12, 31)
    for row in edge_rows:
        assert (row.end_date - row.start_date).days + 1 <= 366
    for previous, current in zip(edge_rows, edge_rows[1:]):
        assert current.start_date == previous.end_date + timedelta(days=1)
    with owner.cursor() as cursor:
        columns = {column.name for column in owner.introspection.get_table_description(cursor, "core_user")}
    assert not {"unavailable_until", "unavailable_note", "unavailable_by_id", "unavailable_at"} & columns


def test_cutover_rollback_restores_preliminary(migration_db):
    import importlib

    owner = migration_db
    executor = MigrationExecutor(owner)
    executor.migrate([("org", "0002_initial_data"), ("core", "0020_groups_permissions")])
    state = executor.loader.project_state(
        [("org", "0002_initial_data"), ("core", "0020_groups_permissions")])
    apps_state = state.apps if hasattr(state, "apps") else state
    User = apps_state.get_model("core", "User")
    user = User.objects.using("migrate").create(
        email="rollback-cutover@example.com", full_name="Откат",
        unavailable_until=date(2027, 1, 10),
    )
    executor.loader.build_graph()
    executor.migrate([("org", "0003_absences")])
    state3 = executor.loader.project_state([("org", "0003_absences"), ("core", "0020_groups_permissions")])
    apps_state = state3.apps if hasattr(state3, "apps") else state3
    from apps.org.models import Absence

    assert Absence.objects.using("migrate").filter(user_id=user.pk, legacy_stage="preliminary").exists()
    module = importlib.import_module("apps.core.migrations.0021_remove_unavailability")
    executor.loader.build_graph()
    with pytest.raises(RuntimeError):
        with mock.patch.object(module, "_create_final", side_effect=RuntimeError("boom")):
            executor.migrate([("core", "0021_remove_unavailability")])
    assert Absence.objects.using("migrate").filter(user_id=user.pk, legacy_stage="preliminary").exists()


def test_cutover_date_max_end(migration_db):
    from apps.org.models import Absence

    owner = migration_db
    executor = MigrationExecutor(owner)
    executor.migrate([("org", "0002_initial_data"), ("core", "0020_groups_permissions")])
    state = executor.loader.project_state(
        [("org", "0002_initial_data"), ("core", "0020_groups_permissions")])
    apps_state = state.apps if hasattr(state, "apps") else state
    User = apps_state.get_model("core", "User")
    user = User.objects.using("migrate").create(
        email="max-cutover@example.com", full_name="Максимум", unavailable_until=date.max,
    )
    day = date.max - timedelta(days=5)
    executor.loader.build_graph()
    with mock.patch("django.utils.timezone.localdate", return_value=day):
        executor.migrate([("org", "0003_absences")])
        executor.loader.build_graph()
        executor.migrate([("core", "0021_remove_unavailability")])
    rows = list(Absence.objects.using("migrate").filter(user_id=user.pk, legacy_stage="final"))
    assert len(rows) == 1 and rows[0].start_date == day and rows[0].end_date == date.max
