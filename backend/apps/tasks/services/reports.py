"""Отчёт по эффективности сотрудников (срез 020; FR-969…978, NFR-764…767).

Завершённые задачи отбираются по `completed_at` внутри периода; «в работе» и «просроченные» —
текущее состояние на сегодня по московской дате. История изменений не реконструируется:
повторное открытие, новый срок и новый исполнитель видны как текущие значения (SPEC-020).
Сервис только читает задачи и записи времени, поэтому не пишет журнал, шину и уведомления.
"""
import csv
import datetime
import io
import re
from dataclasses import dataclass

from django.db.models import Avg, Count, DurationField, ExpressionWrapper, F, Q, Sum
from django.utils import timezone

from apps.core.models import User, UserKind, UserState
from apps.core.services import roles
from apps.core.services.audit_search import FORMULA_START
from apps.core.widgets import MOSCOW, moscow_today, parse_date
from apps.org.services import structure
from apps.tasks.models import Task, TimeEntry

PERIODS = ("day", "week", "month", "year", "custom")
TITLES = {"day": "День", "week": "Неделя", "month": "Месяц", "year": "Год", "custom": "Произвольный"}
_DATE_TOKEN = re.compile(r"\d{1,2}\.\d{1,2}\.\d{4}|\d{4}-\d{2}-\d{2}")


class ReportError(ValueError):
    """Ошибка параметров отчёта: `code` — для теста и ответа, `field` — поле формы."""

    def __init__(self, code: str, field: str, message: str):
        super().__init__(message)
        self.code, self.field, self.message = code, field, message


@dataclass(frozen=True)
class ReportPeriod:
    """Выбранный период: даты включительно и московские границы `[start, end)`.

    Для режима «Произвольный» `ranges` хранит объединённые интервалы выбранных дней;
    `date_from`/`date_to` остаются внешними границами для отображения и имени файла.
    """

    kind: str
    date_from: datetime.date
    date_to: datetime.date
    ranges: tuple[tuple[datetime.date, datetime.date], ...] = ()

    @property
    def intervals(self) -> tuple[tuple[datetime.date, datetime.date], ...]:
        return self.ranges or ((self.date_from, self.date_to),)

    @property
    def start(self):
        return self._moment(self.intervals[0][0])

    @property
    def end(self):
        return self._moment(self.intervals[-1][1] + datetime.timedelta(days=1))

    @staticmethod
    def _moment(day: datetime.date):
        return timezone.make_aware(datetime.datetime.combine(day, datetime.time.min), MOSCOW)

    @property
    def title(self) -> str:
        return TITLES[self.kind]

    @property
    def display(self) -> str:
        parts = []
        for start, end in self.intervals:
            first = start.strftime("%d.%m.%Y")
            parts.append(first if start == end else f"{first} — {end.strftime('%d.%m.%Y')}")
        return ", ".join(parts)


def _moscow_date(now=None) -> datetime.date:
    if now is None:
        return moscow_today()
    if timezone.is_naive(now):
        now = timezone.make_aware(now, MOSCOW)
    return now.astimezone(MOSCOW).date()


def _first_date(raw: str):
    """Первый день из одиночной даты или отображаемого интервала."""
    tokens = _DATE_TOKEN.findall(raw)
    if tokens:
        return parse_date(tokens[0])
    return parse_date(raw)


def _merge_ranges(ranges: list[tuple[datetime.date, datetime.date]]):
    """Объединить пересекающиеся и соседние интервалы; вернуть кортеж."""
    merged: list[tuple[datetime.date, datetime.date]] = []
    for start, end in sorted(ranges):
        if start > end:
            start, end = end, start
        if merged and start <= merged[-1][1] + datetime.timedelta(days=1):
            if end > merged[-1][1]:
                merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    return tuple(merged)


