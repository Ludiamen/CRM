"""Рендерер письма-приглашения в коллабу (SPEC-033, T-33007, FR-1190, NFR-858).

Точка расширения `mail_renderers`: префикс `collab.`. Тело собирается в момент
отправки из строки `CollabInvite` по номеру из `related_ref`; код
расшифровывается только здесь и в очередь не попадает. Просроченное,
использованное или отозванное приглашение даёт нейтральный текст без ссылки.
"""
from django.template import Context, loader

from apps.core.extensions import MailRenderer, Rendered
from apps.core.services import crypto, portal_settings

from .models import CollabInvite
from .services import invites

TEMPLATE = "collab/mail/invitation.txt"


def _text(values: dict) -> str:
    template = loader.get_template(TEMPLATE)
    return template.template.render(Context(values, autoescape=False))


def render(message, context: dict) -> Rendered:
    """Письмо по живому приглашению; иначе — нейтральный отказ без кода."""
    invite = (CollabInvite.objects.select_related("collab", "user")
              .filter(pk=context.get("invite")).first())
    values = {"portal_name": portal_settings.get().name, "full_name": "", "collab_title": "",
              "link": "", "expires_at": None}
    if invite is not None:
        values.update(full_name=invite.user.full_name, collab_title=invite.collab.title)
        if invites.is_live(invite) and invite.code_encrypted:
            code = crypto.decrypt(invite.code_encrypted).decode()
            values.update(link=invites.url_for(code), expires_at=invite.expires_at)
    return Rendered(body=_text(values), attachments=[])


def renderers() -> list[MailRenderer]:
    """Точка `mail_renderers`: префикс писем коллаб."""
    return [MailRenderer(prefix="collab.", render=render)]