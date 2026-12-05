"""Обезличенная статистика поиска (PLAN-027, FR-1098…FR-1101).

Хранится только нормализованная фраза, число поисков, число поисков без
результата и первое/последнее появление. Сотрудник, IP, сессия и отдельные
посещения не сохраняются. Ошибка записи не меняет ответ поиска.
"""
import datetime
import logging
import re

from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from apps.core.models import QueryStat

log = logging.getLogger(__name__)

MAX_LENGTH = 200
SPACES = re.compile(r"\s+")


def normalize(text: str) -> str:
    """Края обрезаны, пробелы сжаты, регистр нижний, не длиннее 200 знаков."""
    value = SPACES.sub(" ", (text or "").strip()).lower()
    return value[:MAX_LENGTH]


def record(text: str, *, zero_result: bool) -> None:
    """Увеличивает счётчик фразы; пустая фраза не пишется; ошибка не выходит наружу."""
    phrase = normalize(text)
    if not phrase:
        return
    now = timezone.now()
    try:
        with transaction.atomic():
            stat, created = QueryStat.objects.get_or_create(
                phrase=phrase,
                defaults={"count": 1, "zero_count": 1 if zero_result else 0,
                          "first_seen": now, "last_seen": now})
            if not created:
                QueryStat.objects.filter(pk=stat.pk).update(
                    count=F("count") + 1,
                    zero_count=F("zero_count") + (1 if zero_result else 0),
                    last_seen=now)
    except IntegrityError:
        # гонка двух одинаковых фраз: строка уже создана другим запросом
        try:
            with transaction.atomic():
                QueryStat.objects.filter(phrase=phrase).update(
                    count=F("count") + 1,
                    zero_count=F("zero_count") + (1 if zero_result else 0),
                    last_seen=now)
        except Exception as exc:  # noqa: BLE001 — статистика не должна ломать поиск
            log.error("search stat update failed: error=%s", type(exc).__name__)
    except Exception as exc:  # noqa: BLE001 — статистика не должна ломать поиск
        log.error("search stat write failed: error=%s", type(exc).__name__)


def report(*, since: datetime.date | None = None, until: datetime.date | None = None,
           zero_only: bool = False, order: str = "count") -> list[QueryStat]:
    """Строки отчёта по последнему появлению; сортировка — из белого списка."""
    rows = QueryStat.objects.all()
    if since is not None:
        rows = rows.filter(last_seen__date__gte=since)
    if until is not None:
        rows = rows.filter(last_seen__date__lte=until)
    if zero_only:
        rows = rows.filter(zero_count__gt=0)
    ordering = {"count": ("-count", "phrase"), "last_seen": ("-last_seen", "phrase")}
    return list(rows.order_by(*ordering.get(order, ordering["count"])))


def purge(days: int, *, now=None) -> int:
    """Удаляет счётчики, не встречавшиеся дольше `days`; повторный запуск идемпотентен."""
    days = max(int(days), 1)
    moment = now or timezone.now()
    deleted, _ = QueryStat.objects.filter(last_seen__lt=moment - datetime.timedelta(days=days)).delete()
    return deleted
