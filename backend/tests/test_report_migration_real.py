"""Срез 026, этап 1: реальный апгрейд и откат миграций на отдельной БД (T-26002)."""
import uuid
from datetime import datetime, timezone as dt_timezone

import pytest
from django.db import connections
from django.db.migrations.executor import MigrationExecutor
from psycopg import sql


@pytest.fixture(name="real_db")
def real_db_fixture(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock():
        yield


@pytest.fixture(name="migration_db")
def migration_db_fixture(real_db):
    owner = connections["migrate"]
    saved_name = owner.settings_dict["NAME"]
    probe = f"crm_mig026_{uuid.uuid4().hex[:12]}"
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


def _columns(owner, table):
    with owner.cursor() as cursor:
        return {column.name for column in owner.introspection.get_table_description(cursor, table)}


def test_clean_graph_and_settings_rows(migration_db):
    from apps.org.models import AnnouncementSettings, WorkReportSettings

    owner = migration_db
    executor = MigrationExecutor(owner)
    executor.migrate([("org", "0003_absences"), ("core", "0021_remove_unavailability")])
    executor.loader.build_graph()
    executor.migrate([("org", "0004_reports_announcements")])
    assert WorkReportSettings.objects.using("migrate").get(pk=1).text_retention_months == 12
    assert AnnouncementSettings.objects.using("migrate").get(pk=1).chat_on_hire is True
    assert {"id", "week_start", "week_end_exclusive", "text"} <= _columns(owner, "org_workreport")


def test_reverse_migration(migration_db):
    owner = migration_db
    executor = MigrationExecutor(owner)
    executor.migrate([("org", "0003_absences"), ("core", "0021_remove_unavailability")])
    executor.loader.build_graph()
    executor.migrate([("org", "0004_reports_announcements")])
    executor.loader.build_graph()
    executor.migrate([("org", "0003_absences")])
    for table in ("org_workreport", "org_workreportrecipient", "org_workreportsettings",
                  "org_announcementsettings", "org_announcementlog"):
        with owner.cursor() as cursor:
            assert not owner.introspection.table_names(cursor).count(table)


def test_post_service_upgrade_preserves_existing_row(migration_db):
    owner = migration_db
    executor = MigrationExecutor(owner)
    targets = [("feed", "0003_service_comment"), ("core", "0021_remove_unavailability")]
    executor.migrate(targets)
    state = executor.loader.project_state(targets)
    apps_state = state.apps if hasattr(state, "apps") else state
    User = apps_state.get_model("core", "User")
    Post = apps_state.get_model("feed", "Post")
    author = User.objects.using("migrate").create(email="feed-upgrade@example.com", full_name="Автор")
    post = Post.objects.using("migrate").create(
        author_id=author.pk, kind="post", text="старая запись",
        published_at=datetime(2026, 12, 1, 7, 0, tzinfo=dt_timezone.utc))
    executor.loader.build_graph()
    executor.migrate([("feed", "0004_post_service")])
    from apps.feed.models import Post as CurrentPost

    saved = CurrentPost.objects.using("migrate").get(pk=post.pk)
    assert saved.text == "старая запись"
    assert saved.service is False
    assert "service" in _columns(owner, "feed_post")