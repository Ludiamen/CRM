"""Виды уведомлений мессенджера (срез 008, T-8217; CONTRACT-008, 7.1–7.2; срез 030, SPEC-030).

PLAN-008 «Уведомления». Два вида после видов ленты: «Новое сообщение в чате» (order 80, склейка по чату) и
«Упомянул вас в чате» (order 81). Срез 030 добавляет «Напоминание о сообщении в чате» (order 82). Каналы по
умолчанию — портал и почта; внешний текст постоянный, без ФИО и названия чата (NFR-705). `still_relevant`
считается по данным: чат виден и есть непрочитанные (у напоминания — сообщение живо и чат виден).
"""
from apps.core.extensions import NotificationKind

MODULE = "Мессенджер"
MESSAGE_CODE = "messenger.message"
MENTION_CODE = "messenger.mention"
REMINDER_CODE = "messenger.reminder"


def notification_kinds() -> list:
    """Записи точки `notification_kinds`: три вида мессенджера (порядок 80–82)."""
    from apps.messenger.services import notify_rules, reminders

    return [
        NotificationKind(
            code=MESSAGE_CODE,
            title="Новое сообщение в чате",
            module=MODULE,
            order=80,
            default_channels=("portal", "email"),
            external_text="Новое сообщение в чате",
            still_relevant=notify_rules.still_relevant,
            coalesce=True,
            coalesce_text=notify_rules.message_coalesce_text,
        ),
        NotificationKind(
            code=MENTION_CODE,
            title="Упомянул вас в чате",
            module=MODULE,
            order=81,
            default_channels=("portal", "email"),
            external_text="Вас упомянули в чате",
            still_relevant=notify_rules.still_relevant,
        ),
        NotificationKind(
            code=REMINDER_CODE,
            title="Напоминание о сообщении в чате",
            module=MODULE,
            order=82,
            default_channels=("portal", "email"),
            external_text="Напоминание о сообщении в чате",
            still_relevant=reminders.still_relevant,
        ),
    ]