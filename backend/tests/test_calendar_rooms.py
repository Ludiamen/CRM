"""Переговорные: справочник, бронь, конфликт, архив (PLAN-041, T-41001; CAP-55)."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from apps.calendar.services import events, rooms
from apps.calendar.services.errors import CalendarError
from tests import support

pytestmark = pytest.mark.django_db

MSK = ZoneInfo("Europe/Moscow")


def _start(day=10, hour=10):
    return datetime(2027, 1, day, hour, 0, tzinfo=MSK)


def _room(admin, **fields):
    values = {"name": fields.pop("name", "Зал 1"), "capacity": fields.pop("capacity", 10)}
    values.update(fields)
    return rooms.create(admin, **values)


def test_admin_creates_room_and_others_cannot():
    admin = support.make_admin()
    employee = support.make_employee()
    room = _room(admin)
    assert room.name == "Зал 1"
    assert room.capacity == 10
    with pytest.raises(CalendarError) as error:
        rooms.create(employee, name="Чужая", capacity=5)
    assert error.value.code == "forbidden"
    assert rooms.can_manage(employee) is False


def test_event_booking_and_conflict():
    admin = support.make_admin()
    room = _room(admin)
    employee = support.make_employee()
    event = events.create_event(employee, kind="user", title="Встреча", start_at=_start(), end_at=_start(hour=11),
                                room=room)
    assert event.room_id == room.pk
    with pytest.raises(CalendarError) as error:
        events.create_event(employee, kind="user", title="Вторая", start_at=_start(hour=10),
                            end_at=_start(hour=11), room=room)
    assert error.value.code == "room_conflict"
    free = events.create_event(employee, kind="user", title="Позже", start_at=_start(hour=12),
                               end_at=_start(hour=13), room=room)
    assert free.room_id == room.pk


def test_recurrence_occurrence_conflicts_with_room():
    admin = support.make_admin()
    room = _room(admin)
    employee = support.make_employee()
    events.create_event(employee, kind="user", title="Серия", start_at=_start(day=10), end_at=_start(day=10, hour=11),
                        recurrence_rule="weekly", recurrence_until=datetime(2027, 2, 1).date(), room=room)
    with pytest.raises(CalendarError) as error:
        events.create_event(employee, kind="user", title="Пересечение", start_at=_start(day=17),
                            end_at=_start(day=17, hour=11), room=room)
    assert error.value.code == "room_conflict"


def test_cancel_and_room_change_free_the_room():
    admin = support.make_admin()
    first = _room(admin, name="Зал 1")
    second = _room(admin, name="Зал 2")
    employee = support.make_employee()
    event = events.create_event(employee, kind="user", title="Встреча", start_at=_start(), end_at=_start(hour=11),
                                room=first)
    events.cancel_event(employee, event)
    booked = events.create_event(employee, kind="user", title="Новая", start_at=_start(), end_at=_start(hour=11),
                                 room=first)
    assert booked.room_id == first.pk
    events.update_event(employee, booked, expected_revision=booked.revision, room=second)
    booked.refresh_from_db()
    assert booked.room_id == second.pk


def test_archived_room_cannot_be_booked_but_keeps_old_events():
    admin = support.make_admin()
    room = _room(admin)
    employee = support.make_employee()
    event = events.create_event(employee, kind="user", title="Встреча", start_at=_start(), end_at=_start(hour=11),
                                room=room)
    rooms.archive(admin, room)
    room.refresh_from_db()
    assert room.archived is True
    with pytest.raises(CalendarError) as error:
        events.create_event(employee, kind="user", title="Новая", start_at=_start(day=11), end_at=_start(day=11, hour=11),
                            room=room)
    assert error.value.code == "room_archived"
    event.refresh_from_db()
    assert event.room_id == room.pk


def test_room_schedule_hides_foreign_titles():
    admin = support.make_admin()
    room = _room(admin)
    events.create_event(admin, kind="user", title="Секретная встреча", start_at=_start(), end_at=_start(hour=11),
                        room=room)
    stranger = support.make_employee()
    rows = rooms.schedule(stranger, room, _start(), _start(hour=12))
    assert len(rows) == 1
    assert rows[0]["title"] == "Занято"
    own_rows = rooms.schedule(admin, room, _start(), _start(hour=12))
    assert own_rows[0]["title"] == "Секретная встреча"


def test_room_pages_and_capacity_warning():
    admin = support.make_admin()
    room = _room(admin, capacity=1)
    client = support.logged_in(admin)
    assert client.get("/meetings/rooms/").status_code == 200
    form = client.get("/meetings/rooms/new/")
    assert form.status_code == 200
    post = client.post("/meetings/rooms/new/", {"name": "Малая", "capacity": "2", "place": "2 этаж", "equipment": ""})
    assert post.status_code == 302
    employee = support.make_employee()
    assert support.logged_in(employee).get("/meetings/rooms/new/").status_code == 403
    assert support.logged_in(employee).get("/meetings/rooms/").status_code == 200
    # предупреждение вместимости в форме события
    data = {
        "kind": "user", "title": "Встреча", "description": "", "place": "", "date": "2027-01-10",
        "start_time": "10:00", "end_time": "11:00", "recurrence": "none", "recurrence_until": "",
        "room": str(room.pk), "participants": [str(employee.pk)],
    }
    response = support.logged_in(admin).post("/meetings/events/new/", data, follow=True)
    assert "вместимости" in response.content.decode()

def test_move_to_conflicting_time_is_rejected():
    admin = support.make_admin()
    room = _room(admin)
    employee = support.make_employee()
    first = events.create_event(employee, kind="user", title="Первая", start_at=_start(), end_at=_start(hour=11),
                                room=room)
    second = events.create_event(employee, kind="user", title="Вторая", start_at=_start(hour=12),
                                 end_at=_start(hour=13), room=room)
    with pytest.raises(CalendarError) as error:
        events.update_event(employee, second, expected_revision=second.revision, start_at=_start(hour=10),
                            end_at=_start(hour=11))
    assert error.value.code == "room_conflict"
    second.refresh_from_db()
    assert second.start_at.astimezone(MSK).hour == 12


def test_missing_room_and_field_limits():
    admin = support.make_admin()
    employee = support.make_employee()
    with pytest.raises(CalendarError) as error:
        events.create_event(employee, kind="user", title="Без комнаты", start_at=_start(),
                            end_at=_start(hour=11), room=999999)
    assert error.value.code == "room_missing"
    for fields, code in (
        ({"name": "", "capacity": 5}, "required"),
        ({"name": "Х", "capacity": 0}, "bad_capacity"),
        ({"name": "Х", "capacity": 1001}, "bad_capacity"),
        ({"name": "Х" * 151, "capacity": 5}, "too_long"),
        ({"name": "Х", "capacity": 5, "place": "п" * 256}, "too_long"),
        ({"name": "Х", "capacity": 5, "equipment": "о" * 1001}, "too_long"),
    ):
        with pytest.raises(CalendarError) as error:
            rooms.validate(**fields)
        assert error.value.code == code


def test_room_with_events_cannot_be_deleted_and_labels_exist():
    from django.db.models import ProtectedError

    from apps.calendar.audit_labels import audit_labels

    admin = support.make_admin()
    room = _room(admin)
    events.create_event(admin, kind="user", title="Встреча", start_at=_start(), end_at=_start(hour=11), room=room)
    with pytest.raises(ProtectedError):
        room.delete()
    labels = audit_labels()
    for code in ("calendar.room_created", "calendar.room_updated", "calendar.room_archived",
                 "calendar.room_unarchived"):
        assert code in labels["actions"]
    assert labels["object_types"]["calendar.room"] == "переговорная"


def test_room_booking_locks_the_room_row():
    """NFR-898: бронь блокирует строку комнаты (в проекте гонки без потоков)."""
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    admin = support.make_admin()
    room = _room(admin)
    with CaptureQueriesContext(connection) as captured:
        locked = rooms.assign(room.pk, start_at=_start(), end_at=_start(hour=11))
    assert locked.pk == room.pk
    assert any("FOR UPDATE" in query["sql"] for query in captured.captured_queries)
