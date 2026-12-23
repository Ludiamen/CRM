"""Письма гостю по публичной записи (PLAN-041, T-41009; CAP-108)."""
from django.template import Context, loader

from apps.core.extensions import MailRenderer, Rendered
from apps.core.services import crypto
from apps.calendar.models import PublicBooking

TEMPLATES = {
    "calendar.public_confirm": ("calendar/mail/public_confirm.txt", "Подтвердите запись"),
    "calendar.public_cancel": ("calendar/mail/public_cancel.txt", "Запись отменена"),
}


def _text(name: str, values: dict) -> str:
    return loader.get_template(name).template.render(Context(values, autoescape=False))


def render(message, context: dict) -> Rendered:
    booking = PublicBooking.objects.select_related("link", "link__owner").filter(
        pk=context.get("booking")).first()
    values = {"owner": "", "topic": "", "start": "", "confirm": "", "cancel": ""}
    if booking is not None:
        owner = booking.link.owner
        values.update(owner=owner.full_name, topic=booking.topic,
                      start=booking.start_at.strftime("%d.%m.%Y %H:%M"))
        from django.conf import settings

        base = settings.PORTAL_URL.rstrip("/")
        if booking.confirm_encrypted and booking.state == PublicBooking.State.PENDING:
            token = crypto.decrypt(booking.confirm_encrypted)
            values["confirm"] = f"{base}/meetings/public/confirm/#{token.decode() if isinstance(token, bytes) else token}"
        if booking.cancel_encrypted:
            token = crypto.decrypt(booking.cancel_encrypted)
            values["cancel"] = f"{base}/meetings/public/cancel/#{token.decode() if isinstance(token, bytes) else token}"
    template = TEMPLATES.get(message.template, TEMPLATES["calendar.public_confirm"])[0]
    return Rendered(body=_text(template, values), attachments=[])


def renderers() -> list[MailRenderer]:
    return [MailRenderer(prefix="calendar.", render=render)]
