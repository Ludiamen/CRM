"""Срез 045: право обратной связи и назначение файла обращения."""
from django.db import migrations, models


def seed(apps, schema_editor):
    db = schema_editor.connection.alias
    Permission, Role = apps.get_model("core", "Permission"), apps.get_model("core", "Role")
    permission, _ = Permission.objects.using(db).get_or_create(
        code="feedback.manage", defaults={"title": "Вести обратную связь, backlog и опросы"})
    role = Role.objects.using(db).filter(name="Администратор портала", is_builtin=True).first()
    if role is not None:
        role.permissions.add(permission)


def unseed(apps, schema_editor):
    db = schema_editor.connection.alias
    apps.get_model("core", "Permission").objects.using(db).filter(code="feedback.manage").delete()


class Migration(migrations.Migration):
    dependencies = [("core", "0027_idle_timeout_600")]

    operations = [
        migrations.AlterField(
            model_name="storedfile",
            name="purpose",
            field=models.CharField(
                choices=[
                    ("photo", "фото"), ("attachment", "вложение"), ("knowledge", "файл статьи"),
                    ("lists", "файл записи списка"), ("feed", "вложение ленты"),
                    ("messenger", "вложение сообщения чата"), ("task", "вложение задачи"),
                    ("instruction", "вложение поручения"), ("disk", "файл диска"),
                    ("doc_template", "шаблон документа"), ("doc_output", "созданный документ"),
                    ("feedback", "вложение обращения"),
                ],
                default="photo", max_length=16, verbose_name="назначение",
            ),
        ),
        migrations.RunPython(seed, unseed),
    ]
