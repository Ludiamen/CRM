"""Данные установки среза 016: право управления встречами (PLAN-016, T-16002; SPEC-016, FR-896).

Новое право `meetings.manage` открывает события календаря компании. Существующее `calendar.manage`
(«Рабочий календарь», миграция `org 0002`) не переиспользуется и не меняется. Начальная выдача —
только встроенной роли «Администратор портала». Повторный запуск идемпотентен.
"""
from django.db import migrations

PERMISSIONS = [
    ("meetings.manage", "Управление встречами и календарём компании"),
]
GRANTS = [
    ("Администратор портала", ["meetings.manage"]),
]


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

    dependencies = [("core", "0018_automation_permission")]
    operations = [migrations.RunPython(seed, unseed)]