def _custom_ranges(raw: str, fallback: datetime.date):
    """Разобрать «ДД.ММ.ГГГГ — ДД.ММ.ГГГГ, ДД.ММ.ГГГГ» в объединённые интервалы."""
    if not raw:
        return ((fallback, fallback),)
    ranges = []
    for chunk in re.split(r"[,;]", raw):
        chunk = chunk.strip()
        if not chunk:
            continue
        tokens = _DATE_TOKEN.findall(chunk)
        if len(tokens) == 1:
            day = parse_date(tokens[0])
            if day is None:
                raise ReportError("report_period_date", "date", "Укажите корректную дату периода отчёта")
            ranges.append((day, day))
        elif len(tokens) == 2:
            first, second = parse_date(tokens[0]), parse_date(tokens[1])
            if first is None or second is None:
                raise ReportError("report_period_date", "date", "Укажите корректную дату периода отчёта")
            ranges.append((first, second))
        else:
            raise ReportError("report_period_date", "date", "Укажите корректную дату периода отчёта")
    if not ranges:
        raise ReportError("report_period_date", "date", "Укажите корректную дату периода отчёта")
    return _merge_ranges(ranges)


def period_from_params(params, now=None) -> ReportPeriod:
    """Период из формы: `day`/`week`/`month`/`year`/`custom` и дата или интервалы."""
    kind = (params.get("period") or "month").strip()
    if kind not in PERIODS:
        raise ReportError("report_period_kind", "period", "Неизвестный период отчёта")
    raw_date = (params.get("date") or "").strip()
    today = _moscow_date(now)
    try:
        if kind == "custom":
            ranges = _custom_ranges(raw_date, today)
            period = ReportPeriod(kind="custom", date_from=ranges[0][0], date_to=ranges[-1][1], ranges=ranges)
            for start, end in period.intervals:
                ReportPeriod._moment(start)
                ReportPeriod._moment(end + datetime.timedelta(days=1))
            return period
        if raw_date:
            chosen = _first_date(raw_date)
            if chosen is None:
                raise ReportError("report_period_date", "date", "Укажите корректную дату периода отчёта")
        else:
            chosen = today
        if kind == "day":
            date_from = date_to = chosen
        elif kind == "week":
            date_from = chosen - datetime.timedelta(days=chosen.weekday())
            date_to = date_from + datetime.timedelta(days=6)
        elif kind == "month":
            date_from = chosen.replace(day=1)
            date_to = (date_from + datetime.timedelta(days=32)).replace(day=1) - datetime.timedelta(days=1)
        else:
            date_from = chosen.replace(month=1, day=1)
            date_to = chosen.replace(month=12, day=31)
        period = ReportPeriod(kind=kind, date_from=date_from, date_to=date_to)
        period.start  # проверка представимости границ: 31.12.9999 + сутки переполняет дату
        period.end
    except (OverflowError, ValueError):
        raise ReportError("report_period_date", "date", "Укажите корректную дату периода отчёта") from None
    return period


def _period_q(field: str, period: ReportPeriod) -> Q:
    """Условие попадания момента в любой из выбранных интервалов."""
    condition = Q()
    for start, end in period.intervals:
        condition |= Q(**{
            f"{field}__gte": ReportPeriod._moment(start),
            f"{field}__lt": ReportPeriod._moment(end + datetime.timedelta(days=1)),
        })
    return condition


def scope_users(viewer):
    """Действующие сотрудники области отчёта: сам, управляемые узлы или все для администратора."""
    active = User.objects.filter(state=UserState.ACTIVE, kind=UserKind.EMPLOYEE)
    if roles.is_active_admin(viewer):
        return active
    managed = structure.managed_units(viewer)
    ids = {viewer.pk} | set(structure.subtree_member_ids(managed))
    return active.filter(pk__in=ids)


def efficiency(completed: int, in_progress: int, overdue: int):
    """Эффективность в процентах с округлением «0,5 вверх»; ноль в знаменателе — `None`."""
    denominator = completed + in_progress + overdue
    if denominator <= 0:
        return None
    return (200 * completed + denominator) // (2 * denominator)


def _counts(tasks, period: ReportPeriod, today: datetime.date):
    completed = _period_q("completed_at", period)
    opened = Q(completed_at__isnull=True)
    overdue = opened & Q(deadline__lt=today)
    in_progress = opened & (Q(deadline__isnull=True) | Q(deadline__gte=today))
    return (tasks.values("assignee_id")
            .annotate(completed=Count("pk", filter=completed),
                      in_progress=Count("pk", filter=in_progress),
                      overdue=Count("pk", filter=overdue))
            .order_by())


