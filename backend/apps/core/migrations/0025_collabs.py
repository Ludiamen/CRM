"""Срез 033: `User.kind`, право `collabs.use` и модуль «Коллабы» (PLAN-033, T-33002).

Добавляет признак сотрудника/гостя с ограничением и индексом, право
`collabs.use` (36 → 37) с выдачей встроенной роли «Администратор портала» и
строку реестра модулей `collabs` («Коллабы», порядок 5, префикс `/collab/`).
Повторный запуск идемпотентен; выключенный модуль повторно не включается.
"""
from django.db import migrations, models

PERMISSION = ("collabs.use", "Создавать коллабы и приглашать гостей")
GRANT_ROLE = "Администратор портала"
MODULE = ("collabs", "Коллабы", 5, False, ["/collab/"])


def seed(apps, schema_editor):
    db = schema_editor.connection.alias
    Permission, Role, PortalModule = (apps.get_model("core", "Permission"), apps.get_model("core", "Role"),
                                      apps.get_model("core", "PortalModule"))
    code, title = PERMISSION
    permission, _ = Permission.objects.using(db).get_or_create(code=code, defaults={"title": title})
    role = Role.objects.using(db).filter(name=GRANT_ROLE, is_builtin=True).first()
    if role is not None:
        role.permissions.add(permission)
    module_code, module_title, order, is_system, prefixes = MODULE
    PortalModule.objects.using(db).get_or_create(
        code=module_code,
        defaults={"title": module_title, "order": order, "is_system": is_system, "enabled": True,
                  "url_prefixes": prefixes})


def unseed(apps, schema_editor):
    db = schema_editor.connection.alias
    apps.get_model("core", "Permission").objects.using(db).filter(code=PERMISSION[0]).delete()
    apps.get_model("core", "PortalModule").objects.using(db).filter(code=MODULE[0]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0024_bots'),
    ]

    operations = [
        migrations.AddField(
            model_name='user',
            name='kind',
            field=models.CharField(choices=[('employee', 'сотрудник'), ('guest', 'гость')], default='employee', max_length=8, verbose_name='вид'),
        ),
        migrations.AddIndex(
            model_name='user',
            index=models.Index(fields=['kind'], name='core_user_kind_idx'),
        ),
        migrations.AddConstraint(
            model_name='user',
            constraint=models.CheckConstraint(condition=models.Q(('kind__in', ['employee', 'guest'])), name='core_user_kind_chk'),
        ),
        migrations.RunPython(seed, unseed),
    ]