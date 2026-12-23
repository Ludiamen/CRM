"""Данные установки среза 041: право управления переговорными (CAP-55, ADR-0041).

Начальная выдача — только встроенной роли «Администратор портала»; повторный запуск идемпотентен.
"""
from django.db import migrations

PERMISSIONS = [("rooms.manage", "Управление переговорными")]
GRANTS = [("Администратор портала", ["rooms.manage"])]


def seed(apps, schema_editor):
    db = schema_editor.connection.alias
    Permission, Role = apps.get_model("core", "Permission"), apps.get_model("core", "Role")
    permissions = {}
    for code, title in PERMISSIONS:
        permissions[code], _ = Permission.objects.using(db).get_or_create(code=code, defaults={"title": title})
    for role_name, codes in GRANTS:
        role = Role.objects.using(db).filter(name=role_name, is_builtin=True).first()
        if role is None:
            continue
        for code in codes:
            role.permissions.add(permissions[code])


def unseed(apps, schema_editor):
    db = schema_editor.connection.alias
    apps.get_model("core", "Permission").objects.using(db).filter(
        code__in=[code for code, _ in PERMISSIONS]).delete()


class Migration(migrations.Migration):
    dependencies = [("core", "0025_collabs")]
    operations = [migrations.RunPython(seed, unseed)]
