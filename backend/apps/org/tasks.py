"""Ночные задания `org` (T-2218, FR-141, FR-145; CONTRACT-002, § 3)."""
from datetime import timedelta

from django.db.models import F, Q
from django.db import transaction
from django.utils import timezone

from apps.org.models import CalendarUpload, StaffImport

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
    month = day.month - 1 + months
    year = day.year + month // 12
    month = month % 12 + 1
    import calendar as _calendar

    return day.replace(year=year, month=month, day=min(day.day, _calendar.monthrange(year, month)[1]))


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
