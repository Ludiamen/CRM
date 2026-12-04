"""Ночные задания `org` (T-2218, FR-141, FR-145; CONTRACT-002, § 3)."""
from datetime import timedelta

from django.db.models import F, Q
from django.db import transaction
from django.utils import timezone

from apps.org.models import CalendarUpload, StaffImport
from apps.org.services import dates

# Неподтверждённый предпросмотр живёт сутки
PREVIEW_KEEP = timedelta(days=1)


def purge_previews() -> int:
    """Удаляет неподтверждённые предпросмотры загрузки сотрудников и календаря старше суток; возвращает число строк."""
    border = timezone.now() - PREVIEW_KEEP
    total = 0
    for model in (StaffImport, CalendarUpload):
        total += model.objects.filter(state="preview", created_at__lt=border).delete()[0]
    return total


def sync_absences() -> int:
    """Активация согласованных отсутствий и догон пропущенных запусков (FR-1048)."""
    from apps.org.models import Absence
    from apps.org.services import absences

    today = timezone.localdate()
    rows = (Absence.objects.filter(state=Absence.State.APPROVED, start_date__lte=today, end_date__gte=today)
            .filter(Q(legacy_stage__isnull=True) | Q(legacy_stage="final"))
            .exclude(release_applied_epoch=F("release_epoch")).values_list("pk", flat=True))
    count = 0
    for pk in rows:
        absences.apply_activation(pk)
        count += 1
    return count


def _add_months(day, months):
    """Совместимость 025: календарные месяцы с прижатием дня к концу месяца."""
    return dates.add_months(day, months)


def _due(end_date, months):
    return _add_months(end_date, months)


def purge_reasons() -> int:
    """Очищает причину и комментарий после срока; возвращает число записей."""
    from apps.core.services import audit
    from apps.org.models import Absence, AbsenceSettings

    settings = AbsenceSettings.objects.get(pk=1)
    today = timezone.localdate()
    total = 0
    ids = Absence.objects.filter(end_date__lt=today).exclude(reason="", decision_comment="").values_list("pk", flat=True)
    for pk in ids.iterator(chunk_size=500):
        with transaction.atomic():
            row = Absence.objects.select_for_update().filter(pk=pk).first()
            if row is None or row.end_date >= today or _due(row.end_date, settings.reason_retention_months) > today:
                continue
            if not row.reason and not row.decision_comment:
                continue
            total += Absence.objects.filter(pk=pk).update(reason="", decision_comment="")
    if total:
        audit.record("absence.purged", actor=None, object_type="absence", after={"count": total})
    return total


def purge_history() -> int:
    """Удаляет записи после срока хранения; возвращает число записей."""
    from apps.core.services import audit
    from apps.org.models import Absence, AbsenceSettings

    settings = AbsenceSettings.objects.get(pk=1)
    today = timezone.localdate()
    total = 0
    ids = Absence.objects.filter(end_date__lt=today).values_list("pk", flat=True)
    for pk in ids.iterator(chunk_size=500):
        with transaction.atomic():
            row = Absence.objects.select_for_update().filter(pk=pk).first()
            if row is None or row.end_date >= today or _due(row.end_date, settings.history_retention_months) > today:
                continue
            row.delete()
            total += 1
    if total:
        audit.record("absence.purged", actor=None, object_type="absence", after={"count": total})
    return total


def report_reminders(now=None) -> int:
    """Напоминания о последней завершённой неделе (SPEC-026, FR-1067)."""
    from apps.core import events
    from apps.core.extensions import Draft
    from apps.notify.services import dispatch as notify_dispatch
    from apps.org.services import reports

    week = reports.last_completed_week(now).isoformat()
    user_ids = reports.due_user_ids(now)
    for user_id in user_ids:
        notify_dispatch.create_once("org.report_due", [Draft(
            user_id=user_id, text="Нужно сдать рабочий отчёт",
            url=f"/reports/new/?week={week}", object_ref=f"org.report_due:{user_id}:{week}")])
        events.publish("org.report_due", user_id=user_id, week_start=week,
                       object_ref=f"org.report_due:{user_id}:{week}")
    return len(user_ids)


def _chunks(queryset):
    last = 0
    while True:
        rows = list(queryset.filter(pk__gt=last).order_by("pk").values_list("pk", "version")[:500])
        if not rows:
            return
        yield rows
        last = rows[-1][0]


def _clear_chunk(rows, today, settings) -> int:
    from apps.core.services import audit
    from apps.org.models import WorkReport

    count = 0
    with transaction.atomic():
        for pk, expected in rows:
            row = WorkReport.objects.select_for_update().filter(pk=pk).first()
            if row is None or row.version != expected or row.text_cleared_at is not None:
                continue
            if dates.add_months(row.week_end_exclusive, settings.text_retention_months) > today:
                continue
            row.text, row.plans, row.comment = "", "", ""
            row.text_cleared_at = timezone.now()
            row.version += 1
            row.updated_at = row.text_cleared_at
            row.save(update_fields=["text", "plans", "comment", "text_cleared_at", "version", "updated_at"])
            count += 1
        if count:
            audit.record("report.text_cleared", actor=None, object_type="work_report", after={"count": count})
    return count


def _delete_chunk(rows, today, settings) -> int:
    from apps.core.services import audit
    from apps.org.models import WorkReport

    count = 0
    with transaction.atomic():
        for pk, expected in rows:
            row = WorkReport.objects.select_for_update().filter(pk=pk).first()
            if row is None or row.version != expected:
                continue
            if dates.add_months(row.week_end_exclusive, settings.history_retention_months) > today:
                continue
            row.delete()
            count += 1
        if count:
            audit.record("report.purged", actor=None, object_type="work_report", after={"count": count})
    return count


def purge_reports() -> int:
    """Очищает тексты и удаляет отчёты по срокам (SPEC-026, FR-1070)."""
    from apps.org.models import WorkReport, WorkReportSettings

    settings = WorkReportSettings.objects.get(pk=1)
    today = dates.moscow_today()
    cleared = 0
    for rows in _chunks(WorkReport.objects.filter(text_cleared_at__isnull=True)):
        cleared += _clear_chunk(rows, today, settings)
    deleted = 0
    for rows in _chunks(WorkReport.objects.all()):
        deleted += _delete_chunk(rows, today, settings)
    return cleared + deleted
