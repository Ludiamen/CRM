"""T-16001/T-16005: страница «Встречи», маршрут и меню (FR-897, FR-942)."""
import pytest
from django.urls import resolve

from tests import support

pytestmark = pytest.mark.django_db


def test_meetings_page_is_available(client):
    from tests import support

    user = support.make_employee()
    support.login(client, user)
    response = client.get("/meetings/")
    assert response.status_code == 200
    assert "Встречи" in response.content.decode()


def test_calendar_path_stays_with_working_calendar():
    assert resolve("/calendar/").view_name == "calendar"
    assert resolve("/meetings/").view_name == "calendar:index"


def test_month_grid_query_budget(client):
    """NFR-755: запросы самого календаря, без оболочки портала (меню, счётчики)."""
    from datetime import datetime, time
    from zoneinfo import ZoneInfo

    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    from apps.calendar.views import grid
    from tests import support

    user = support.make_employee()
    support.login(client, user)
    start = datetime(2026, 12, 1, 0, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    end = datetime(2027, 1, 1, 0, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    with CaptureQueriesContext(connection) as queries:
        list(grid._visible(user, start, end))
    assert len(queries) <= 12
    response = client.get("/meetings/?view=month")
    assert response.status_code == 200 and "Месяц" in response.content.decode()


def test_menu_has_vstrechi_and_keeps_working_calendar():
    from apps.calendar import menu as calendar_menu
    from apps.org import extensions as org_extensions

    our_items = calendar_menu.menu_items()
    assert [(item["title"], item["url"], item["order"]) for item in our_items] == [
        ("Встречи", "/meetings/", 3)]
    working = [item for item in org_extensions.menu_items() if item["title"] == "Календарь"]
    assert working and working[0]["url"] == "/calendar/"


def _client(user):
    from tests import support

    return support.logged_in(user)


def _form(**over):
    data = {"kind": "user", "title": "Встреча", "description": "", "place": "Кабинет",
            "date": "2026-12-01", "start_time": "10:00", "end_time": "11:00",
            "recurrence": "none", "recurrence_until": "", "participants": [], "units": []}
    data.update(over)
    return data


def test_event_is_created_from_form():
    from apps.calendar.models import Event

    user = support.make_employee()
    client = _client(user)
    response = client.post("/meetings/events/new/", _form())
    assert response.status_code == 302
    event = Event.objects.get(title="Встреча")
    assert response["Location"] == f"/meetings/events/{event.pk}/"
    assert event.organizer_id == user.pk


def test_stranger_cannot_open_event_card():
    from apps.calendar.services import events

    owner = support.make_employee()
    stranger = support.make_employee()
    start = __import__("datetime").datetime(2026, 12, 1, 10, 0,
                                            tzinfo=__import__("zoneinfo").ZoneInfo("Europe/Moscow"))
    event = events.create_event(owner, kind="user", title="Личное", start_at=start,
                                end_at=start.replace(hour=11))
    response = _client(stranger).get(f"/meetings/events/{event.pk}/")
    assert response.status_code == 403


def test_invitations_page_lists_pending_invitation():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from apps.calendar.models import EventParticipant
    from apps.calendar.services import events

    owner = support.make_employee()
    guest = support.make_employee()
    start = datetime(2026, 12, 1, 10, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    event = events.create_event(owner, kind="user", title="Приглашение", start_at=start,
                                end_at=start.replace(hour=11))
    EventParticipant.objects.create(event=event, user=guest, status="pending")
    response = _client(guest).get("/meetings/invitations/")
    assert response.status_code == 200 and "Приглашение" in response.content.decode()


def test_series_card_warns_about_whole_series():
    from datetime import date, datetime
    from zoneinfo import ZoneInfo

    from apps.calendar.services import events

    owner = support.make_employee()
    start = datetime(2026, 12, 1, 10, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    event = events.create_event(owner, kind="user", title="Серия", start_at=start,
                                end_at=start.replace(hour=11), recurrence_rule="weekly",
                                recurrence_until=date(2027, 1, 1))
    response = _client(owner).get(f"/meetings/events/{event.pk}/")
    assert "всем вхождениям" in response.content.decode()


def test_edit_with_old_revision_returns_409():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from apps.calendar.services import events

    owner = support.make_employee()
    start = datetime(2026, 12, 1, 10, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    event = events.create_event(owner, kind="user", title="Встреча", start_at=start,
                                end_at=start.replace(hour=11))
    client = _client(owner)
    data = _form(expected_revision=0, title="Другое")
    response = client.post(f"/meetings/events/{event.pk}/edit/", data)
    assert response.status_code == 409
    event.refresh_from_db()
    assert event.title == "Встреча"


def test_edit_saves_new_recurrence():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from apps.calendar.services import events

    owner = support.make_employee()
    start = datetime(2026, 12, 1, 10, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    event = events.create_event(owner, kind="user", title="Встреча", start_at=start,
                                end_at=start.replace(hour=11))
    client = _client(owner)
    data = _form(expected_revision=event.revision, recurrence="weekly", recurrence_until="2027-01-01")
    response = client.post(f"/meetings/events/{event.pk}/edit/", data)
    assert response.status_code == 302
    event.refresh_from_db()
    assert event.recurrence == "weekly" and event.revision == 2


def test_edit_without_revision_is_conflict():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from apps.calendar.services import events

    owner = support.make_employee()
    start = datetime(2026, 12, 1, 10, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    event = events.create_event(owner, kind="user", title="Встреча", start_at=start,
                                end_at=start.replace(hour=11))
    data = _form()
    data.pop("expected_revision", None)
    response = _client(owner).post(f"/meetings/events/{event.pk}/edit/", data)
    assert response.status_code == 409


def test_invited_participant_gets_403_for_edit():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from apps.calendar.models import EventParticipant
    from apps.calendar.services import events

    owner = support.make_employee()
    guest = support.make_employee()
    start = datetime(2026, 12, 1, 10, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    event = events.create_event(owner, kind="user", title="Встреча", start_at=start,
                                end_at=start.replace(hour=11))
    EventParticipant.objects.create(event=event, user=guest, status="pending")
    assert _client(guest).get(f"/meetings/events/{event.pk}/edit/").status_code == 403


def test_company_staff_without_right_gets_403():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from apps.calendar.services import events

    manager = support.make_with_permissions("meetings.manage")
    staff = support.make_employee()
    start = datetime(2026, 12, 1, 10, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    event = events.create_event(manager, kind="company", title="Общее", start_at=start,
                                end_at=start.replace(hour=11))
    assert _client(staff).get(f"/meetings/events/{event.pk}/edit/").status_code == 403


def test_invalid_time_shows_form_error_not_500():
    owner = support.make_employee()
    response = _client(owner).post("/meetings/events/new/", _form(start_time="11:00", end_time="10:00"))
    assert response.status_code == 200
    assert "не может переходить на следующий день" in response.content.decode()


def test_stale_edit_keeps_entered_data_and_current_revision():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from apps.calendar.services import events

    owner = support.make_employee()
    start = datetime(2026, 12, 1, 10, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    event = events.create_event(owner, kind="user", title="Старое", start_at=start,
                                end_at=start.replace(hour=11))
    response = _client(owner).post(f"/meetings/events/{event.pk}/edit/",
                                   _form(expected_revision=0, title="Введённое", place="Мой кабинет",
                                         date="2026-12-02", start_time="12:00", end_time="13:00"))
    body = response.content.decode()
    assert response.status_code == 409 and "Введённое" in body
    assert "Мой кабинет" in body and "2026-12-02" in body
    event.refresh_from_db()
    assert f'value="{event.revision}"' in body


def test_blocked_employee_cannot_create_event():
    import pytest

    from datetime import datetime
    from zoneinfo import ZoneInfo

    from apps.calendar.services import events
    from apps.calendar.services.errors import CalendarError
    from tests import factories

    user = factories.make_user(state="blocked")
    start = datetime(2026, 12, 1, 10, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    with pytest.raises(CalendarError):
        events.create_event(user, kind="user", title="Встреча", start_at=start,
                            end_at=start.replace(hour=11))


def test_cancel_requires_post_and_rights():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from apps.calendar.services import events

    owner = support.make_employee()
    stranger = support.make_employee()
    start = datetime(2026, 12, 1, 10, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    event = events.create_event(owner, kind="user", title="Встреча", start_at=start,
                                end_at=start.replace(hour=11))
    assert _client(owner).get(f"/meetings/events/{event.pk}/cancel/").status_code == 404
    assert _client(stranger).post(f"/meetings/events/{event.pk}/cancel/", {}).status_code == 403
    assert _client(owner).post(f"/meetings/events/{event.pk}/cancel/", {}).status_code == 302
    assert _client(owner).post(f"/meetings/events/{event.pk}/cancel/", {}).status_code == 409


def test_cancel_without_csrf_is_rejected():
    from django.test import Client

    from datetime import datetime
    from zoneinfo import ZoneInfo

    from apps.calendar.services import events

    owner = support.make_employee()
    start = datetime(2026, 12, 1, 10, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    event = events.create_event(owner, kind="user", title="Встреча", start_at=start,
                                end_at=start.replace(hour=11))
    client = Client(enforce_csrf_checks=True)
    client.force_login(owner)
    assert client.post(f"/meetings/events/{event.pk}/cancel/", {}).status_code == 403


def test_invalid_time_error_is_explicit():
    owner = support.make_employee()
    response = _client(owner).post("/meetings/events/new/", _form(start_time="11:00", end_time="10:00"))
    assert "не может переходить на следующий день" in response.content.decode()


def test_card_shows_participant_comment_and_invitations_organizer():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from apps.calendar.models import EventParticipant
    from apps.calendar.services import events

    owner = support.make_employee()
    guest = support.make_employee()
    start = datetime(2026, 12, 1, 10, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    event = events.create_event(owner, kind="user", title="Встреча", start_at=start,
                                end_at=start.replace(hour=11))
    EventParticipant.objects.create(event=event, user=guest, status="declined", comment="Не смогу")
    card = _client(owner).get(f"/meetings/events/{event.pk}/")
    assert "Не смогу" in card.content.decode()
    invitations = _client(guest).get("/meetings/invitations/")
    assert owner.full_name in invitations.content.decode() and "Встреча" in invitations.content.decode()


def test_form_warns_when_guest_is_busy():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from apps.calendar.services import events

    owner = support.make_employee()
    guest = support.make_employee()
    start = datetime(2026, 12, 1, 10, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    events.create_event(guest, kind="user", title="Занятость", start_at=start,
                        end_at=start.replace(hour=12))
    response = _client(owner).post("/meetings/events/new/",
                                   _form(participants=[guest.pk], start_time="11:00", end_time="12:00"),
                                   follow=True)
    assert "Не все приглашённые участники доступны" in response.content.decode()


def test_series_form_warns_about_later_occurrence():
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    from apps.calendar.services import events

    owner = support.make_employee()
    guest = support.make_employee()
    first = datetime(2026, 12, 1, 10, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    events.create_event(guest, kind="user", title="Занят позже", start_at=first + timedelta(days=7),
                        end_at=first + timedelta(days=7, hours=1))
    response = _client(owner).post("/meetings/events/new/",
                                   _form(participants=[guest.pk], recurrence="weekly",
                                         recurrence_until="2026-12-31"), follow=True)
    assert "Не все приглашённые участники доступны" in response.content.decode()


def test_max_series_form_does_not_error_after_save():
    from apps.calendar.models import Event

    owner = support.make_employee()
    response = _client(owner).post("/meetings/events/new/",
                                   _form(recurrence="daily", recurrence_until="2027-12-01"))
    assert response.status_code == 302
    assert Event.objects.filter(title="Встреча", recurrence="daily").count() == 1


def test_month_grid_shows_own_and_company_events():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from apps.calendar.services import events
    from tests import support

    owner = support.make_employee()
    manager = support.make_with_permissions("meetings.manage")
    start = datetime(2026, 12, 1, 10, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    events.create_event(owner, kind="user", title="Личная встреча", start_at=start,
                        end_at=start.replace(hour=11))
    events.create_event(manager, kind="company", title="Общее собрание", start_at=start,
                        end_at=start.replace(hour=11))
    page = _client(owner).get("/meetings/?view=month&date=2026-12-01")
    body = page.content.decode()
    assert page.status_code == 200 and "Личная встреча" in body and "Общее собрание" in body


def test_week_view_and_day_panel():
    from tests import support

    user = support.make_employee()
    page = _client(user).get("/meetings/?view=week&date=2026-12-01")
    assert page.status_code == 200
    assert "Месяц" in page.content.decode() and page.content.decode().count("meeting-day") >= 7


def test_grid_visibility_for_parent_manager_and_declined():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from apps.calendar.models import EventParticipant
    from apps.calendar.services import events
    from tests import support, support_org

    parent = support_org.make_unit("Родитель сетки")
    child = support_org.make_unit("Дочерний сетки", parent=parent)
    parent_head = support.make_employee()
    head = support.make_employee()
    declined = support.make_employee()
    support_org.make_member(parent_head, parent, mark="head")
    other = support_org.make_unit("Соседний сетки")
    support_org.make_member(head, child, mark="head")
    support_org.make_member(declined, other)
    start = datetime(2026, 12, 1, 10, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    event = events.create_event(head, kind="unit", unit=child, title="Событие дочернего", start_at=start,
                                end_at=start.replace(hour=11))
    EventParticipant.objects.create(event=event, user=declined, status="declined")
    assert "Событие дочернего" in support.logged_in(parent_head).get(
        "/meetings/?view=month&date=2026-12-01").content.decode()
    assert "Событие дочернего" not in support.logged_in(declined).get(
        "/meetings/?view=month&date=2026-12-01").content.decode()


def test_grid_get_does_not_create_personal_calendar():
    from apps.calendar.models import Calendar
    from tests import support

    user = support.make_employee()
    support.logged_in(user).get("/meetings/")
    assert not Calendar.objects.filter(kind="user", owner_user=user).exists()


def test_grid_view_query_budget():
    from datetime import datetime
    from unittest import mock
    from zoneinfo import ZoneInfo

    from django.db import connection
    from django.test import RequestFactory
    from django.test.utils import CaptureQueriesContext

    from apps.calendar.views import grid
    from tests import support

    user = support.make_employee()
    request = RequestFactory().get("/meetings/")
    request.user = user
    with mock.patch("apps.calendar.views.grid.render_page",
                    side_effect=lambda request, template, context, status=200: context):
        with CaptureQueriesContext(connection) as queries:
            grid.index(request)
    assert len(queries) <= 12


def test_declined_is_hidden_even_for_own_unit_and_company():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from apps.calendar.models import EventParticipant
    from apps.calendar.services import events
    from tests import support, support_org

    unit = support_org.make_unit("Свой узел")
    head = support.make_employee()
    member = support.make_employee()
    support_org.make_member(head, unit, mark="head")
    support_org.make_member(member, unit)
    start = datetime(2026, 12, 1, 10, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    event = events.create_event(head, kind="unit", unit=unit, title="Скрыть отклонившемуся",
                                start_at=start, end_at=start.replace(hour=11))
    EventParticipant.objects.create(event=event, user=member, status="declined")
    assert "Скрыть отклонившемуся" not in support.logged_in(member).get(
        "/meetings/?view=month&date=2026-12-01").content.decode()


def test_other_declined_does_not_hide_event_from_organizer_or_accepted():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from apps.calendar.models import EventParticipant
    from apps.calendar.services import events
    from tests import support

    owner = support.make_employee()
    accepted = support.make_employee()
    declined = support.make_employee()
    start = datetime(2026, 12, 1, 10, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    event = events.create_event(owner, kind="user", title="Видна всем кроме отказавшегося", start_at=start,
                                end_at=start.replace(hour=11))
    EventParticipant.objects.create(event=event, user=accepted, status="accepted")
    EventParticipant.objects.create(event=event, user=declined, status="declined")
    for person in (owner, accepted):
        assert "Видна всем кроме отказавшегося" in support.logged_in(person).get(
            "/meetings/?view=month&date=2026-12-01").content.decode()
    assert "Видна всем кроме отказавшегося" not in support.logged_in(declined).get(
        "/meetings/?view=month&date=2026-12-01").content.decode()


def test_day_panel_shows_selected_event_and_empty_state():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from apps.calendar.services import events
    from tests import support

    owner = support.make_employee()
    start = datetime(2026, 12, 2, 10, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    events.create_event(owner, kind="user", title="Панель дня", start_at=start,
                        end_at=start.replace(hour=11))
    client = support.logged_in(owner)
    page = client.get("/meetings/?view=month&date=2026-12-02")
    assert "Панель дня" in page.content.decode() and "data-selected-day" in page.content.decode()
    empty = client.get("/meetings/?view=month&date=2026-12-05")
    assert "Событий нет" in empty.content.decode()
