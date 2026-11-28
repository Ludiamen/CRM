"""Заполнение стенда среза 016 для NFR-754/755 (синтетические данные)."""
import random
from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo

from django.db import transaction

from apps.calendar.models import AgendaItem, Calendar, Event, EventParticipant, Meeting, ProtocolItem
from apps.core.models import User

MOSCOW = ZoneInfo("Europe/Moscow")
random.seed(16)

users = list(User.objects.filter(state="active").order_by("pk")[:2000])
print("active users:", len(users))

with transaction.atomic():
    existing = set(Calendar.objects.filter(kind="user", owner_user_id__in=[u.pk for u in users])
                   .values_list("owner_user_id", flat=True))
    calendars = [Calendar(kind="user", owner_user=user) for user in users if user.pk not in existing]
    Calendar.objects.bulk_create(calendars, batch_size=500)
    people_calendars = list(Calendar.objects.filter(kind="user", owner_user_id__in=[u.pk for u in users]))
    company, _ = Calendar.objects.get_or_create(kind="company", defaults={"title": "Календарь компании"})
    print("personal calendars:", len(people_calendars))

    base = datetime(2026, 12, 1, 9, 0, tzinfo=MOSCOW)
    events = []
    for index in range(50_000):
        if index < 30_000:
            calendar = people_calendars[index % len(people_calendars)]
        elif index < 45_000:
            calendar = company
        else:
            calendar = people_calendars[index % len(people_calendars)]
        start = base + timedelta(days=random.randint(0, 330), minutes=random.randint(0, 40) * 15)
        recurrence = "none"
        until = None
        if index % 10 == 0:
            recurrence = random.choice(("daily", "weekly", "monthly"))
            until = start.date() + timedelta(days=random.randint(30, 300))
        events.append(Event(
            calendar=calendar, title=f"Событие {index}", description="Синтетическая встреча",
            place="Кабинет", start_at=start, end_at=start + timedelta(hours=1),
            organizer=calendar.owner_user or users[index % len(users)],
            recurrence=recurrence, recurrence_until=until))
    Event.objects.bulk_create(events, batch_size=2000)
    print("events:", Event.objects.count())

    all_events = list(Event.objects.order_by("pk").values_list("id", "organizer_id"))
    rows = []
    for event_id, organizer_id in all_events:
        for _ in range(random.randint(2, 3)):
            user_id = random.choice(users).pk
            if user_id == organizer_id:
                continue
            rows.append(EventParticipant(event_id=event_id, user_id=user_id,
                                         status=random.choice(("pending", "accepted", "declined", "maybe"))))
    EventParticipant.objects.bulk_create(rows, batch_size=5000, ignore_conflicts=True)
    print("participants:", EventParticipant.objects.count())

    meeting_events = all_events[:10_000]
    meetings = [Meeting(event_id=event_id) for event_id, _ in meeting_events]
    Meeting.objects.bulk_create(meetings, batch_size=2000, ignore_conflicts=True)
    all_meetings = list(Meeting.objects.order_by("pk").values_list("id", flat=True))[:10_000]
    agenda = [AgendaItem(meeting_id=meeting_id, position=position, title=f"Вопрос {position}")
              for meeting_id in all_meetings for position in (1, 2)]
    protocol = [ProtocolItem(meeting_id=meeting_id, position=1, text="Решение") for meeting_id in all_meetings]
    AgendaItem.objects.bulk_create(agenda, batch_size=5000, ignore_conflicts=True)
    ProtocolItem.objects.bulk_create(protocol, batch_size=5000, ignore_conflicts=True)
    print("meetings:", Meeting.objects.count(), "agenda:", AgendaItem.objects.count())
