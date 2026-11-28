"""NFR-755: контрактные тесты среза 016 (этап 4).

До реализации этапа помечены `xfail`: тест падает по причине отсутствия службы, а не синтаксиса.
После задачи этапа маркер снимается вместе с реализацией.
"""
import pytest

pytestmark = [pytest.mark.django_db, pytest.mark.xfail(reason="этап 4: реализация ещё не начата", strict=True)]


def test_planner_query_budget(django_assert_num_queries):
    from django.utils import timezone

    from apps.calendar.services import availability
    from tests import support

    actor = support.make_employee()
    people = [support.make_employee() for _ in range(20)]
    now = timezone.now().replace(minute=0, second=0, microsecond=0)
    Calendar, Event = support.model("calendar.Calendar"), support.model("calendar.Event")
    for person in people:
        calendar = Calendar.objects.create(kind="user", owner_user=person)
        Event.objects.create(calendar=calendar, title="Занято", start_at=now,
                             end_at=now + timezone.timedelta(hours=1), organizer=person)
        support.model("calendar.EventParticipant").objects.create(event=Event.objects.filter(
            organizer=person).latest("pk"), user=person, status="organizer")
    with django_assert_num_queries(8):
        availability.busy(actor, [person.pk for person in people], now,
                          now + timezone.timedelta(days=1))
