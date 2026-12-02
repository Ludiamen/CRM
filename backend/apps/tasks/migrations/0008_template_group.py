import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("tasks", "0007_task_group_task_tasks_task_group_status"),
        ("groups", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="tasktemplate",
            name="group",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name="task_templates", to="groups.group"),
        ),
        migrations.AddIndex(
            model_name="tasktemplate",
            index=models.Index(fields=["group"], name="tasks_template_group"),
        ),
    ]
