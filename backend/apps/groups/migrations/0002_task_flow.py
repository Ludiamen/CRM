import apps.core.models._util
import django.core.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("groups", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="TaskFlow",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False,
                                          verbose_name="ID")),
                ("mode", models.CharField(choices=[("queue", "По очереди"), ("manual", "Вручную")],
                                          default="queue", max_length=6, verbose_name="режим")),
                ("enabled", models.BooleanField(default=False, verbose_name="включён")),
                ("workdays", models.PositiveSmallIntegerField(
                    validators=[django.core.validators.MinValueValidator(1),
                                django.core.validators.MaxValueValidator(365)],
                    verbose_name="рабочие дни")),
                ("created_at", models.DateTimeField(default=apps.core.models._util.now)),
                ("updated_at", models.DateTimeField(default=apps.core.models._util.now)),
                ("group", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,
                                              related_name="flow", to="groups.group")),
                ("manual_distributor", models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                    to=settings.AUTH_USER_MODEL)),
                ("last_assignee", models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                    related_name="+", to=settings.AUTH_USER_MODEL)),
                ("updated_by", models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                    related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "default_permissions": (),
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(workdays__gte=1, workdays__lte=365),
                        name="groups_flow_workdays_range"),
                    models.CheckConstraint(
                        condition=models.Q(enabled=False) | ~models.Q(mode="manual")
                        | models.Q(manual_distributor__isnull=False),
                        name="groups_flow_manual_distributor"),
                ],
            },
        ),
    ]
