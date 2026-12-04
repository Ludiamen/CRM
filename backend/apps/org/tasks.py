"""Ночные задания `org` (T-2218, FR-141, FR-145; CONTRACT-002, § 3)."""
from datetime import timedelta

from django.db.models import F, Q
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
