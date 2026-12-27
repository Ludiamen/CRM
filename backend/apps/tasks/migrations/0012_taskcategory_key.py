"""Фиксированный справочник категорий задач и стабильные ключи (DeepSeek_categories)."""
from django.db import migrations, models

FIXED = (
    ("systems", "1С и другие ИС"),
    ("workplace", "Рабочие места и техника"),
    ("infra", "Серверы и сети"),
    ("telecom", "Связь и ГЛОНАСС"),
    ("security", "Доступы и ИБ"),
    ("finance", "Закупки и бюджет"),
    ("reporting", "Отчётность и аналитика"),
    ("management", "Управление отделом"),
)


def seed(apps, schema_editor):
    Category = apps.get_model("tasks", "TaskCategory")
    db = schema_editor.connection.alias
    for position, (key, title) in enumerate(FIXED):
        row = Category.objects.using(db).filter(key=key).first()
        if row is None:
            row = Category.objects.using(db).filter(key__isnull=True, title=title).first()
        if row is None:
            Category.objects.using(db).create(key=key, title=title, position=position)
        else:
            row.key = key
            row.title = title
            row.position = position
            row.save(update_fields=["key", "title", "position"])


def unseed(apps, schema_editor):
    Category = apps.get_model("tasks", "TaskCategory")
    db = schema_editor.connection.alias
    Category.objects.using(db).filter(key__in=[key for key, _ in FIXED]).update(key=None)


class Migration(migrations.Migration):
    dependencies = [("tasks", "0011_task_collab")]

    operations = [
        migrations.AddField(
            model_name="taskcategory",
            name="key",
            field=models.CharField(blank=True, choices=[
                ("systems", "1С и другие ИС"), ("workplace", "Рабочие места и техника"),
                ("infra", "Серверы и сети"), ("telecom", "Связь и ГЛОНАСС"),
                ("security", "Доступы и ИБ"), ("finance", "Закупки и бюджет"),
                ("reporting", "Отчётность и аналитика"), ("management", "Управление отделом"),
            ], max_length=32, null=True, unique=True, verbose_name="ключ"),
        ),
        migrations.RunPython(seed, unseed),
    ]
