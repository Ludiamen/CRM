"""Внешние календари: ICS/CalDAV-ссылка, только импорт занятости (PLAN-041, T-41013; CAP-56)."""
import ipaddress
import re
import socket
import ssl
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone as dt_timezone
from zoneinfo import ZoneInfo

from django.utils import timezone

from apps.core.services import audit, crypto

from ..models import ExternalBusy, ExternalCalendar
from .errors import CalendarError

MOSCOW = ZoneInfo("Europe/Moscow")
MAX_SIZE = 2 * 1024 * 1024
TIMEOUT = 10
MAX_CALENDARS = 5


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, "Редиректы запрещены", headers, fp)


def _clean_url(url: str) -> str:
    url = (url or "").strip()
    if not url.lower().startswith("https://"):
        raise CalendarError("bad_url", "Нужна HTTPS-ссылка календаря.", "url")
    from urllib.parse import urlparse

    host = urlparse(url).hostname
    if not host:
        raise CalendarError("bad_url", "Нужна HTTPS-ссылка календаря.", "url")
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError:
        raise CalendarError("bad_url", "Адрес недоступен.", "url") from None
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if (address.is_private or address.is_loopback or address.is_link_local or address.is_reserved
                or address.is_multicast or not address.is_global):
            raise CalendarError("bad_url", "Приватные адреса запрещены.", "url")
    return url


def _require(actor):
    if getattr(actor, "state", "") != "active":
        raise CalendarError("forbidden", "Нет доступа.")


def create(actor, *, url, username="", password="") -> ExternalCalendar:
    _require(actor)
    if ExternalCalendar.objects.filter(owner=actor).count() >= MAX_CALENDARS:
        raise CalendarError("limit", "Не больше 5 внешних календарей.", "url")
    clean = _clean_url(url)
    now = timezone.now()
    password = password or ""
    row = ExternalCalendar.objects.create(
        owner=actor, url=clean, username=(username or "").strip()[:150],
        password_hash=crypto.link_token_hash(password) if password else "",
        password_encrypted=crypto.encrypt(password) if password else "",
        created_at=now, updated_at=now)
    audit.record("calendar.external_created", actor=actor, object_type="calendar.external", object_id=row.pk,
                 after={"enabled": row.enabled})
    return row


def update(actor, row: ExternalCalendar, *, url=None, username=None, password=None, enabled=None) -> ExternalCalendar:
    _require(actor)
    if row.owner_id != actor.pk:
        raise CalendarError("forbidden", "Чужой календарь.")
    if url is not None:
        row.url = _clean_url(url)
    if username is not None:
        row.username = (username or "").strip()[:150]
    if password:
        row.password_hash = crypto.link_token_hash(password)
        row.password_encrypted = crypto.encrypt(password)
    if enabled is not None:
        row.enabled = bool(enabled)
        if not row.enabled:
            row.intervals.all().delete()
    row.updated_at = timezone.now()
    row.save()
    audit.record("calendar.external_updated", actor=actor, object_type="calendar.external", object_id=row.pk,
                 after={"enabled": row.enabled})
    return row


def delete(actor, row: ExternalCalendar) -> None:
    _require(actor)
    if row.owner_id != actor.pk:
        raise CalendarError("forbidden", "Чужой календарь.")
    pk = row.pk
    row.delete()
    audit.record("calendar.external_deleted", actor=actor, object_type="calendar.external", object_id=pk)


def _password(row) -> str:
    if not row.password_encrypted:
        return ""
    value = crypto.decrypt(row.password_encrypted)
    return value.decode() if isinstance(value, bytes) else value


def fetch_ics(row: ExternalCalendar) -> str:
    url = _clean_url(row.url)
    import base64

    request = urllib.request.Request(url, method="GET")
    if row.username:
        token = base64.b64encode(f"{row.username}:{_password(row)}".encode()).decode()
        request.add_header("Authorization", f"Basic {token}")
    opener = urllib.request.build_opener(_NoRedirect())
    context = ssl.create_default_context()
    with opener.open(request, timeout=TIMEOUT) as response:
        data = response.read(MAX_SIZE + 1)
    if len(data) > MAX_SIZE:
        raise CalendarError("too_big", "Файл календаря больше 2 МБ.")
    return data.decode("utf-8", errors="replace")


def _parse_dt(value: str, all_day=False):
    value = value.strip()
    for fmt in ("%Y%m%dT%H%M%SZ", "%Y%m%dT%H%M%S", "%Y%m%d"):
        try:
            moment = datetime.strptime(value, fmt)
        except ValueError:
            continue
        if fmt.endswith("Z"):
            return moment.replace(tzinfo=dt_timezone.utc)
        if fmt == "%Y%m%dT%H%M%S":
            return moment.replace(tzinfo=MOSCOW)
        if fmt == "%Y%m%d":
            return moment.replace(tzinfo=MOSCOW)
    raise ValueError(value)


