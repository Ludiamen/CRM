"""Срез 026, этап 1: миграции отчётов и служебных записей ленты (SPEC-026, FR-1059/FR-1076)."""
from pathlib import Path

import pytest
from django.db import connections
from django.db.migrations.loader import MigrationLoader

pytestmark = pytest.mark.django_db(databases=["default", "migrate"])


def _migration(app: str, name: str):
    loader = MigrationLoader(connections["default"], ignore_no_migrations=True)
    return loader.disk_migrations[(app, name)]


def test_migration_files_exist():
    root = Path(__file__).resolve().parents[1]
    assert (root / "apps" / "org" / "migrations" / "0004_reports_announcements.py").exists()
    assert (root / "apps" / "feed" / "migrations" / "0004_post_service.py").exists()


def test_clean_database_graph():
    org = _migration("org", "0004_reports_announcements")
    assert ("org", "0003_absences") in org.dependencies
    assert ("core", "0021_remove_unavailability") in org.dependencies
    feed = _migration("feed", "0004_post_service")
    assert ("feed", "0003_service_comment") in feed.dependencies


def test_settings_rows_present():
    from apps.org.models import AnnouncementSettings, WorkReportSettings

    assert WorkReportSettings.objects.filter(pk=1).exists()
    assert AnnouncementSettings.objects.filter(pk=1).exists()


def test_post_service_field_default():
    from apps.feed.models import Post

    assert Post._meta.get_field("service").default is False