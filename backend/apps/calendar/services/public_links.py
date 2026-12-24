"""Публичная ссылка на свободное время и запись гостя (PLAN-041, T-41008; CAP-108)."""
import re
import uuid
from bisect import bisect_right
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.extensions import Draft
from apps.core.services import audit, crypto

from ..models import Event, PublicBooking, PublicLink
from . import availability, events
from .errors import CalendarError

MOSCOW = ZoneInfo("Europe/Moscow")
MAX_DAYS = 30
HOLD_MINUTES = 30
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _allow(key: str, limit: int, seconds: int) -> bool:
    if cache.add(key, 1, timeout=seconds):
        return True
    try:
        count = cache.incr(key)
    except ValueError:
        return False
    return count <= limit


def _token_pair():
    token = crypto.new_link_code()
    return token, crypto.link_token_hash(token), crypto.encrypt(token)


def utcnow():
    return timezone.now()


def create_link(owner, *, days: int = MAX_DAYS, now=None) -> tuple[PublicLink, str]:
    now = now or timezone.now()
    try:
        days = int(days)
    except (TypeError, ValueError):
        raise CalendarError("bad_days", "Срок ссылки — от 1 до 30 дней.", "days") from None
    if not 1 <= days <= MAX_DAYS:
        raise CalendarError("bad_days", "Срок ссылки — от 1 до 30 дней.", "days")
    revoke_link(owner, now=now)
    token, token_hash, encrypted = _token_pair()
    link = PublicLink.objects.create(owner=owner, token_hash=token_hash, token_encrypted=encrypted,
                                     expires_at=now + timedelta(days=days), created_at=now)
    audit.record("calendar.public_link_created", actor=owner, object_type="calendar.public_link",
                 object_id=link.pk, after={"days": days})
    return link, token


def active_link(owner, now=None) -> PublicLink | None:
    now = now or timezone.now()
    return (PublicLink.objects.filter(owner=owner, revoked_at__isnull=True, expires_at__gt=now)
            .order_by("-created_at").first())


def revoke_link(owner, *, now=None) -> int:
    now = now or timezone.now()
    links = PublicLink.objects.filter(owner=owner, revoked_at__isnull=True)
    count = 0
    for link in links:
        link.revoked_at = now
        link.save(update_fields=["revoked_at"])
        for booking in PublicBooking.objects.filter(link=link, state=PublicBooking.State.PENDING):
            booking.state = PublicBooking.State.EXPIRED
            _clear_email(booking, now)
            booking.save(update_fields=["state", "email_encrypted"])
        audit.record("calendar.public_link_revoked", actor=owner, object_type="calendar.public_link",
                     object_id=link.pk)
        count += 1
    return count


def _live_link(token: str, now=None) -> PublicLink | None:
    if not token:
        return None
    now = now or timezone.now()
    link = PublicLink.objects.select_related("owner").filter(token_hash=crypto.link_token_hash(token)).first()
    if link is None or link.revoked_at is not None or link.expires_at <= now:
        return None
    return link


def open_link(token: str, ip: str, *, now=None) -> dict:
    if not _allow(f"calpub:open:{ip}", 30, 60):
        raise CalendarError("rate_limited", "Слишком много запросов, попробуйте позже.")
    link = _live_link(token, now)
    if link is None:
        raise CalendarError("link_invalid", "Ссылка недоступна.")
    return {"owner": link.owner.full_name, "slots": slots(link, now=now)}


def _held_bookings(link: PublicLink, now):
    return (PublicBooking.objects.filter(link=link, state__in=(PublicBooking.State.PENDING,
                                                               PublicBooking.State.CONFIRMED))
            .filter(Q(state=PublicBooking.State.CONFIRMED, event__isnull=True)
                    | Q(state=PublicBooking.State.CONFIRMED, event__state="active")
                    | Q(state=PublicBooking.State.CONFIRMED, event__isnull=True)
                    | Q(state=PublicBooking.State.PENDING, expires_at__gt=now)))


