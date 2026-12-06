"""Данные первой установки диска: общий диск и настройки (SPEC-031, T-31002)."""
from django.db import migrations


def seed(apps, schema_editor):
    db = schema_editor.connection.alias
    Disk, DiskSettings = apps.get_model("disk", "Disk"), apps.get_model("disk", "DiskSettings")
    Disk.objects.using(db).get_or_create(kind="common")
    if not DiskSettings.objects.using(db).exists():
        DiskSettings.objects.using(db).create()


def unseed(apps, schema_editor):
    db = schema_editor.connection.alias
    apps.get_model("disk", "DiskSettings").objects.using(db).all().delete()
    apps.get_model("disk", "Disk").objects.using(db).filter(kind="common").delete()


class Migration(migrations.Migration):

    dependencies = [("disk", "0001_initial")]

    operations = [migrations.RunPython(seed, unseed)]