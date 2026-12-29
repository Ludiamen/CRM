"""Срез 049: второй фактор «код на почту» и переключатель email_otp_enabled."""
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import apps.core.models._util


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0028_feedback_permission"),
    ]

    operations = [
        migrations.CreateModel(
            name="EmailFactorDevice",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(help_text="The human-readable name of this device.", max_length=64)),
                ("confirmed", models.BooleanField(default=True, help_text="Is this device ready for use?")),
                ("user", models.ForeignKey(
                    help_text="The user that this device belongs to.",
                    on_delete=django.db.models.deletion.CASCADE,
                    to=settings.AUTH_USER_MODEL,
                )),
            ],
            options={
                "abstract": False,
                "default_permissions": (),
            },
        ),
        migrations.CreateModel(
            name="EmailOTPCode",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code_hash", models.CharField(db_index=True, max_length=64)),
                ("code_encrypted", models.TextField(blank=True)),
                ("session_hash", models.CharField(max_length=64)),
                ("created_at", models.DateTimeField(default=apps.core.models._util.now)),
                ("expires_at", models.DateTimeField()),
                ("used_at", models.DateTimeField(blank=True, null=True)),
                ("revoked_at", models.DateTimeField(blank=True, null=True)),
                ("user", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name="email_otp_codes",
                    to=settings.AUTH_USER_MODEL,
                )),
            ],
            options={
                "default_permissions": (),
            },
        ),
        migrations.AddIndex(
            model_name="emailotpcode",
            index=models.Index(fields=["user", "expires_at"], name="core_emailotp_user_exp"),
        ),
        migrations.AddField(
            model_name="securitysettings",
            name="email_otp_enabled",
            field=models.BooleanField(default=True),
        ),
        migrations.AlterField(
            model_name="loginattempt",
            name="result",
            field=models.CharField(
                choices=[
                    ("success", "успешно"), ("bad_password", "неверный пароль"), ("bad_code", "неверный код"),
                    ("locked", "блокировка записи"), ("ip_locked", "блокировка адреса"),
                    ("backup_code", "вход по резервному коду"), ("email_code", "вход по коду из письма"),
                ],
                max_length=16,
            ),
        ),
    ]
