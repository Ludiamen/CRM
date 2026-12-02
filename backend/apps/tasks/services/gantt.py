"""Гант только для чтения (SPEC-023, этап 4): московские даты и пакетная раскладка."""
import calendar
import re
from datetime import date
from zoneinfo import ZoneInfo

from django.db.models import F, Q
from django.db.models.functions import TruncDate
from django.utils import timezone

from apps.tasks.models import TaskLink
from apps.tasks.services import list as task_list

MSK = ZoneInfo("Europe/Moscow")
DAY_WIDTH = 32
ROW_HEIGHT = 40
HEADER_HEIGHT = 32
PADDING = 12
BAR_HEIGHT = 18


def month_bounds(month):
    """Первый и последний день YYYY-MM; без параметра — текущий месяц Москвы."""
    if month in (None, ""):
        current = timezone.localtime(timezone.now(), MSK).date()
        year, number = current.year, current.month
    else:
        if not isinstance(month, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}", month):
            raise ValueError("Ожидается месяц ГГГГ-ММ")
        year, number = map(int, month.split("-"))
    start = date(year, number, 1)
    return start, date(year, number, calendar.monthrange(year, number)[1])


def created_date(task):
    """Календарная дата создания всегда по Москве, не по активному часовому поясу."""
    return timezone.localtime(task.created_at, MSK).date()


def filter_id(value):
    """Положительный BigAutoField; слишком длинные числа не уходят в PostgreSQL."""
    if value in (None, ""):
        return None
    value = str(value)
    if not re.fullmatch(r"[0-9]{1,19}", value):
        raise ValueError("Некорректный фильтр")
    number = int(value)
    if not 0 < number <= 2**63 - 1:
        raise ValueError("Некорректный фильтр")
    return number


def rows(viewer, month, group=None, assignee=None):
    """Материализованные строки месяца, два списка вне шкалы и один пакет связей.

    Некорректные интервалы и отсутствие срока отбираются независимо от месяца.
    TruncDate получает явный tzinfo — тот же перевод, что created_date:
    https://docs.djangoproject.com/en/5.2/ref/models/database-functions/#truncdate
    """
    start, end = month_bounds(month)
    query = task_list._base(viewer)
    for field, value in (("group_id", group), ("assignee_id", assignee)):
        number = filter_id(value)
        if number is not None:
            query = query.filter(**{field: number})
    query = query.annotate(gantt_created=TruncDate("created_at", tzinfo=MSK))
    query = query.filter(
        Q(deadline__isnull=True) | Q(deadline__lt=F("gantt_created"))
        | Q(gantt_created__lte=end, deadline__gte=start))
    result = {"start": start, "end": end, "rows": [], "no_deadline": [], "out_of_scale": []}
    for task in query.select_related("assignee", "group").order_by("created_at", "pk"):
        if task.deadline is None:
            result["no_deadline"].append(task)
        elif task.deadline < created_date(task):
            result["out_of_scale"].append(task)
        else:
            result["rows"].append(task)
    visible_ids = [task.pk for task in result["rows"]]
    result["links"] = list(TaskLink.objects.filter(
        task_id__in=visible_ids, depends_on_id__in=visible_ids).order_by("pk"))
    return result


def layout(rows, links):
    """Чистая SVG-раскладка без запросов: обе границы полосы включительны.

    Первый символ типа — конец предшественника, второй — зависимой задачи.
    Даже лишняя переданная связь не выводится, если хотя бы одного конца нет.
    """
    start, end = rows["start"], rows["end"]
    days = (end - start).days + 1
    bars = []
    for task in rows["rows"]:
        created = created_date(task)
        first, last = max(start, created), min(end, task.deadline)
        if last < first:
            continue
        index = len(bars)
        bars.append({
            "task": task, "created": created, "start": first, "end": last,
            "x": PADDING + (first - start).days * DAY_WIDTH,
            "y": HEADER_HEIGHT + index * ROW_HEIGHT + 11,
            "width": ((last - first).days + 1) * DAY_WIDTH,
            "height": BAR_HEIGHT,
        })
    by_id = {bar["task"].pk: bar for bar in bars}
    arrows = []
    for link in links:
        source, target = by_id.get(link.depends_on_id), by_id.get(link.task_id)
        if source is None or target is None:
            continue
        x1 = source["x"] + (source["width"] if link.type[0] == "f" else 0)
        x2 = target["x"] + (target["width"] if link.type[1] == "f" else 0)
        y1, y2 = source["y"] + BAR_HEIGHT // 2, target["y"] + BAR_HEIGHT // 2
        # Отступ у каждого конца и проход между строками не залезают за SVG.
        turn1 = x1 + (8 if link.type[0] == "f" else -8)
        turn2 = x2 + (8 if link.type[1] == "f" else -8)
        middle = source["y"] + BAR_HEIGHT + 6
        path = f"M {x1} {y1} H {turn1} V {middle} H {turn2} V {y2} H {x2}"
        arrows.append({
            "link": link, "label": link.get_type_display(), "type": link.type.upper(),
            "x1": x1, "x2": x2, "y1": y1, "y2": y2,
            "label_x": turn1, "label_y": middle - 2, "path": path,
        })
    return {
        "bars": bars, "links": arrows,
        "width": days * DAY_WIDTH + 2 * PADDING,
        "height": HEADER_HEIGHT + len(bars) * ROW_HEIGHT,
        "days": [{"day": day + 1, "x": PADDING + day * DAY_WIDTH,
                  "label_x": PADDING + day * DAY_WIDTH + DAY_WIDTH // 2}
                 for day in range(days)],
    }
