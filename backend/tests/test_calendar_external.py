"""Внешние календари: ICS, SSRF, занятость (PLAN-041, T-41011; CAP-56)."""
from datetime import datetime, timedelta, timezone as dt_timezone
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone

from apps.calendar.services import events, external
from apps.calendar.services.errors import CalendarError
from tests import support

pytestmark = pytest.mark.django_db
MSK = ZoneInfo("Europe/Moscow")

ICS = """BEGIN:VCALENDAR
BEGIN:VEVENT
DTSTART:20270110T100000Z
DTEND:20270110T110000Z
SUMMARY:Private title
END:VEVENT
BEGIN:VEVENT
DTSTART:20270112T090000Z
DTEND:20270112T100000Z
RRULE:FREQ=WEEKLY;INTERVAL=1;COUNT=2
END:VEVENT
END:VCALENDAR
"""


def _owner():
    return support.make_employee()


def test_create_validates_https_ssrf_and_limits(monkeypatch):
    owner = _owner()
    with pytest.raises(CalendarError):
        external.create(owner, url="http://example.com/cal.ics")
    monkeypatch.setattr(external.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("127.0.0.1", 443))])
    with pytest.raises(CalendarError) as error:
        external.create(owner, url="https://internal.example/cal.ics")
    assert error.value.code == "bad_url"
    monkeypatch.setattr(external.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 443))])
    for index in range(5):
        external.create(owner, url=f"https://example.com/{index}.ics")
    with pytest.raises(CalendarError):
        external.create(owner, url="https://example.com/6.ics")


def test_parse_ics_simple_and_weekly_recurrence():
    now = datetime(2027, 1, 1, tzinfo=dt_timezone.utc)
    rows = external.parse_ics(ICS, now=now)
    assert len(rows) == 3
    assert rows[0][0].year == 2027
    with pytest.raises(CalendarError):
        external.parse_ics("<html>not ics</html>", now=now)


def test_sync_replaces_intervals_and_feeds_availability(monkeypatch):
    from apps.calendar.models import ExternalBusy
    from apps.calendar.services import availability, public_links

    owner = _owner()
    monkeypatch.setattr(external.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 443))])
    monkeypatch.setattr(external, "fetch_ics", lambda row: ICS)
    import secrets

    password = secrets.token_urlsafe(12)
    row = external.create(owner, url="https://example.com/cal.ics", username="u", password=password)
    assert external.sync(row) == 3
    assert ExternalBusy.objects.filter(calendar=row).count() == 3
    assert all(password not in r.url for r in external.ExternalCalendar.objects.all())
    assert password not in row.password_hash + row.password_encrypted
    start = datetime(2027, 1, 10, 10, tzinfo=dt_timezone.utc)
    busy = availability.busy(owner, [owner.pk], start, start + timedelta(hours=2))
    assert busy[owner.pk]
    link, _ = public_links.create_link(owner)
    slots = {s["start"] for s in public_links.slots(link, now=datetime(2027, 1, 9, tzinfo=MSK))}
    assert not any(s.startswith("2027-01-10T13:00") for s in slots)
    external.update(owner, row, enabled=False)
    assert ExternalBusy.objects.filter(calendar=row).count() == 0


def test_sync_error_keeps_old_intervals_and_records_error(monkeypatch):
    from apps.calendar.models import ExternalBusy

    owner = _owner()
    monkeypatch.setattr(external.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 443))])
    monkeypatch.setattr(external, "fetch_ics", lambda row: ICS)
    row = external.create(owner, url="https://example.com/cal.ics")
    external.sync(row)
    monkeypatch.setattr(external, "fetch_ics", lambda row: (_ for _ in ()).throw(CalendarError("not_ics", "bad")))
    assert external.sync(row) == 0
    row.refresh_from_db()
    assert row.last_error
    assert ExternalBusy.objects.filter(calendar=row).count() == 3


def test_unsupported_rrule_and_exdate_are_skipped():
    now = datetime(2027, 1, 1, tzinfo=dt_timezone.utc)
    text = """BEGIN:VCALENDAR
BEGIN:VEVENT
DTSTART:20270110T100000Z
DTEND:20270110T110000Z
RRULE:FREQ=WEEKLY;BYDAY=MO
END:VEVENT
BEGIN:VEVENT
DTSTART:20270111T100000Z
DTEND:20270111T110000Z
EXDATE:20270111T100000Z
END:VEVENT
BEGIN:VEVENT
DTSTART:20270112T100000Z
DTEND:20270112T110000Z
END:VEVENT
END:VCALENDAR
"""
    rows = external.parse_ics(text, now=now)
    assert len(rows) == 1
    assert rows[0][0].day == 12


def test_external_intervals_do_not_add_queries():
    """NFR-904: число SQL планировщика и публичных слотов не зависит от числа интервалов."""
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    from apps.calendar.models import ExternalBusy, ExternalCalendar
    from apps.calendar.services import availability, public_links

    owner = _owner()
    link, _ = public_links.create_link(owner)
    now = _monday(timezone.now())
    start = now.replace(hour=0, minute=0)
    end = start + timedelta(days=14)

    def measure():
        with CaptureQueriesContext(connection) as queries:
            availability.busy(owner, [owner.pk], start, end)
            public_links.slots(link, now=now)
        return len(queries)

    base = measure()
    calendar = ExternalCalendar.objects.create(owner=owner, url="https://example.invalid/load.ics",
                                               enabled=True)
    for index in range(40):
        begin = start + timedelta(days=1 + index % 10, hours=9 + index % 8)
        ExternalBusy.objects.create(calendar=calendar, start_at=begin, end_at=begin + timedelta(minutes=30))
    assert measure() == base


def test_dismissal_disables_external_and_revokes_public_link(monkeypatch):
    from apps.calendar.models import ExternalBusy, PublicLink
    from apps.calendar.services import public_links
    from apps.org.services import people

    admin = support.make_admin()
    owner = support.make_with_permissions("tasks.use")
    monkeypatch.setattr(external.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 443))])
    monkeypatch.setattr(external, "fetch_ics", lambda row: ICS)
    row = external.create(owner, url="https://example.com/cal.ics")
    external.sync(row)
    public_links.create_link(owner)
    external.on_user_dismissed(user_id=owner.pk)
    row.refresh_from_db()
    assert row.enabled is False
    assert ExternalBusy.objects.filter(calendar=row).count() == 0
    assert PublicLink.objects.filter(owner=owner, revoked_at__isnull=True).count() == 0
