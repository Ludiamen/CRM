"""Срез 042: предел времени бездействия поднят до 600 минут, значение портала — 600."""
from django.db import migrations, models


def set_600(apps, schema_editor):
    SecuritySettings = apps.get_model("core", "SecuritySettings")
    SecuritySettings.objects.using(schema_editor.connection.alias).update(idle_timeout_minutes=600)


def back_to_60(apps, schema_editor):
    SecuritySettings = apps.get_model("core", "SecuritySettings")
    SecuritySettings.objects.using(schema_editor.connection.alias).update(idle_timeout_minutes=60)


class Migration(migrations.Migration):
    dependencies = [("core", "0026_rooms_permission")]

    operations = [
        migrations.AlterField(
            model_name="securitysettings",
            name="idle_timeout_minutes",
            field=models.PositiveIntegerField(default=600),
        ),
        migrations.RunPython(set_600, back_to_60),
    ]