def parse_ics(text: str, now=None) -> list[tuple[datetime, datetime]]:
    if "BEGIN:VCALENDAR" not in text.upper():
        raise CalendarError("not_ics", "Ответ не является ICS-календарём.")
    now = now or timezone.now()
    window_start = now
    window_end = now + timedelta(days=31)
    lines = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw.startswith((" ", "\t")) and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    intervals = []
    events = []
    current = None
    exdates = {line.split(":", 1)[1].strip() for line in lines
               if line.upper().startswith("EXDATE") and ":" in line}
    for line in lines:
        if line.upper() == "BEGIN:VEVENT":
            current = {}
        elif line.upper() == "END:VEVENT":
            if current is not None:
                events.append(current)
            current = None
        elif current is not None and ":" in line:
            key, value = line.split(":", 1)
            key = key.split(";", 1)[0].upper()
            current[key] = value
    for event in events:
        props = {k.split(";", 1)[0].upper(): v for k, v in event.items()}
        try:
            start = _parse_dt(props.get("DTSTART", ""))
            end = _parse_dt(props.get("DTEND", "")) if props.get("DTEND") else start + timedelta(hours=1)
        except ValueError:
            continue
        if props.get("EXDATE") or exdates:
            continue
        rule = props.get("RRULE", "")
        parts = dict(item.split("=", 1) for item in rule.split(";") if "=" in item)
        freq = parts.get("FREQ", "").upper()
        supported = {"FREQ", "INTERVAL", "COUNT", "UNTIL", "WKST"}
        if rule and (freq not in ("DAILY", "WEEKLY", "MONTHLY") or set(parts) - supported):
            continue
        if freq == "MONTHLY" and start.day > 28:
            continue
        if not rule:
            occurrences = [start] if start < window_end and end > window_start else []
        else:
            try:
                interval = max(1, int(parts.get("INTERVAL", "1")))
            except ValueError:
                interval = 1
            count = int(parts["COUNT"]) if parts.get("COUNT", "").isdigit() else None
            until = None
            if parts.get("UNTIL"):
                try:
                    until = _parse_dt(parts["UNTIL"])
                except ValueError:
                    until = None
            occurrences = []
            moment = start
            produced = 0
            while moment < window_end and produced < (count or 1000):
                if until is not None and moment > until:
                    break
                if moment + (end - start) > window_start:
                    occurrences.append(moment)
                produced += 1
                if freq == "DAILY":
                    moment = moment + timedelta(days=interval)
                elif freq == "WEEKLY":
                    moment = moment + timedelta(weeks=interval)
                else:
                    month = moment.month - 1 + interval
                    year = moment.year + month // 12
                    month = month % 12 + 1
                    moment = moment.replace(year=year, month=month)
        length = end - start
        for moment in occurrences:
            begin = max(moment, window_start)
            finish = min(moment + length, window_end)
            if begin < finish:
                intervals.append((begin, finish))
    return intervals


def sync(row: ExternalCalendar, now=None) -> int:
    now = now or timezone.now()
    try:
        intervals = parse_ics(fetch_ics(row), now=now)
    except (CalendarError, urllib.error.URLError, OSError, ValueError) as error:
        message = getattr(error, "message", "") or getattr(error, "reason", "") or "ошибка синхронизации"
        row.last_error = str(message)[:300]
        row.last_sync_at = now
        row.save(update_fields=["last_error", "last_sync_at", "updated_at"])
        return 0
    from django.db import transaction

    with transaction.atomic():
        row.intervals.all().delete()
        ExternalBusy.objects.bulk_create([ExternalBusy(calendar=row, start_at=a, end_at=b) for a, b in intervals])
        row.last_error = ""
        row.last_sync_at = now
        row.updated_at = now
        row.save(update_fields=["last_error", "last_sync_at", "updated_at"])
    return len(intervals)


def on_user_dismissed(user_id=None, **kwargs) -> int:
    """Отключить внешние календари и отозвать публичные ссылки уволенного."""
    if not user_id:
        return 0
    from apps.core.models import User

    from . import public_links

    count = 0
    for row in ExternalCalendar.objects.filter(owner_id=user_id, enabled=True):
        row.enabled = False
        row.updated_at = timezone.now()
        row.save(update_fields=["enabled", "updated_at"])
        row.intervals.all().delete()
        count += 1
    owner = User.objects.filter(pk=user_id).first()
    if owner is not None:
        public_links.revoke_link(owner)
    return count
