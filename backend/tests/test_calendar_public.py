"""Публичная ссылка и запись гостя (PLAN-041, T-41006; CAP-108)."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.core.cache import cache
from django.utils import timezone

from apps.calendar.models import PublicBooking, PublicLink
from apps.calendar.services import events, public_links
from apps.calendar.services.errors import CalendarError
from tests import support

pytestmark = pytest.mark.django_db
MSK = ZoneInfo("Europe/Moscow")


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


def _owner():
    return support.make_employee(full_name="Владелец Календаря")


def _monday(now):
    day = now.astimezone(MSK).date()
    while day.weekday() != 0:
        day += timedelta(days=1)
    return datetime.combine(day + timedelta(days=7), datetime.min.time(), tzinfo=MSK).replace(hour=0)


def test_create_rotate_and_revoke_link_is_owner_only():
    owner = _owner()
    other = support.make_employee()
    link, token = public_links.create_link(owner, days=30)
    assert public_links.active_link(owner).pk == link.pk
    assert PublicLink.objects.get(pk=link.pk).token_hash != token
    _, second = public_links.create_link(owner, days=5)
    assert public_links.active_link(owner).token_hash != link.token_hash
    assert public_links.revoke_link(owner) == 1
    assert public_links.active_link(owner) is None
    with pytest.raises(CalendarError):
        public_links.create_link(owner, days=31)
    assert public_links.active_link(other) is None


def test_slots_are_working_hours_and_exclude_busy():
    owner = _owner()
    link, token = public_links.create_link(owner)
    now = _monday(timezone.now()) - timedelta(days=1)
    busy_start = now + timedelta(days=7, hours=10)
    events.create_event(owner, kind="user", title="Занято", start_at=busy_start,
                        end_at=busy_start + timedelta(hours=2))
    result = public_links.open_link(token, "198.51.100.1", now=now)
    starts = [row["start"] for row in result["slots"]]
    assert starts
    assert all("T09:00:00+03:00" in s for s in starts if "T09:00" in s)
    assert busy_start.isoformat() not in starts
    assert (busy_start + timedelta(minutes=30)).isoformat() not in starts


def test_submit_confirm_creates_event_and_notifies_owner():
    from apps.core.models import AuditEvent
    from apps.integrations.mail.models import MailMessage
    from apps.notify.models import Notification

    owner = _owner()
    link, token = public_links.create_link(owner)
    now = _monday(timezone.now())
    slot = public_links.open_link(token, "198.51.100.2", now=now)["slots"][0]["start"]
    booking = public_links.submit(token, start=slot, name="Гость", email="guest@example.invalid",
                                  topic="Обсудить проект", ip="198.51.100.2", now=now)
    assert booking.state == "pending"
    assert PublicBooking.objects.get(pk=booking.pk).email_encrypted
    assert MailMessage.objects.filter(to="guest@example.invalid").exists()
    assert not AuditEvent.objects.filter(action="calendar.event_created", object_id="0").exists()
    confirm = public_links.crypto.decrypt(booking.confirm_encrypted).decode()
    confirmed = public_links.confirm(confirm, now=now)
    assert confirmed.state == "confirmed"
    assert confirmed.event_id
    assert Notification.objects.filter(kind="calendar.public_booking").exists()
    assert "Обсудить проект" in confirmed.event.description
    assert confirmed.event.title.startswith("Запись:")


def test_owner_cancel_sends_guest_mail_and_clears_email():
    from apps.integrations.mail.models import MailMessage

    owner = _owner()
    link, token = public_links.create_link(owner)
    now = _monday(timezone.now())
    slot = public_links.open_link(token, "198.51.100.3", now=now)["slots"][0]["start"]
    booking = public_links.submit(token, start=slot, name="Гость", email="guest2@example.invalid",
                                  topic="Тема", ip="198.51.100.3", now=now)
    confirm = public_links.crypto.decrypt(booking.confirm_encrypted).decode()
    public_links.confirm(confirm, now=now)
    booking.refresh_from_db()
    public_links.owner_booking_cancel(owner, booking.pk)
    booking.refresh_from_db()
    assert booking.state == "cancelled"
    assert booking.email_encrypted == ""
    assert booking.event.state == "cancelled"
    mails = MailMessage.objects.filter(related_ref=f"calendar.booking:{booking.pk}")
    assert mails.count() == 2
    assert MailMessage.objects.filter(to="guest2@example.invalid").exists()
    mails.update(status="sent")
    public_links._purge(None, now=timezone.now())
    assert not MailMessage.objects.filter(to="guest2@example.invalid").exists()


def test_unconfirmed_booking_expires_and_frees_slot():
    owner = _owner()
    link, token = public_links.create_link(owner)
    now = _monday(timezone.now())
    slot = public_links.open_link(token, "198.51.100.4", now=now)["slots"][0]["start"]
    booking = public_links.submit(token, start=slot, name="Гость", email="guest3@example.invalid",
                                  topic="Тема", ip="198.51.100.4", now=now)
    later = now + timedelta(minutes=31)
    confirm = public_links.crypto.decrypt(booking.confirm_encrypted).decode()
    with pytest.raises(CalendarError):
        public_links.confirm(confirm, now=later)
    booking.refresh_from_db()
    assert booking.state == "expired"
    assert booking.email_encrypted == ""


def test_public_endpoints_headers_and_errors():
    owner = _owner()
    link, token = public_links.create_link(owner)
    client = support.make_client(ip="198.51.100.5")
    page = client.get("/meetings/public/")
    assert page.status_code == 200
    assert page["Cache-Control"] == "no-store"
    assert page["Referrer-Policy"] == "no-referrer"
    assert page["X-Robots-Tag"] == "noindex"
    bad = client.post("/meetings/public/open/", data="{}", content_type="application/json")
    assert bad.status_code == 400
    opened = client.post("/meetings/public/open/", data=public_links_json(token), content_type="application/json")
    assert opened.status_code == 200
    assert opened.json()["slots"]
    assert client.get("/meetings/public/confirm/").status_code == 200


def public_links_json(token):
    import json

    return json.dumps({"token": token})


def test_pending_booking_holds_slot_and_double_booking_rejected():
    owner = _owner()
    link, token = public_links.create_link(owner)
    now = _monday(timezone.now())
    slot = public_links.open_link(token, "198.51.100.6", now=now)["slots"][0]["start"]
    public_links.submit(token, start=slot, name="Первый", email="g1@example.invalid", topic="Тема",
                        ip="198.51.100.6", now=now)
    starts = [row["start"] for row in public_links.open_link(token, "198.51.100.6", now=now)["slots"]]
    assert slot not in starts
    with pytest.raises(CalendarError) as error:
        public_links.submit(token, start=slot, name="Второй", email="g2@example.invalid", topic="Тема",
                            ip="198.51.100.7", now=now)
    assert error.value.code == "slot_taken"


def test_validation_and_one_time_tokens():
    owner = _owner()
    link, token = public_links.create_link(owner)
    now = _monday(timezone.now())
    slot = public_links.open_link(token, "198.51.100.8", now=now)["slots"][0]["start"]
    for name, email, topic in (("", "a@b.ru", "т"), ("Имя", "bad", "т"), ("Имя", "a@b.ru", "")):
        with pytest.raises(CalendarError):
            public_links.submit(token, start=slot, name=name, email=email, topic=topic, ip="198.51.100.8", now=now)
    booking = public_links.submit(token, start=slot, name="Гость", email="valid@example.invalid", topic="Тема",
                                  ip="198.51.100.9", now=now)
    confirm = public_links.crypto.decrypt(booking.confirm_encrypted).decode()
    public_links.confirm(confirm, now=now)
    with pytest.raises(CalendarError):
        public_links.confirm(confirm, now=now)
    cancel = public_links.crypto.decrypt(booking.cancel_encrypted).decode()
    public_links.cancel(cancel, now=now)
    with pytest.raises(CalendarError):
        public_links.cancel(cancel, now=now)


def test_rate_limits_and_public_post_views():
    import json

    owner = _owner()
    link, token = public_links.create_link(owner)
    client = support.make_client(ip="198.51.100.10")
    payload = json.dumps({"token": token})
    for _ in range(30):
        assert public_links._allow("calpub:open:198.51.100.10", 30, 60) is True
    assert public_links._allow("calpub:open:198.51.100.10", 30, 60) is False
    # лимит отправок через сервис: 5 в час на IP, 3 в сутки на почту
    now = _monday(timezone.now())
    slots = public_links.open_link(token, "198.51.100.11", now=now)["slots"]
    for index in range(5):
        public_links.submit(token, start=slots[index * 2]["start"], name="Гость", email=f"r{index}@example.invalid",
                            topic="Тема", ip="198.51.100.11", now=now)
    with pytest.raises(CalendarError) as error:
        public_links.submit(token, start=slots[12]["start"], name="Гость", email="r9@example.invalid",
                            topic="Тема", ip="198.51.100.11", now=now)
    assert error.value.code == "rate_limited"
    booking = PublicBooking.objects.filter(state="pending").first()
    token_confirm = public_links.crypto.decrypt(booking.confirm_encrypted).decode()
    response = client.post("/meetings/public/confirm/check/", data=json.dumps({"token": token_confirm}),
                           content_type="application/json")
    assert response.status_code == 200 and response.json()["ok"] is True
    assert response["Cache-Control"] == "no-store"


def test_public_shell_pages_have_no_portal_context_queries(client):
    """NFR-899: оболочка публичной страницы и подтверждения не тянет контекст портала
    (допустимы только разовые запросы middleware: правила IP и выключенные модули)."""
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    with CaptureQueriesContext(connection) as queries:
        assert client.get("/meetings/public/").status_code == 200
        assert client.get("/meetings/public/confirm/").status_code == 200
        assert client.get("/meetings/public/cancel/").status_code == 200
    assert len(queries) <= 2, [q["sql"] for q in queries]


def test_double_booking_same_slot_is_rejected_by_unique_constraint(monkeypatch):
    """NFR-898/899: без блокировки строки ссылки гонку одного слота ловит уникальный индекс."""
    owner = _owner()
    link, token = public_links.create_link(owner)
    now = _monday(timezone.now())
    start = public_links.slots(link, now=now)[0]["start"]
    # обе заявки видят слот свободным (как при одновременной проверке до вставки)
    monkeypatch.setattr(public_links, "_available_start", lambda *args, **kwargs: True)
    first = public_links.submit(token, start=start, name="Гость", email="race1@example.invalid",
                                topic="Тема", ip="198.51.100.70", now=now)
    with pytest.raises(CalendarError) as error:
        public_links.submit(token, start=start, name="Гость", email="race2@example.invalid",
                            topic="Тема", ip="198.51.100.71", now=now)
    assert error.value.code == "slot_taken"
    assert PublicBooking.objects.filter(pk=first.pk, state="pending").count() == 1
    assert PublicBooking.objects.filter(link=link, start_at=first.start_at).count() == 1


def test_email_cleared_after_event_ends():
    from apps.integrations.mail.models import MailMessage

    owner = _owner()
    link, token = public_links.create_link(owner)
    now = _monday(timezone.now())
    slot = public_links.open_link(token, "198.51.100.12", now=now)["slots"][0]["start"]
    booking = public_links.submit(token, start=slot, name="Гость", email="end@example.invalid", topic="Тема",
                                  ip="198.51.100.12", now=now)
    confirm = public_links.crypto.decrypt(booking.confirm_encrypted).decode()
    public_links.confirm(confirm, now=now)
    booking.refresh_from_db()
    MailMessage.objects.filter(related_ref=f"calendar.booking:{booking.pk}").update(status="sent")
    public_links._purge(None, now=booking.event.end_at + timedelta(minutes=1))
    booking.refresh_from_db()
    assert booking.email_encrypted == ""
    assert not MailMessage.objects.filter(to="end@example.invalid").exists()


def test_audit_labels_cover_public_actions():
    from apps.calendar.audit_labels import audit_labels

    labels = audit_labels()
    for code in ("calendar.public_link_created", "calendar.public_link_revoked",
                 "calendar.public_booking_created"):
        assert code in labels["actions"]
    assert {"calendar.public_link", "calendar.booking"} <= set(labels["object_types"])


def test_anonymization_progresses_past_hundred_bookings():
    from apps.integrations.mail.models import MailMessage

    owner = _owner()
    link, _ = public_links.create_link(owner)
    now = _monday(timezone.now())
    for index in range(120):
        booking = PublicBooking.objects.create(
            link=link, start_at=now + timedelta(days=index + 1), end_at=now + timedelta(days=index + 1, minutes=30),
            name="Гость", topic="Тема", state="cancelled", confirm_hash=f"c{index}-{timezone.now().timestamp()}",
            cancel_hash=f"x{index}-{timezone.now().timestamp()}", expires_at=now)
        MailMessage.objects.create(to=f"old{index}@example.invalid", template="calendar.public_cancel",
                                   subject="Отмена", status="sent", related_ref=f"calendar.booking:{booking.pk}")
    for _ in range(2):
        public_links._purge(None, now=now + timedelta(days=1))
    assert not MailMessage.objects.filter(related_ref__startswith="calendar.booking:",
                                          to__startswith="old").exists()


def test_purge_keeps_mail_of_pending_booking_until_cancel():
    from apps.integrations.mail.models import MailMessage

    owner = _owner()
    link, token = public_links.create_link(owner)
    now = _monday(timezone.now())
    slot = public_links.open_link(token, "198.51.100.80", now=now)["slots"][0]["start"]
    booking = public_links.submit(token, start=slot, name="Гость", email="pending@example.invalid",
                                  topic="Тема", ip="198.51.100.80", now=now)
    ref = f"calendar.booking:{booking.pk}"
    MailMessage.objects.filter(related_ref=ref).update(status="sent")
    public_links._purge(None, now=now)
    assert MailMessage.objects.filter(related_ref=ref, to="pending@example.invalid").exists()
    public_links.cancel(public_links.crypto.decrypt(booking.cancel_encrypted).decode(), now=now)
    MailMessage.objects.filter(related_ref=ref).update(status="sent")
    public_links._purge(None, now=now)
    assert not MailMessage.objects.filter(related_ref=ref, to="pending@example.invalid").exists()


def test_batch_anonymization_keeps_refs_with_queued_mail():
    from apps.integrations.mail.models import MailMessage

    owner = _owner()
    link, _ = public_links.create_link(owner)
    now = _monday(timezone.now())

    def booking(tag):
        return PublicBooking.objects.create(
            link=link, start_at=now + timedelta(days=30 + len(tag)), end_at=now + timedelta(days=30, minutes=30),
            name="Гость", topic="Тема", state="cancelled", confirm_hash=f"c-{tag}-{timezone.now().timestamp()}",
            cancel_hash=f"x-{tag}-{timezone.now().timestamp()}", expires_at=now)

    mixed = booking("mixed")
    MailMessage.objects.create(to="sent@example.invalid", template="calendar.public_confirm", subject="s",
                               status="sent", related_ref=f"calendar.booking:{mixed.pk}")
    MailMessage.objects.create(to="queued@example.invalid", template="calendar.public_cancel", subject="s",
                               status="queued", related_ref=f"calendar.booking:{mixed.pk}")
    done = booking("done")
    MailMessage.objects.create(to="done@example.invalid", template="calendar.public_cancel", subject="s",
                               status="sent", related_ref=f"calendar.booking:{done.pk}")
    public_links._purge(None, now=now + timedelta(days=1))
    assert MailMessage.objects.filter(to="queued@example.invalid").exists()
    assert MailMessage.objects.filter(to="sent@example.invalid").exists()
    assert not MailMessage.objects.filter(to="done@example.invalid").exists()


def test_email_daily_limit_http_rate_limit_and_revoked_link():
    owner = _owner()
    link, token = public_links.create_link(owner)
    now = _monday(timezone.now())
    # 3 в сутки на одну почту (разные IP)
    for index in range(3):
        slot = public_links.open_link(token, f"198.51.100.{50 + index}", now=now)["slots"][0]["start"]
        public_links.submit(token, start=slot, name="Гость", email="limit@example.invalid", topic="Тема",
                            ip=f"198.51.100.{50 + index}", now=now)
    slots = public_links.open_link(token, "198.51.100.60", now=now)["slots"]
    with pytest.raises(CalendarError) as error:
        public_links.submit(token, start=slots[0]["start"], name="Гость", email="limit@example.invalid",
                            topic="Тема", ip="198.51.100.60", now=now)
    assert error.value.code == "rate_limited"
    # 30/мин на уровне HTTP открытия
    client = support.make_client(ip="198.51.100.61")
    import json
    for _ in range(30):
        assert client.post("/meetings/public/open/", data=json.dumps({"token": token}),
                           content_type="application/json").status_code == 200
    response = client.post("/meetings/public/open/", data=json.dumps({"token": token}),
                           content_type="application/json")
    assert response.status_code == 400 and response.json()["error"]
    # отозванная ссылка
    public_links.revoke_link(owner, now=now)
    with pytest.raises(CalendarError):
        public_links.open_link(token, "198.51.100.62", now=now)


def test_public_pages_use_external_scripts_under_csp(client):
    """Браузерная приёмка 041: inline-скрипты блокируются CSP `script-src 'self'`."""
    pages = (
        ("/meetings/public/", "/static/js/calendar-public.js"),
        ("/meetings/public/confirm/", "/static/js/calendar-public-confirm.js"),
        ("/meetings/public/cancel/", "/static/js/calendar-public-confirm.js"),
    )
    for url, script in pages:
        response = client.get(url)
        assert response.status_code == 200
        text = response.content.decode()
        assert script in text, url
        assert "<script>" not in text, url
        policy = response["Content-Security-Policy"]
        assert "script-src 'self'" in policy and "'unsafe-inline'" not in policy


def test_calendar_tail_templates_have_no_inline_scripts_or_styles():
    """Шаблоны среза 041: только внешние скрипты и классы вместо атрибута style."""
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "templates" / "calendar"
    for folder in ("rooms", "public", "external"):
        files = sorted((root / folder).glob("*.html"))
        assert files, folder
        for path in files:
            text = path.read_text(encoding="utf-8")
            assert "style=" not in text, path.name
            assert "<script>" not in text, path.name
            assert not re.search(r"\son[a-z]+=", text), path.name
