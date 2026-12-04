"""Отсутствия (SPEC-025, PLAN-025, этап 1): модели, типы, настройки и перенос старых отметок.

Перенос не удаляет `unavailable_*`: поля ядра убирает `core 0021` на этапе cutover,
после перевода всех потребителей. Записи этапа 1 помечены `legacy_stage="preliminary"`
и не участвуют в новых службах до финальной сверки.
"""
import datetime

import apps.core.models._util
from django.db import migrations, models
from django.db.models import Q, Value
from django.utils import timezone


def seed_types(apps, schema_editor):
    AbsenceType = apps.get_model("org", "AbsenceType")
    AbsenceSettings = apps.get_model("org", "AbsenceSettings")
    types = [
        ("vacation", "Ежегодный отпуск", 10, True, False),
        ("business_trip", "Командировка", 20, True, False),
        ("sick_leave", "Больничный", 30, False, False),
        ("unpaid_leave", "Отгул за свой счёт", 40, False, False),
        ("unavailable", "Недоступность", 90, False, True),
    ]
    for code, title, order, requires_approval, system in types:
        AbsenceType.objects.using(schema_editor.connection.alias).get_or_create(
            code=code,
            defaults={"title": title, "order": order, "requires_approval": requires_approval,
                      "system": system, "active": True},
        )
    AbsenceSettings.objects.using(schema_editor.connection.alias).get_or_create(pk=1)


def copy_legacy(apps, schema_editor):
    User = apps.get_model("core", "User")
    Absence = apps.get_model("org", "Absence")
    AbsenceType = apps.get_model("org", "AbsenceType")
    AbsenceSettings = apps.get_model("org", "AbsenceSettings")
    db = schema_editor.connection.alias
    now = timezone.now()
    today = timezone.localdate()
    unavailable = AbsenceType.objects.using(db).get(code="unavailable")
    settings = AbsenceSettings.objects.using(db).get(pk=1)
    if settings.legacy_migrated_at is not None:
        return
    users = (User.objects.using(db).filter(unavailable_until__isnull=False)
             .only("pk", "unavailable_until", "unavailable_note", "unavailable_by_id", "unavailable_at"))
    for user in users.iterator(chunk_size=500):
        end = user.unavailable_until
        if end is None:
            continue
        start = end if end < today else today
        note = (user.unavailable_note or "")[:500]
        created = user.unavailable_at or now
        first = True
        cursor = start
        while cursor <= end:
            remaining = (end - cursor).days
            chunk_end = cursor + datetime.timedelta(days=min(365, remaining))
            Absence.objects.using(db).create(
                user_id=user.pk,
                type=unavailable,
                start_date=cursor,
                end_date=chunk_end,
                state="approved",
                author_id=user.unavailable_by_id,
                reason=note if first else "",
                migrated=True,
                migrated_from_at=user.unavailable_at,
                legacy_stage="preliminary",
                release_applied_at=now if end < today else None,
                release_applied_epoch=1 if end < today else None,
                created_at=created,
                updated_at=now,
            )
            first = False
            if chunk_end >= end:
                break
            cursor = chunk_end + datetime.timedelta(days=1)
    settings.legacy_migrated_at = now
    settings.save(using=db, update_fields=["legacy_migrated_at"])


