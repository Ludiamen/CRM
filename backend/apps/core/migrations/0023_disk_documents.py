"""Срез 031: права, модули и назначения файлов (PLAN-031, T-31034).

Добавляет `disk.use`, `disk.manage`, `documents.use`, `documents.manage`,
строки реестра модулей «Диск» и «Документы» и значения назначения
`StoredFile` для диска, шаблонов и созданных документов.
"""
from django.db import migrations, models

PERMISSIONS = [
    ("disk.use", "Пользоваться диском"),
    ("disk.manage", "Управлять общим диском"),
    ("documents.use", "Создавать документы по шаблонам"),
    ("documents.manage", "Управлять шаблонами документов"),
]
GRANTS = [
    ("Сотрудник ИТ", ["disk.use", "documents.use"]),
    ("Администратор портала", ["disk.use", "disk.manage", "documents.use", "documents.manage"]),
]
MODULES = [
    ("disk", "Диск", 6, False, ["/disk/", "/d/"]),
    ("documents", "Документы", 6, False, ["/documents/"]),
]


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
    for code, title, order, is_system, prefixes in MODULES:
        PortalModule.objects.using(db).get_or_create(
            code=code,
            defaults={"title": title, "order": order, "is_system": is_system, "enabled": True,
                      "url_prefixes": prefixes})


def unseed(apps, schema_editor):
    db = schema_editor.connection.alias
    apps.get_model("core", "Permission").objects.using(db).filter(
        code__in=[code for code, _ in PERMISSIONS]).delete()
    apps.get_model("core", "PortalModule").objects.using(db).filter(
        code__in=[code for code, _, _, _, _ in MODULES]).delete()


class Migration(migrations.Migration):

    dependencies = [("core", "0022_portal_search")]

    operations = [
        migrations.RunPython(seed, unseed),
        migrations.AlterField(
            model_name="storedfile",
            name="purpose",
            field=models.CharField(
                choices=[("photo", "фото"), ("attachment", "вложение"), ("knowledge", "файл статьи"),
                         ("lists", "файл записи списка"), ("feed", "вложение ленты"),
                         ("messenger", "вложение сообщения чата"), ("task", "вложение задачи"),
                         ("instruction", "вложение поручения"), ("disk", "файл диска"),
                         ("doc_template", "шаблон документа"), ("doc_output", "созданный документ")],
                default="photo", max_length=16, verbose_name="назначение"),
        ),
    ]