def slots(link: PublicLink, *, now=None, days: int = 14) -> list[dict]:
    now = now or timezone.now()
    day = now.astimezone(MOSCOW).date()
    end_day = day + timedelta(days=days)
    start_window = datetime.combine(day, time(0, 0), tzinfo=MOSCOW)
    end_window = datetime.combine(end_day, time(0, 0), tzinfo=MOSCOW)
    busy = list(availability.busy(link.owner, [link.owner.pk], start_window, end_window).get(link.owner.pk, []))
    for booking in _held_bookings(link, now):
        busy.append((booking.start_at, booking.end_at))
    busy = availability._merge(busy)
    starts = [begin for begin, _ in busy]
    result = []
    for offset in range(days):
        current = day + timedelta(days=offset)
        if current.weekday() >= 5:
            continue
        for minutes in range(9 * 60, 18 * 60, 30):
            start = datetime.combine(current, time(minutes // 60, minutes % 60), tzinfo=MOSCOW)
            if start <= now:
                continue
            end = start + timedelta(minutes=30)
            index = bisect_right(starts, start) - 1
            if index >= 0 and busy[index][1] > start:
                continue
            if index + 1 < len(busy) and busy[index + 1][0] < end:
                continue
            result.append({"start": start.isoformat(), "label": start.strftime("%d.%m %H:%M")})
    return result


def _available_start(link: PublicLink, moment: datetime, now) -> bool:
    """Проверка одного выбранного слота без построения всего списка (NFR-899)."""
    local = moment.astimezone(MOSCOW)
    day = now.astimezone(MOSCOW).date()
    if local.date() < day or local.date() >= day + timedelta(days=14) or local.weekday() >= 5:
        return False
    minutes = local.hour * 60 + local.minute
    if minutes < 9 * 60 or minutes >= 18 * 60 or local.minute % 30 or local.second or local.microsecond:
        return False
    if moment <= now:
        return False
    end = moment + timedelta(minutes=30)
    busy = availability.busy(link.owner, [link.owner.pk], moment, end).get(link.owner.pk, [])
    if any(begin < end and finish > moment for begin, finish in busy):
        return False
    return not _held_bookings(link, now).filter(start_at__lt=end, end_at__gt=moment).exists()


def _parse_start(value) -> datetime:
    try:
        moment = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        raise CalendarError("slot_invalid", "Выберите свободное время.", "start") from None
    if moment.tzinfo is None:
        raise CalendarError("slot_invalid", "Выберите свободное время.", "start")
    return moment


def _clean_guest(name, email, topic) -> tuple[str, str, str]:
    name = (name or "").strip()
    email = (email or "").strip().lower()
    topic = (topic or "").strip()
    if not 1 <= len(name) <= 150:
        raise CalendarError("name_invalid", "Укажите имя (до 150 знаков).", "name")
    if not EMAIL_RE.match(email) or len(email) > 254:
        raise CalendarError("email_invalid", "Укажите корректную почту.", "email")
    if not 1 <= len(topic) <= 500:
        raise CalendarError("topic_invalid", "Укажите тему (до 500 знаков).", "topic")
    return name, email, topic


def submit(token: str, *, start, name, email, topic, ip: str, now=None) -> PublicBooking:
    now = now or timezone.now()
    if not _allow(f"calpub:submit-ip:{ip}", 5, 3600):
        raise CalendarError("rate_limited", "Слишком много заявок, попробуйте позже.")
    link = _live_link(token, now)
    if link is None:
        raise CalendarError("link_invalid", "Ссылка недоступна.")
    name, email, topic = _clean_guest(name, email, topic)
    if not _allow(f"calpub:submit-email:{crypto.link_token_hash(email)[:16]}", 3, 86400):
        raise CalendarError("rate_limited", "Слишком много заявок, попробуйте позже.")
    moment = _parse_start(start)
    if not _available_start(link, moment, now):
        raise CalendarError("slot_taken", "Это время уже занято или недоступно.", "start")
    confirm = crypto.new_link_code()
    cancel = crypto.new_link_code()
    _purge(link, now)
    try:
        # Разные слоты не блокируют друг друга (NFR-899): от двойной брони одного
        # слота защищает частичный уникальный индекс calendar_booking_slot_uniq
        # (link, start_at) для pending/confirmed; гонка ловится как IntegrityError.
        with transaction.atomic():
            booking = PublicBooking.objects.create(
                link=link, start_at=moment, end_at=moment + timedelta(minutes=30), name=name,
                email_encrypted=crypto.encrypt(email), topic=topic, state=PublicBooking.State.PENDING,
                expires_at=now + timedelta(minutes=HOLD_MINUTES), created_at=now,
                confirm_hash=crypto.link_token_hash(confirm), cancel_hash=crypto.link_token_hash(cancel),
                confirm_encrypted=crypto.encrypt(confirm), cancel_encrypted=crypto.encrypt(cancel))
            audit.record("calendar.public_booking_created", object_type="calendar.booking", object_id=booking.pk,
                         after={"link": link.pk}, ip=ip)
    except IntegrityError:
        raise CalendarError("slot_taken", "Это время уже занято или недоступно.", "start") from None
    _send_guest(booking, "calendar.public_confirm", "Подтвердите запись")
    return booking


def _send_guest(booking: PublicBooking, template: str, subject: str) -> None:
    from apps.integrations.mail import services as mail_services

    if not booking.email_encrypted:
        return
    email = crypto.decrypt(booking.email_encrypted)
    email = email.decode() if isinstance(email, bytes) else email
    mail_services.send_rendered(template, email, subject=subject, cc=[], reply_to="", message_id="",
                                references="", auto_submitted="auto-generated",
                                related_ref=f"calendar.booking:{booking.pk}", attachments=[],
                                context={"booking": booking.pk})


def _anonymize_if_sent(booking: PublicBooking) -> None:
    from apps.integrations.mail import services as mail_services
    from apps.integrations.mail.models import MailMessage, MailStatus

    if not booking.pk:
        return
    ref = f"calendar.booking:{booking.pk}"
    if not MailMessage.objects.filter(related_ref=ref, status=MailStatus.QUEUED).exists():
        mail_services.anonymize_related(ref)


def _clear_email(booking: PublicBooking, now=None) -> None:
    """Очистить почту в заявке; адрес в ещё не отправленных письмах сохраняется до отправки."""
    if not booking.pk:
        return
    booking.email_encrypted = ""
    _anonymize_if_sent(booking)


def _purge(link: PublicLink | None, now=None) -> None:
    now = now or timezone.now()
    expired = PublicBooking.objects.filter(state=PublicBooking.State.PENDING, expires_at__lte=now)
    for booking in expired:
        booking.state = PublicBooking.State.EXPIRED
        _clear_email(booking, now)
        booking.save(update_fields=["state", "email_encrypted"])
    finished = PublicBooking.objects.filter(state=PublicBooking.State.CONFIRMED, event__end_at__lte=now,
                                            email_encrypted__gt="")
    for booking in finished:
        _clear_email(booking, now)
        booking.save(update_fields=["email_encrypted"])
    from apps.integrations.mail import services as mail_services
    from apps.integrations.mail.models import MailMessage, MailStatus

    terminal = (PublicBooking.objects
                .filter(Q(state__in=(PublicBooking.State.CANCELLED, PublicBooking.State.EXPIRED))
                        | Q(state=PublicBooking.State.CONFIRMED, event__end_at__lte=now)).exists())
    if not terminal:
        return
    queued = MailMessage.objects.filter(related_ref__startswith="calendar.booking:",
                                        status=MailStatus.QUEUED).values("related_ref")
    refs = list(MailMessage.objects.filter(related_ref__startswith="calendar.booking:",
                                           status__in=[s for s in MailStatus.values if s != MailStatus.QUEUED])
                .exclude(to=mail_services.ANONYMIZED).exclude(related_ref__in=queued)
                .order_by("related_ref").values_list("related_ref", flat=True).distinct()[:100])
    if not refs:
        return
    ids = {}
    for ref in refs:
        try:
            ids[ref] = int(ref.rsplit(":", 1)[1])
        except (ValueError, IndexError):
            ids[ref] = None
    known = dict(PublicBooking.objects.filter(pk__in=[pk for pk in ids.values() if pk])
                 .values_list("pk", "state"))
    finished_ids = set(PublicBooking.objects.filter(pk__in=known).filter(
        Q(state__in=(PublicBooking.State.CANCELLED, PublicBooking.State.EXPIRED))
        | Q(state=PublicBooking.State.CONFIRMED, event__end_at__lte=now)
    ).values_list("pk", flat=True))
    for ref, pk in ids.items():
        # почта ожидающей/активной брони не обезличивается до окончания или отмены (FR-1288/1290)
        if pk is None or pk not in known or pk in finished_ids:
            mail_services.anonymize_related(ref)


def confirm(token: str, *, now=None) -> PublicBooking:
    now = now or timezone.now()
    _purge(None, now)
    with transaction.atomic():
        booking = (PublicBooking.objects.select_for_update(of=("self",)).select_related("link", "link__owner")
                   .filter(confirm_hash=crypto.link_token_hash(token or "")).first())
        if booking is None or booking.state != PublicBooking.State.PENDING or booking.expires_at <= now:
            raise CalendarError("booking_invalid", "Ссылка подтверждения недействительна или истекла.")
        return _confirm_locked(booking, now)


def _confirm_locked(booking, now):
    link = booking.link
    if link.revoked_at is not None or link.expires_at <= now:
        raise CalendarError("booking_invalid", "Ссылка недоступна.")
    try:
        event = events.create_event(link.owner, kind="user", title=f"Запись: {booking.name}"[:300],
                                    description=booking.topic, start_at=booking.start_at,
                                    end_at=booking.end_at)
    except CalendarError as error:
        raise CalendarError("booking_failed", error.message) from None
    booking.state = PublicBooking.State.CONFIRMED
    booking.event = event
    booking.save(update_fields=["state", "event"])
    from apps.notify.services import dispatch

    dispatch.create("calendar.public_booking", [
        Draft(user_id=link.owner_id, text="Новая запись по публичной ссылке",
              url=f"/meetings/events/{event.pk}/", object_ref=f"calendar.event:{event.pk}")])
    return booking


def cancel(token: str, *, by_owner: bool = False, now=None) -> PublicBooking:
    now = now or timezone.now()
    _purge(None, now)
    with transaction.atomic():
        booking = (PublicBooking.objects.select_for_update(of=("self",)).select_related("link", "link__owner", "event")
                   .filter(cancel_hash=crypto.link_token_hash(token or "")).first())
        if booking is None or booking.state not in (PublicBooking.State.PENDING, PublicBooking.State.CONFIRMED):
            raise CalendarError("booking_invalid", "Ссылка отмены недействительна.")
        if booking.state == PublicBooking.State.CONFIRMED and booking.event_id:
            try:
                events.cancel_event(booking.link.owner, booking.event, reason="Отмена записи по ссылке")
            except CalendarError:
                pass
        _send_guest(booking, "calendar.public_cancel", "Запись отменена")
        booking.state = PublicBooking.State.CANCELLED
        _clear_email(booking, now)
        booking.save(update_fields=["state", "email_encrypted"])
    return booking


def owner_booking_cancel(owner, booking_id: int) -> PublicBooking:
    booking = PublicBooking.objects.select_related("link", "event").filter(pk=booking_id).first()
    if booking is None or booking.link.owner_id != owner.pk:
        raise CalendarError("forbidden", "Заявка не найдена.")
    token = crypto.decrypt(booking.cancel_encrypted)
    token = token.decode() if isinstance(token, bytes) else token
    return cancel(token, by_owner=True)
