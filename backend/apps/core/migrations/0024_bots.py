"""Срез 032: право и префиксы модуля чат-ботов (PLAN-032, T-32002; SPEC-032, FR-1180).

Добавляет право `bots.manage` (35 → 36) и выдаёт его встроенной роли «Администратор портала»;
строка `messenger` реестра модулей получает префиксы `/settings/bots/` и `/api/bots/` —
выключение модуля «Мессенджер» закрывает и страницы ботов (SPEC-032, сценарий 6.3). Префиксы
добавляются в существующий JSON-список без дублей; повторный запуск идемпотентен и не
переключает выключенный модуль.
"""
from django.db import migrations

PERMISSIONS = [
    ("bots.manage", "Управлять чат-ботами"),
]
GRANTS = [
    ("Администратор портала", ["bots.manage"]),
]
MODULE = "messenger"
PREFIXES = ["/settings/bots/", "/api/bots/"]


def seed(apps, schema_editor):
    db = schema_editor.connection.alias
    Permission, Role, PortalModule = (apps.get_model("core", "Permission"), apps.get_model("core", "Role"),
                                      apps.get_model("core", "PortalModule"))
    created = {}
    for code, title in PERMISSIONS:
        created[code], _ = Permission.objects.using(db).get_or_create(code=code, defaults={"title": title})
    for role_name, codes in GRANTS:
        role = Role.objects.using(db).filter(name=role_name, is_builtin=True).first()
        if role is not None:
            role.permissions.add(*[created[code] for code in codes])
    module = PortalModule.objects.using(db).filter(code=MODULE).first()
    if module is not None:
        prefixes = [prefix for prefix in (module.url_prefixes or []) if prefix not in PREFIXES]
        prefixes.extend(prefix for prefix in PREFIXES if prefix not in prefixes)
        module.url_prefixes = prefixes
        module.save(update_fields=["url_prefixes"])


def unseed(apps, schema_editor):
    db = schema_editor.connection.alias
    apps.get_model("core", "Permission").objects.using(db).filter(
        code__in=[code for code, _ in PERMISSIONS]).delete()
    module = apps.get_model("core", "PortalModule").objects.using(db).filter(code=MODULE).first()
    if module is not None:
        module.url_prefixes = [prefix for prefix in (module.url_prefixes or []) if prefix not in PREFIXES]
        module.save(update_fields=["url_prefixes"])


class Migration(migrations.Migration):

    dependencies = [("core", "0023_disk_documents")]

    operations = [migrations.RunPython(seed, unseed)]
