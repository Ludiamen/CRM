"""Виды уведомлений обратной связи (SPEC-045 FR-1310)."""
from apps.core.extensions import NotificationKind


def notification_kinds() -> list[NotificationKind]:
    return [
        NotificationKind(
            code="feedback.status", title="Статус обращения изменён", module="Обратная связь",
            default_channels=("portal",), order=78,
            external_text="Статус обращения изменён",
        ),
        NotificationKind(
            code="feedback.new", title="Новое обращение", module="Обратная связь",
            default_channels=("portal",), order=79,
            external_text="Новое обращение в обратной связи",
        ),
        NotificationKind(
            code="feedback.comment", title="Новый комментарий к обращению", module="Обратная связь",
            default_channels=("portal",), order=83,
            external_text="Новый комментарий к обращению",
        ),
    ]