def _completed_aggregates(tasks, period: ReportPeriod):
    completed = _period_q("completed_at", period)
    duration = ExpressionWrapper(F("completed_at") - F("created_at"), output_field=DurationField())
    return (tasks.filter(completed)
            .values("assignee_id")
            .annotate(planned=Sum("planned_minutes", filter=Q(tracking_enabled=True)),
                      plan_defined=Count("pk", filter=Q(tracking_enabled=True,
                                                       planned_minutes__isnull=False)),
                      average=Avg(duration))
            .order_by())


def _fact(tasks, period: ReportPeriod):
    completed = _period_q("completed_at", period)
    return (TimeEntry.objects.filter(task__in=tasks.filter(completed), task__tracking_enabled=True,
                                     ended_at__isnull=False)
            .values("task__assignee_id")
            .annotate(total=Sum("minutes"))
            .order_by())


def build(viewer, params, now=None) -> dict:
    """Строки отчёта; параметры — форма, `now` для проверяемого «сегодня»."""
    period = period_from_params(params, now=now)
    today = _moscow_date(now)
    users = list(scope_users(viewer).only("pk", "full_name").order_by("full_name", "pk"))
    if not users:
        return {"period": period, "rows": [], "has_data": False, "today": today}
    tasks = Task.objects.filter(assignee_id__in=[user.pk for user in users], deleted_at__isnull=True)
    counts = {row["assignee_id"]: row for row in _counts(tasks, period, today)}
    plans = {row["assignee_id"]: row for row in _completed_aggregates(tasks, period)}
    facts = {row["task__assignee_id"]: row["total"] or 0 for row in _fact(tasks, period)}

    rows = []
    for user in users:
        count = counts.get(user.pk)
        if count is None:
            continue
        completed, in_progress, overdue = (count["completed"], count["in_progress"], count["overdue"])
        if completed + in_progress + overdue == 0:
            continue
        plan = plans.get(user.pk, {})
        average = plan.get("average")
        rows.append({
            "user_id": user.pk,
            "full_name": user.full_name,
            "completed": completed,
            "in_progress": in_progress,
            "overdue": overdue,
            "efficiency": efficiency(completed, in_progress, overdue),
            "avg_minutes": int(average.total_seconds() // 60) if average is not None else None,
            "planned_minutes": plan.get("planned") or 0,
            "fact_minutes": facts.get(user.pk, 0),
            "plan_defined": bool(plan.get("plan_defined")),
        })
    return {"period": period, "rows": rows, "has_data": bool(rows), "today": today}


def _csv_cell(value) -> str:
    """Текстовая ячейка CSV с защитой от формул: апостроф перед `=`, `+`, `-`, `@`, `\\t`, `\\r`."""
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(FORMULA_START) else text


def export(viewer, params, now=None) -> str:
    """CSV тем же строкам и числам, что экран; без названий задач, заметок и контактов."""
    data = build(viewer, params, now=now)
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, delimiter=";")
    writer.writerow(("Сотрудник", "Завершено", "В работе", "Просрочено", "Эффективность",
                     "Среднее время, мин", "План, мин", "Факт, мин", "План задан"))
    if not data["rows"]:
        writer.writerow(("нет данных",))
        return stream.getvalue()
    for row in data["rows"]:
        writer.writerow((
            _csv_cell(row["full_name"]), row["completed"], row["in_progress"], row["overdue"],
            "" if row["efficiency"] is None else row["efficiency"],
            "" if row["avg_minutes"] is None else row["avg_minutes"],
            row["planned_minutes"], row["fact_minutes"], "да" if row["plan_defined"] else "нет"))
    return stream.getvalue()


def filename(period: ReportPeriod) -> str:
    """Имя выгрузки по последнему дню периода."""
    return f"task-efficiency-{period.date_to:%Y-%m-%d}.csv"
