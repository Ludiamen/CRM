import apps.core.models._util
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("tasks", "0008_template_group"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="TaskLink",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False,
                                           verbose_name="ID")),
                ("type", models.CharField(
                    choices=[("ss", "Начало ↔ Начало"), ("sf", "Начало → Завершение"),
                             ("fs", "Завершение → Начало"), ("ff", "Завершение ↔ Завершение")],
                    default="fs", max_length=2, verbose_name="тип")),
                ("created_at", models.DateTimeField(default=apps.core.models._util.now)),
                ("created_by", models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ("depends_on", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name="incoming_links",
                    to="tasks.task")),
                ("task", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name="outgoing_links",
                    to="tasks.task")),
            ],
            options={
                "default_permissions": (),
                "indexes": [
                    models.Index(fields=["depends_on"], name="tasks_link_depends_on"),
                    models.Index(fields=["task"], name="tasks_link_task"),
                ],
                "constraints": [
                    models.UniqueConstraint(fields=("task", "depends_on"), name="tasks_link_pair_uniq"),
                    models.CheckConstraint(condition=~models.Q(task=models.F("depends_on")),
                                           name="tasks_link_not_self"),
                    models.CheckConstraint(condition=models.Q(type__in=["ss", "sf", "fs", "ff"]),
                                           name="tasks_link_type_valid"),
                ],
            },
        ),
    ]