def unseed(apps, schema_editor):
    Absence = apps.get_model("org", "Absence")
    AbsenceReleaseTicket = apps.get_model("org", "AbsenceReleaseTicket")
    AbsenceType = apps.get_model("org", "AbsenceType")
    AbsenceSettings = apps.get_model("org", "AbsenceSettings")
    db = schema_editor.connection.alias
    AbsenceReleaseTicket.objects.using(db).all().delete()
    Absence.objects.using(db).all().delete()
    AbsenceType.objects.using(db).all().delete()
    AbsenceSettings.objects.using(db).all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ("org", "0002_initial_data"),
        ("core", "0020_groups_permissions"),
    ]

    operations = [
        migrations.CreateModel(
            name="AbsenceType",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.SlugField(max_length=32, unique=True, verbose_name="код")),
                ("title", models.CharField(max_length=64, verbose_name="название")),
                ("order", models.PositiveSmallIntegerField(default=0, verbose_name="порядок")),
                ("active", models.BooleanField(default=True, verbose_name="активен")),
                ("requires_approval", models.BooleanField(default=False, verbose_name="требует согласования")),
                ("system", models.BooleanField(default=False, verbose_name="системный")),
                ("created_at", models.DateTimeField(default=apps.core.models._util.now,
                                                   verbose_name="создан")),
                ("updated_at", models.DateTimeField(default=apps.core.models._util.now,
                                                   verbose_name="изменён")),
            ],
            options={"default_permissions": (), "ordering": ["order", "pk"],
                     "verbose_name": "тип отсутствия", "verbose_name_plural": "типы отсутствий"},
        ),
        migrations.CreateModel(
            name="AbsenceSettings",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("reason_retention_months", models.PositiveSmallIntegerField(default=12, verbose_name="срок причины, месяцев")),
                ("history_retention_months", models.PositiveSmallIntegerField(default=36, verbose_name="срок истории, месяцев")),
                ("legacy_migrated_at", models.DateTimeField(blank=True, null=True, verbose_name="старые отметки перенесены")),
                ("updated_at", models.DateTimeField(default=apps.core.models._util.now,
                                                   verbose_name="изменены")),
                ("updated_by", models.ForeignKey(blank=True, null=True, on_delete=models.deletion.SET_NULL,
                                                 related_name="+", to="core.user", verbose_name="кем изменены")),
            ],
            options={"default_permissions": (), "verbose_name": "настройки отсутствий",
                     "verbose_name_plural": "настройки отсутствий"},
        ),
        migrations.AddConstraint(
            model_name="absencesettings",
            constraint=models.UniqueConstraint(Value(1), name="org_absencesettings_single_row"),
        ),
        migrations.AddConstraint(
            model_name="absencesettings",
            constraint=models.CheckConstraint(
                condition=Q(reason_retention_months__gte=1, reason_retention_months__lte=120),
                name="org_absencesettings_reason_range"),
        ),
        migrations.AddConstraint(
            model_name="absencesettings",
            constraint=models.CheckConstraint(
                condition=Q(history_retention_months__gte=12, history_retention_months__lte=120),
                name="org_absencesettings_history_range"),
        ),
        migrations.CreateModel(
            name="Absence",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("start_date", models.DateField(verbose_name="начало")),
                ("end_date", models.DateField(verbose_name="окончание")),
                ("state", models.CharField(choices=[("pending", "на согласовании"), ("approved", "согласовано"),
                                                     ("rejected", "отклонено"), ("cancelled", "отменено")],
                                           default="pending", max_length=16, verbose_name="состояние")),
                ("reason", models.CharField(blank=True, default="", max_length=500, verbose_name="причина")),
                ("decided_at", models.DateTimeField(blank=True, null=True, verbose_name="решено")),
                ("decision_comment", models.CharField(blank=True, default="", max_length=500, verbose_name="комментарий решения")),
                ("version", models.PositiveIntegerField(default=1, verbose_name="версия")),
                ("migrated", models.BooleanField(default=False, verbose_name="перенесено")),
                ("migrated_from_at", models.DateTimeField(blank=True, null=True, verbose_name="старая отметка")),
                ("legacy_stage", models.CharField(blank=True, choices=[("preliminary", "предварительная копия"),
                                                                        ("final", "финальная сверка")],
                                                  max_length=16, null=True, verbose_name="стадия переноса")),
                ("release_applied_at", models.DateTimeField(blank=True, null=True, verbose_name="заявки возвращены")),
                ("release_epoch", models.PositiveIntegerField(default=1, verbose_name="эпоха возврата")),
                ("release_applied_epoch", models.PositiveIntegerField(blank=True, null=True, verbose_name="эпоха возврата выполнена")),
                ("created_at", models.DateTimeField(default=apps.core.models._util.now,
                                                   verbose_name="создано")),
                ("updated_at", models.DateTimeField(default=apps.core.models._util.now,
                                                   verbose_name="изменено")),
                ("author", models.ForeignKey(blank=True, null=True, on_delete=models.deletion.PROTECT,
                                             related_name="+", to="core.user", verbose_name="автор")),
                ("approver", models.ForeignKey(blank=True, null=True, on_delete=models.deletion.SET_NULL,
                                               related_name="+", to="core.user", verbose_name="согласующий")),
                ("type", models.ForeignKey(on_delete=models.deletion.PROTECT, related_name="absences",
                                           to="org.absencetype", verbose_name="тип")),
                ("user", models.ForeignKey(on_delete=models.deletion.PROTECT, related_name="absences",
                                           to="core.user", verbose_name="сотрудник")),
            ],
            options={"default_permissions": (),
                     "ordering": ["start_date", "pk"],
                     "verbose_name": "отсутствие", "verbose_name_plural": "отсутствия"},
        ),
        migrations.CreateModel(
            name="AbsenceReleaseTicket",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("epoch", models.PositiveIntegerField(verbose_name="эпоха")),
                ("ticket_id", models.PositiveBigIntegerField(verbose_name="заявка")),
                ("outcome", models.CharField(choices=[("returned", "возвращена"), ("skipped", "пропущена")],
                                             max_length=16, verbose_name="исход")),
                ("processed_at", models.DateTimeField(default=apps.core.models._util.now,
                                                      verbose_name="обработана")),
                ("absence", models.ForeignKey(on_delete=models.deletion.CASCADE, related_name="release_tickets",
                                              to="org.absence", verbose_name="отсутствие")),
            ],
            options={"default_permissions": (), "verbose_name": "возврат заявки", "verbose_name_plural": "возвраты заявки"},
        ),
        migrations.AddIndex(
            model_name="absence",
            index=models.Index(fields=["user", "start_date", "end_date"], name="org_absence_user_dates"),
        ),
        migrations.AddIndex(
            model_name="absence",
            index=models.Index(fields=["state", "end_date"], name="org_absence_state_end"),
        ),
        migrations.AddConstraint(
            model_name="absence",
            constraint=models.CheckConstraint(condition=Q(end_date__gte=models.F("start_date")),
                                             name="org_absence_dates_order"),
        ),
        migrations.AddConstraint(
            model_name="absence",
            constraint=models.CheckConstraint(
                condition=Q(state__in=("pending", "approved", "rejected", "cancelled")),
                name="org_absence_state"),
        ),
        migrations.AddConstraint(
            model_name="absence",
            constraint=models.CheckConstraint(
                condition=Q(legacy_stage__isnull=True) | Q(legacy_stage__in=("preliminary", "final")),
                name="org_absence_legacy_stage"),
        ),
        migrations.AddConstraint(
            model_name="absencereleaseticket",
            constraint=models.UniqueConstraint(fields=["absence", "epoch", "ticket_id"],
                                               name="org_absencerelease_absence_epoch_ticket_uniq"),
        ),
        migrations.RunPython(seed_types, unseed),
        migrations.RunPython(copy_legacy, migrations.RunPython.noop),
    ]
