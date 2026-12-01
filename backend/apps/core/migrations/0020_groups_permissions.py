"""Права групп (PLAN-021, T-21002; SPEC-021, FR-991).

`groups.use` открывает список, карточки, вступление и заявки; `groups.create` —
создание группы или проекта. Начальная выдача — «Сотруднику ИТ» и
«Администратору портала». Повторный запуск идемпотентен.
"""
from django.db import migrations

PERMISSIONS = [
    ("groups.use", "Работа с группами"),
    ("groups.create", "Создание групп и проектов"),
]
GRANTS = [
    ("Сотрудник ИТ", ["groups.use", "groups.create"]),
    ("Администратор портала", ["groups.use", "groups.create"]),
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

    dependencies = [("core", "0019_meetings_permission")]

    operations = [migrations.RunPython(seed, unseed)]
