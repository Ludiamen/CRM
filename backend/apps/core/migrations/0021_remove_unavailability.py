"""Cutover отсутствий: сверка preliminary и удаление старых полей User (SPEC-025, FR-1049)."""
import datetime

from django.db import migrations, models
from django.utils import timezone


def _create_final(apps, schema_editor, user, now, today):
    Absence = apps.get_model("org", "Absence")
    AbsenceType = apps.get_model("org", "AbsenceType")
    db = schema_editor.connection.alias
    kind = AbsenceType.objects.using(db).get(code="unavailable")
    end = user.unavailable_until
    start = end if end < today else today
    note = (user.unavailable_note or "")[:500]
    first, cursor = True, start
    while cursor <= end:
        remaining = (end - cursor).days
        chunk_end = cursor + datetime.timedelta(days=min(365, remaining))
        Absence.objects.using(db).create(
            user_id=user.pk, type=kind, start_date=cursor, end_date=chunk_end, state="approved",
            author_id=user.unavailable_by_id, reason=note if first else "", migrated=True,
            migrated_from_at=user.unavailable_at, legacy_stage="final",
            release_applied_at=now if end < today else None,
            release_applied_epoch=1 if end < today else None,
            created_at=user.unavailable_at or now, updated_at=now,
        )
        first = False
        if chunk_end >= end:
            break
        cursor = chunk_end + datetime.timedelta(days=1)


def reconcile(apps, schema_editor):
    User = apps.get_model("core", "User")
    Absence = apps.get_model("org", "Absence")
    db = schema_editor.connection.alias
    now, today = timezone.now(), timezone.localdate()
    Absence.objects.using(db).filter(legacy_stage="preliminary").delete()
    for user in User.objects.using(db).filter(unavailable_until__isnull=False).iterator(chunk_size=500):
        _create_final(apps, schema_editor, user, now, today)


def noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0020_groups_permissions"),
        ("org", "0003_absences"),
    ]

    operations = [
        migrations.RunPython(reconcile, noop),
        migrations.RemoveField(model_name="user", name="unavailable_until"),
        migrations.RemoveField(model_name="user", name="unavailable_note"),
        migrations.RemoveField(model_name="user", name="unavailable_by"),
        migrations.RemoveField(model_name="user", name="unavailable_at"),
    ]
