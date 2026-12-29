"""Отправители писем: заявки сервис-деска и письма портала (уведомления) — разные адреса и подписи.

`SERVICEDESK_FROM` (`Имя <адрес>`) сохраняется в `MailMessage.from_email` в момент постановки письма по заявке;
письма портала берут `SMTP_FROM_NAME` (или имя из `SMTP_FROM`, иначе название портала) и адрес `SMTP_FROM`.
Адрес отправителя заявок считается «своим» при разборе входящих (`rejected_self`).
"""
import email
from email import policy
from email.header import decode_header, make_header
from email.utils import formataddr, parseaddr

import pytest

from tests import support
from tests import support_servicedesk as sd

pytestmark = pytest.mark.django_db


def _from(value: str) -> tuple[str, str]:
    """(имя, адрес) отправителя с раскодированной RFC 2047 подписью."""
    name, address = parseaddr(value)
    return str(make_header(decode_header(name))), address

MAILBOX = "tickets@corp.test"
SD_FROM_NAME = "Сервис-деск ОИТиС"
SD_FROM = f"{SD_FROM_NAME} <helpdesk@corp.test>"
PORTAL_FROM_NAME = "CRM ОИТиС"
PORTAL_FROM = "crm-noreply@corp.test"
DOMAIN = "corp.test"


def test_ticket_letter_sender_is_stored_and_used_at_send(settings, django_capture_on_commit_callbacks):
    """Письмо заявки уходит с `SERVICEDESK_FROM`; смена настройки после постановки уже поставленное письмо не меняет."""
    from apps.core.extensions import Rendered
    from apps.integrations.mail import tasks
    from apps.servicedesk.services import letters

    settings.SERVICEDESK_MAILBOX = MAILBOX
    settings.SERVICEDESK_FROM = SD_FROM
    settings.DEFAULT_FROM_EMAIL = PORTAL_FROM
    settings.SMTP_FROM_NAME = PORTAL_FROM_NAME
    queue = sd.make_queue()
    sd.configure_servicedesk(domains=[DOMAIN], default_queue=queue)
    requester = sd.make_requester(f"req@{DOMAIN}")
    ticket = sd.make_ticket(queue=queue, requester=requester)

    with django_capture_on_commit_callbacks(execute=True):
        letters.send(ticket, "ticket.confirmation")
    (message,) = sd.ticket_mails(ticket)
    assert _from(message.from_email) == (SD_FROM_NAME, "helpdesk@corp.test")
    assert message.reply_to == MAILBOX
    assert message.message_id.endswith("@corp.test>")

    settings.SERVICEDESK_FROM = f"Другой <other@{DOMAIN}>"
    built = tasks._app_email(message, Rendered(body="Текст письма", attachments=[]))
    assert _from(built.from_email) == (SD_FROM_NAME, "helpdesk@corp.test")
    assert _from(built.from_email)[1] != parseaddr(settings.DEFAULT_FROM_EMAIL)[1]


def test_portal_letter_sender_uses_smtp_from_name(settings):
    """Письмо портала (уведомление) уходит с именем `SMTP_FROM_NAME` и адресом `SMTP_FROM`."""
    from apps.core.extensions import Rendered
    from apps.integrations.mail import tasks

    settings.DEFAULT_FROM_EMAIL = PORTAL_FROM
    settings.SMTP_FROM_NAME = PORTAL_FROM_NAME
    message = support.model("mail.MailMessage").objects.create(
        to="user@corp.test", template="invitation", subject="Тема")
    built = tasks._app_email(message, Rendered(body="Текст письма", attachments=[]))
    assert _from(built.from_email) == (PORTAL_FROM_NAME, PORTAL_FROM)


def test_portal_letter_sender_falls_back_to_portal_name(settings):
    """Без `SMTP_FROM_NAME` подпись письма портала — название портала из настроек, как прежде."""
    from apps.integrations.mail import services
    from apps.core.services import portal_settings

    support.model("core.PortalSettings").objects.update(name="Портал ИТ-отдела")
    settings.DEFAULT_FROM_EMAIL = PORTAL_FROM
    settings.SMTP_FROM_NAME = ""
    assert _from(services.portal_sender()) == ("Портал ИТ-отдела", PORTAL_FROM)


def test_ticket_sender_falls_back_to_portal_sender(settings):
    """Без `SERVICEDESK_FROM` письмо заявки подписывается отправителем портала."""
    from apps.core.services import portal_settings
    from apps.servicedesk.services import letters

    settings.DEFAULT_FROM_EMAIL = PORTAL_FROM
    settings.SMTP_FROM_NAME = PORTAL_FROM_NAME
    settings.SERVICEDESK_FROM = ""
    assert letters.sender() == formataddr((PORTAL_FROM_NAME, PORTAL_FROM))
    settings.SMTP_FROM_NAME = ""
    assert _from(letters.sender()) == (portal_settings.get().name, PORTAL_FROM)


def test_letter_from_servicedesk_sender_is_rejected_as_self(settings, protected_root,
                                                           django_capture_on_commit_callbacks):
    """Письмо с адреса `SERVICEDESK_FROM` — «своё» (`rejected_self`), даже если он не совпадает с ящиком заявок."""
    from apps.servicedesk.services import intake

    settings.SERVICEDESK_MAILBOX = MAILBOX
    settings.SERVICEDESK_FROM = SD_FROM
    settings.DEFAULT_FROM_EMAIL = PORTAL_FROM
    queue = sd.make_queue()
    sd.configure_servicedesk(domains=[DOMAIN], default_queue=queue)
    raw = sd.build_mail(from_addr="helpdesk@corp.test", to=[MAILBOX], subject="Ответ службы", text="Текст письма")
    message = email.message_from_bytes(raw, policy=policy.default)
    inbound = sd.make_inbound(size=len(raw), from_email="helpdesk@corp.test", subject=str(message["Subject"]),
                              message_id=str(message["Message-ID"]))
    folder = protected_root / "inbound"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{inbound.pk}.eml").write_bytes(raw)
    with django_capture_on_commit_callbacks(execute=True):
        result = intake.process(inbound.pk)
    assert result == "rejected_self"
    assert support.model("servicedesk.Ticket").objects.count() == 0
