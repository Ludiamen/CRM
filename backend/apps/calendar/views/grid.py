"""Сетка встреч: месяц и неделя, панель дня (PLAN-016, T-16034, T-16035)."""
from calendar import monthrange
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_date

from apps.core.views.common import render_page
from apps.org.services import structure

from ..models import Calendar, Event
from ..services import recurrence

MOSCOW = ZoneInfo("Europe/Moscow")


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _window(view: str, anchor: date):
    if view == "week":
        start = _monday(anchor)
        return start, start + timedelta(days=7), [start + timedelta(days=n) for n in range(7)]
    first = anchor.replace(day=1)
    start = _monday(first)
    next_month = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
    end = _monday(next_month - timedelta(days=1)) + timedelta(days=7)
    days = [start + timedelta(days=n) for n in range((end - start).days)]
    return start, end, days


def _visible(actor, start_at, end_at):
    from ..models import EventParticipant

    units = structure.unit_chain_ids(actor) | structure.managed_units(actor)
    window = (Q(recurrence="none", start_at__lt=end_at, end_at__gt=start_at)
              | (~Q(recurrence="none") & Q(start_at__lt=end_at)
                 & (Q(recurrence_until__isnull=True)
                    | Q(recurrence_until__gte=start_at.astimezone(MOSCOW).date()))))
    base = Event.objects.filter(state=Event.State.ACTIVE).filter(window)
    audience = base.filter(Q(calendar__kind=Calendar.Kind.COMPANY)
                           | Q(calendar__kind=Calendar.Kind.USER, calendar__owner_user=actor)
                           | Q(calendar__kind=Calendar.Kind.UNIT, calendar__owner_unit_id__in=units))
    mine = EventParticipant.objects.filter(user=actor, status__in=("pending", "accepted", "maybe", "organizer"))
    invited = base.filter(pk__in=mine.values("event_id"))
    rows = {event.pk: event for event in audience.select_related("calendar", "organizer")}
    for event in invited.select_related("calendar", "organizer"):
        rows.setdefault(event.pk, event)
    declined = set(EventParticipant.objects.filter(user=actor, status="declined").values_list("event_id", flat=True))
    return [event for pk, event in rows.items() if pk not in declined]


@login_required
def index(request):
    view = request.GET.get("view", "month")
    if view not in ("month", "week"):
        view = "month"
    anchor = parse_date(request.GET.get("date", "")) or timezone.localdate()
    start_day, end_day, days = _window(view, anchor)
    start_at = datetime.combine(start_day, time(0, 0), tzinfo=MOSCOW)
    end_at = datetime.combine(end_day, time(0, 0), tzinfo=MOSCOW)

    by_day = {day: [] for day in days}
    events = _visible(request.user, start_at, end_at)
    from ..models import EventParticipant

    mine_ids = set(EventParticipant.objects.filter(event_id__in=[event.pk for event in events],
                                                    user=request.user).values_list("event_id", flat=True))
    for event in events:
        moments = [event.start_at] if event.recurrence == "none" else list(
            recurrence.occurrences(event, start_at, end_at))
        for moment in moments:
            local = moment.astimezone(MOSCOW)
            if local.date() in by_day:
                by_day[local.date()].append({"event": event, "at": local,
                                             "mine": event.pk in mine_ids})
    for rows in by_day.values():
        rows.sort(key=lambda row: (row["at"], row["event"].pk))

    my_calendar = Calendar.objects.filter(kind=Calendar.Kind.USER, owner_user=request.user).first()
    step = timedelta(days=7 if view == "week" else 31)
    prev_date, next_date = anchor - step, anchor + step
    return render_page(request, "calendar/grid/page.html", {
        "view": view, "anchor": anchor, "days": [{"date": day, "rows": by_day[day]} for day in days],
        "today": timezone.localdate(), "my_calendar": my_calendar,
        "selected": anchor, "selected_rows": by_day.get(anchor, []),
        "prev_date": prev_date, "next_date": next_date,
        "unit_calendars": Calendar.objects.filter(kind="unit", owner_unit_id__in=(
            structure.unit_chain_ids(request.user) | structure.managed_units(request.user)))
            .select_related("owner_unit"),
        "company_calendar": Calendar.objects.filter(kind="company").first(),
        "nav_active": "calendar"})
