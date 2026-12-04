"""Рабочие отчёты и автосообщения (SPEC-026, PLAN-026, этап 1).

Создаёт модели отчётов, снимка получателей, настроек и журнала каналов;
строки настроек появляются миграцией данных.
"""

import apps.core.models._util
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def seed_settings(apps, schema_editor):
    WorkReportSettings = apps.get_model("org", "WorkReportSettings")
    AnnouncementSettings = apps.get_model("org", "AnnouncementSettings")
    db = schema_editor.connection.alias
    WorkReportSettings.objects.using(db).get_or_create(pk=1)
    AnnouncementSettings.objects.using(db).get_or_create(pk=1)


def unseed_settings(apps, schema_editor):
    WorkReportSettings = apps.get_model("org", "WorkReportSettings")
    AnnouncementSettings = apps.get_model("org", "AnnouncementSettings")
    db = schema_editor.connection.alias
    WorkReportSettings.objects.using(db).filter(pk=1).delete()
    AnnouncementSettings.objects.using(db).filter(pk=1).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('org', '0003_absences'),
        ('core', '0021_remove_unavailability'),
    ]

    operations = [
        migrations.CreateModel(
            name='WorkReport',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('week_start', models.DateField(verbose_name='начало недели')),
                ('week_end_exclusive', models.DateField(verbose_name='следующий понедельник')),
                ('text', models.TextField(verbose_name='текст')),
                ('plans', models.TextField(blank=True, default='', verbose_name='планы')),
                ('state', models.CharField(choices=[('submitted', 'сдан'), ('confirmed', 'подтверждён')], default='submitted', max_length=16, verbose_name='состояние')),
                ('submitted_at', models.DateTimeField(default=apps.core.models._util.now, verbose_name='сдан')),
                ('is_late', models.BooleanField(default=False, verbose_name='с опозданием')),
                ('confirmed_at', models.DateTimeField(blank=True, null=True, verbose_name='подтверждён')),
                ('rating', models.CharField(choices=[('positive', 'положительная'), ('negative', 'отрицательная'), ('none', 'без оценки')], default='none', max_length=16, verbose_name='оценка')),
                ('comment', models.CharField(blank=True, default='', max_length=500, verbose_name='комментарий')),
                ('version', models.PositiveIntegerField(default=1, verbose_name='версия')),
                ('text_cleared_at', models.DateTimeField(blank=True, null=True, verbose_name='текст очищен')),
                ('created_at', models.DateTimeField(default=apps.core.models._util.now, verbose_name='создан')),
                ('updated_at', models.DateTimeField(default=apps.core.models._util.now, verbose_name='изменён')),
                ('author', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='work_reports', to=settings.AUTH_USER_MODEL, verbose_name='автор')),
                ('confirmer', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL, verbose_name='подтвердил')),
            ],
            options={
                'verbose_name': 'рабочий отчёт',
                'verbose_name_plural': 'рабочие отчёты',
                'ordering': ['-week_start', '-pk'],
                'default_permissions': (),
            },
        ),
        migrations.CreateModel(
            name='WorkReportRecipient',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('basis', models.CharField(choices=[('head', 'руководитель'), ('deputy', 'заместитель'), ('manage', 'управление структурой')], max_length=16, verbose_name='основание')),
                ('report', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='recipients', to='org.workreport', verbose_name='отчёт')),
                ('unit', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='org.unit', verbose_name='узел')),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL, verbose_name='получатель')),
            ],
            options={
                'verbose_name': 'получатель отчёта',
                'verbose_name_plural': 'получатели отчёта',
                'default_permissions': (),
            },
        ),
        migrations.CreateModel(
            name='WorkReportSettings',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('text_retention_months', models.PositiveSmallIntegerField(default=12, verbose_name='срок текста, месяцев')),
                ('history_retention_months', models.PositiveSmallIntegerField(default=36, verbose_name='срок истории, месяцев')),
                ('updated_at', models.DateTimeField(default=apps.core.models._util.now, verbose_name='изменены')),
                ('updated_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL, verbose_name='кем изменены')),
            ],
            options={
                'verbose_name': 'настройки рабочих отчётов',
                'verbose_name_plural': 'настройки рабочих отчётов',
                'default_permissions': (),
            },
        ),
        migrations.CreateModel(
            name='AnnouncementLog',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('transition_id', models.UUIDField(verbose_name='переход')),
                ('event', models.CharField(choices=[('hire', 'приём'), ('dismiss', 'увольнение')], max_length=16, verbose_name='событие')),
                ('channel', models.CharField(choices=[('chat', 'общий чат'), ('feed', 'лента')], max_length=8, verbose_name='канал')),
                ('status', models.CharField(choices=[('pending', 'ожидает'), ('posted', 'отправлено'), ('skipped', 'пропущено'), ('failed', 'ошибка')], default='pending', max_length=16, verbose_name='состояние')),
                ('created_at', models.DateTimeField(default=apps.core.models._util.now, verbose_name='создана')),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL, verbose_name='сотрудник')),
            ],
            options={
                'verbose_name': 'журнал автосообщений',
                'verbose_name_plural': 'журнал автосообщений',
                'default_permissions': (),
                'indexes': [models.Index(fields=['transition_id'], name='org_announcementlog_transition'), models.Index(fields=['created_at'], name='org_announcementlog_created')],
                'constraints': [models.UniqueConstraint(fields=('transition_id', 'channel'), name='org_announcementlog_transition_channel_uniq'), models.CheckConstraint(condition=models.Q(('event__in', ('hire', 'dismiss'))), name='org_announcementlog_event'), models.CheckConstraint(condition=models.Q(('channel__in', ('chat', 'feed'))), name='org_announcementlog_channel'), models.CheckConstraint(condition=models.Q(('status__in', ('pending', 'posted', 'skipped', 'failed'))), name='org_announcementlog_status')],
            },
        ),
        migrations.CreateModel(
            name='AnnouncementSettings',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('chat_on_hire', models.BooleanField(default=True, verbose_name='чат при приёме')),
                ('feed_on_hire', models.BooleanField(default=True, verbose_name='лента при приёме')),
                ('chat_on_dismiss', models.BooleanField(default=True, verbose_name='чат при увольнении')),
                ('updated_at', models.DateTimeField(default=apps.core.models._util.now, verbose_name='изменены')),
                ('updated_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL, verbose_name='кем изменены')),
            ],
            options={
                'verbose_name': 'настройки автосообщений',
                'verbose_name_plural': 'настройки автосообщений',
                'default_permissions': (),
                'constraints': [models.UniqueConstraint(models.Value(1), name='org_announcementsettings_single_row')],
            },
        ),
        migrations.AddIndex(
            model_name='workreport',
            index=models.Index(fields=['author', '-week_start'], name='org_workreport_author_week'),
        ),
        migrations.AddIndex(
            model_name='workreport',
            index=models.Index(fields=['state', 'week_end_exclusive'], name='org_workreport_state_week'),
        ),
        migrations.AddIndex(
            model_name='workreport',
            index=models.Index(fields=['week_end_exclusive', 'text_cleared_at'], name='org_workreport_week_cleared'),
        ),
        migrations.AddConstraint(
            model_name='workreport',
            constraint=models.UniqueConstraint(fields=('author', 'week_start'), name='org_workreport_author_week_uniq'),
        ),
        migrations.AddConstraint(
            model_name='workreport',
            constraint=models.CheckConstraint(condition=models.Q(('week_end_exclusive__gt', models.F('week_start'))), name='org_workreport_week_order'),
        ),
        migrations.AddConstraint(
            model_name='workreport',
            constraint=models.CheckConstraint(condition=models.Q(('state__in', ('submitted', 'confirmed'))), name='org_workreport_state'),
        ),
        migrations.AddConstraint(
            model_name='workreport',
            constraint=models.CheckConstraint(condition=models.Q(('rating__in', ('positive', 'negative', 'none'))), name='org_workreport_rating'),
        ),
        migrations.AddIndex(
            model_name='workreportrecipient',
            index=models.Index(fields=['user', 'report'], name='org_wrrecipient_user_report'),
        ),
        migrations.AddConstraint(
            model_name='workreportrecipient',
            constraint=models.UniqueConstraint(fields=('report', 'user'), name='org_workreportrecipient_report_user_uniq'),
        ),
        migrations.AddConstraint(
            model_name='workreportrecipient',
            constraint=models.CheckConstraint(condition=models.Q(('basis__in', ('head', 'deputy', 'manage'))), name='org_workreportrecipient_basis'),
        ),
        migrations.AddConstraint(
            model_name='workreportsettings',
            constraint=models.UniqueConstraint(models.Value(1), name='org_workreportsettings_single_row'),
        ),
        migrations.AddConstraint(
            model_name='workreportsettings',
            constraint=models.CheckConstraint(condition=models.Q(('text_retention_months__gte', 1), ('text_retention_months__lte', 120)), name='org_workreportsettings_text_range'),
        ),
        migrations.AddConstraint(
            model_name='workreportsettings',
            constraint=models.CheckConstraint(condition=models.Q(('history_retention_months__gte', 12), ('history_retention_months__lte', 120)), name='org_workreportsettings_history_range'),
        ),
        migrations.RunPython(seed_settings, unseed_settings),
    ]
