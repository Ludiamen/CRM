"""Срез 027: портал и поиск — модели, право и реестр модулей (PLAN-027, T-27001…T-27003).

Создаёт таблицы стоп-листа, реестра модулей, избранного, настройки меню,
пользовательских полей и статистики поиска; добавляет
`PortalSettings.search_stats_days`; заводит права `modules.manage` и
`fields.manage` (роль «Администратор портала») и строки реестра модулей.
Повторный запуск сида идемпотентен и не перезаписывает выключенный модуль.
"""
import apps.core.models._util
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

PERMISSIONS = [
    ("modules.manage", "Включать и отключать модули"),
    ("fields.manage", "Настраивать пользовательские поля"),
]
GRANTS = [("Администратор портала", ["modules.manage", "fields.manage"])]

# (код, название, порядок, системный, префиксы адресов)
MODULES = [
    ("core", "Ядро портала", 100, True, []),
    ("org", "Структура", 20, True, []),
    ("notify", "Уведомления", 62, True, []),
    ("search", "Поиск", 101, True, []),
    ("feed", "Лента", 0, False, ["/feed/", "/settings/feed/"]),
    ("messenger", "Мессенджер", 1, False, ["/messenger/", "/settings/messenger/"]),
    ("tasks", "Задачи", 2, False, ["/tasks/", "/settings/tasks/"]),
    ("calendar", "Встречи", 3, False, ["/meetings/"]),
    ("instructions", "Поручения", 3, False, ["/instructions/", "/settings/instructions/"]),
    ("approvals", "Мои задания", 4, False, ["/approvals/"]),
    ("groups", "Группы", 4, False, ["/groups/"]),
    ("knowledge", "База знаний", 7, False, ["/kb/"]),
    ("lists", "Списки", 8, False, ["/lists/"]),
    ("servicedesk", "Заявки", 15, False, ["/request/", "/tickets/", "/servicedesk/"]),
    ("automation", "Автоматизация", 66, False, ["/automation/"]),
    ("announcements", "Объявления", 67, False, []),
    ("integrations", "Интеграции", 68, False, []),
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

    dependencies = [("core", "0021_remove_unavailability")]

    operations = [
        migrations.CreateModel(
            name="PortalModule",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(max_length=32, unique=True)),
                ("title", models.CharField(max_length=100)),
                ("order", models.PositiveIntegerField(default=50)),
                ("is_system", models.BooleanField(default=False)),
                ("enabled", models.BooleanField(default=True)),
                ("url_prefixes", models.JSONField(blank=True, default=list)),
            ],
            options={"ordering": ("order", "title"), "default_permissions": ()},
        ),
        migrations.AddField(
            model_name="portalsettings",
            name="search_stats_days",
            field=models.PositiveIntegerField(default=90, verbose_name="срок хранения статистики поиска, дней"),
        ),
        migrations.CreateModel(
            name="CustomField",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("entity", models.CharField(max_length=32)),
                ("code", models.CharField(max_length=64)),
                ("title", models.CharField(max_length=120)),
                ("kind", models.CharField(choices=[("text", "текст"), ("multiline", "многострочный текст"),
                                                   ("number", "число"), ("date", "дата"), ("bool", "да/нет"),
                                                   ("choice", "выбор из списка")], max_length=16)),
                ("choices", models.JSONField(blank=True, default=list)),
                ("required", models.BooleanField(default=False)),
                ("order", models.PositiveIntegerField(default=100)),
                ("active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(default=apps.core.models._util.now)),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+",
                                                 to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ("entity", "order", "code"), "default_permissions": ()},
        ),
        migrations.CreateModel(
            name="CustomFieldValue",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("object_type", models.CharField(max_length=32)),
                ("object_id", models.PositiveBigIntegerField()),
                ("value", models.JSONField(blank=True, null=True)),
                ("updated_at", models.DateTimeField(default=apps.core.models._util.now)),
                ("field", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="values",
                                            to="core.customfield")),
            ],
            options={"default_permissions": ()},
        ),
        migrations.CreateModel(
            name="Favorite",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("kind", models.CharField(choices=[("page", "страница"), ("object", "объект")], max_length=16)),
                ("target_key", models.CharField(max_length=255, verbose_name="ключ цели")),
                ("title", models.CharField(max_length=255)),
                ("url", models.CharField(max_length=500)),
                ("created_at", models.DateTimeField(default=apps.core.models._util.now)),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="favorites",
                                           to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ("-created_at",), "default_permissions": ()},
        ),
        migrations.CreateModel(
            name="IPRule",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("address", models.CharField(max_length=64, unique=True, verbose_name="адрес или подсеть")),
                ("comment", models.CharField(blank=True, max_length=255, verbose_name="причина")),
                ("expires_at", models.DateTimeField(blank=True, null=True, verbose_name="действует до")),
                ("created_at", models.DateTimeField(default=apps.core.models._util.now)),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+",
                                                 to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ("address",), "default_permissions": ()},
        ),
        migrations.CreateModel(
            name="MenuSetting",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("hidden", models.JSONField(blank=True, default=list)),
                ("order", models.JSONField(blank=True, default=list)),
                ("updated_at", models.DateTimeField(default=apps.core.models._util.now)),
                ("user", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="menu_setting",
                                              to=settings.AUTH_USER_MODEL)),
            ],
            options={"default_permissions": ()},
        ),
        migrations.CreateModel(
            name="QueryStat",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("phrase", models.CharField(max_length=200, unique=True)),
                ("count", models.PositiveIntegerField(default=0)),
                ("zero_count", models.PositiveIntegerField(default=0)),
                ("first_seen", models.DateTimeField(default=apps.core.models._util.now)),
                ("last_seen", models.DateTimeField(default=apps.core.models._util.now)),
            ],
            options={"ordering": ("-last_seen",), "default_permissions": (),
                     "indexes": [models.Index(fields=["-last_seen"], name="core_querystat_seen")]},
        ),
        migrations.AddIndex(
            model_name="customfield",
            index=models.Index(fields=["entity", "active", "order"], name="core_customfield_lookup"),
        ),
        migrations.AddConstraint(
            model_name="customfield",
            constraint=models.UniqueConstraint(fields=("entity", "code"), name="core_customfield_entity_code"),
        ),
        migrations.AddIndex(
            model_name="customfieldvalue",
            index=models.Index(fields=["object_type", "object_id"], name="core_customvalue_object"),
        ),
        migrations.AddConstraint(
            model_name="customfieldvalue",
            constraint=models.UniqueConstraint(fields=("field", "object_type", "object_id"),
                                               name="core_customvalue_unique"),
        ),
        migrations.AddIndex(
            model_name="favorite",
            index=models.Index(fields=["user", "-created_at"], name="core_favorite_user_at"),
        ),
        migrations.AddConstraint(
            model_name="favorite",
            constraint=models.UniqueConstraint(fields=("user", "target_key"), name="core_favorite_user_target"),
        ),
        migrations.AddIndex(
            model_name="iprule",
            index=models.Index(fields=["expires_at"], name="core_iprule_expires"),
        ),
        migrations.RunPython(seed, unseed),
    ]