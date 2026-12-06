"""NFR-755: SQL-бюджет планировщика (этап 4)."""
from datetime import timedelta

import pytest

from tests import support

pytestmark = pytest.mark.django_db


def test_planner_query_budget():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    from apps.calendar.services import availability, events

    mos = ZoneInfo("Europe/Moscow")
    now = datetime(2026, 12, 1, 10, 0, tzinfo=mos)
    people = [support.make_employee() for _ in range(20)]
    for person in people:
        events.create_event(person, kind="user", title="Занято", start_at=now, end_at=now + timedelta(hours=1))
    with CaptureQueriesContext(connection) as queries:
        availability.busy(people[0], [person.pk for person in people], now, now + timedelta(days=1))
    assert len(queries) <= 8


def _capture_queries(fn):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    with CaptureQueriesContext(connection) as queries:
        fn()
    return len(queries)


def _grid_view(request_user):
    from unittest import mock

    from django.test import RequestFactory

    from apps.calendar.views import grid

    request = RequestFactory().get("/meetings/?view=month")
    request.user = request_user
    with mock.patch("apps.calendar.views.grid.render_page",
                    side_effect=lambda request, template, context, status=200: context):
        grid.index(request)


def _card_view(request_user, event):
    from unittest import mock

    from django.test import RequestFactory

    from apps.calendar.views import events

    request = RequestFactory().get(f"/meetings/events/{event.pk}/")
    request.user = request_user
    with mock.patch("apps.calendar.views.events.render_page",
                    side_effect=lambda request, template, context, status=200: context):
        events.event_card(request, event.pk)


def test_grid_and_card_budget_do_not_grow_with_data():
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    from apps.calendar.models import EventParticipant
    from apps.calendar.services import events

    user = support.make_employee()
    start = datetime(2026, 12, 1, 9, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    small = events.create_event(user, kind="user", title="Малая", start_at=start,
                                end_at=start + timedelta(hours=1))
    small_queries = _capture_queries(lambda: _grid_view(user))
    card_small = _capture_queries(lambda: _card_view(user, small))
    assert small_queries <= 12 and card_small <= 15
    for index in range(200):
        event = events.create_event(user, kind="user", title=f"Событие {index}",
                                    start_at=start + timedelta(minutes=index % 600),
                                    end_at=start + timedelta(minutes=index % 600 + 30))
        for _ in range(5):
            EventParticipant.objects.create(event=event, user=support.make_employee(), status="accepted")
    big_event = events.create_event(user, kind="user", title="Большая карточка", start_at=start,
                                    end_at=start + timedelta(hours=1))
    for _ in range(50):
        EventParticipant.objects.create(event=big_event, user=support.make_employee(), status="pending")
    big_queries = _capture_queries(lambda: _grid_view(user))
    card_big = _capture_queries(lambda: _card_view(user, big_event))
    assert big_queries <= 12 and card_big <= 15
    assert big_queries == small_queries and card_big == card_small


def _page_queries(client, url):
    from django.core.cache import cache
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    cache.clear()  # бюджет не должен зависеть от прогрева кэша соседними тестами
    with CaptureQueriesContext(connection) as queries:
        response = client.get(url)
    assert response.status_code == 200, (url, response.status_code)
    return len(queries)


def test_rendered_page_budget_includes_template_and_participants(client):
    """Разница с общей оболочкой: сетка ≤12, карточка ≤15, включая запросы шаблона и участников."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    from apps.calendar.models import EventParticipant
    from apps.calendar.services import events
    from tests import support

    user = support.make_employee()
    support.login(client, user)
    _page_queries(client, "/me/")
    baseline = _page_queries(client, "/me/")
    start = datetime(2026, 12, 1, 9, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    small = events.create_event(user, kind="user", title="Малая", start_at=start,
                                end_at=start + timedelta(hours=1))
    grid_small = _page_queries(client, "/meetings/?view=month&date=2026-12-01") - baseline
    card_small = _page_queries(client, f"/meetings/events/{small.pk}/") - baseline
    assert grid_small <= 12 and card_small <= 15, (grid_small, card_small)
    for index in range(120):
        moment = start + timedelta(minutes=index % 600)
        event = events.create_event(user, kind="user", title=f"Событие {index}", start_at=moment,
                                    end_at=moment + timedelta(minutes=30))
        for _ in range(3):
            EventParticipant.objects.create(event=event, user=support.make_employee(), status="accepted")
    big = events.create_event(user, kind="user", title="Большая", start_at=start,
                              end_at=start + timedelta(hours=1))
    for _ in range(40):
        EventParticipant.objects.create(event=big, user=support.make_employee(), status="pending")
    grid_big = _page_queries(client, "/meetings/?view=month&date=2026-12-01") - baseline
    card_big = _page_queries(client, f"/meetings/events/{big.pk}/") - baseline
    assert grid_big <= 12 and card_big <= 15, (grid_big, card_big)
    assert grid_big == grid_small and card_big == card_small, (grid_small, grid_big, card_small, card_big)
