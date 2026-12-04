"""Срез 025: cutover старых полей недоступности (SPEC-025, FR-1049)."""
from pathlib import Path

import pytest
from django.db import connections
from django.db.migrations.loader import MigrationLoader

pytestmark = pytest.mark.django_db


def test_core_0021_exists_after_cutover():
    path = Path(__file__).resolve().parents[1] / "apps" / "core" / "migrations" / "0021_remove_unavailability.py"
    assert path.exists()


def test_user_has_no_old_unavailable_fields():
    from apps.core.models import User

    assert not hasattr(User, "unavailable_until")
    assert not hasattr(User, "unavailable_note")
    assert not hasattr(User, "unavailable_by")
    assert not hasattr(User, "unavailable_at")


def test_clean_database_graph():
    loader = MigrationLoader(connections["default"], ignore_no_migrations=True)
    dependencies = loader.disk_migrations[("org", "0003_absences")].dependencies
    assert ("org", "0002_initial_data") in dependencies
    assert ("core", "0020_groups_permissions") in dependencies
    assert ("org", "0003_absences") in loader.disk_migrations[("core", "0021_remove_unavailability")].dependencies
