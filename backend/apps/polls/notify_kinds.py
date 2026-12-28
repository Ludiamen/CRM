"""Виды уведомлений опросов (SPEC-047 FR-1322)."""
from apps.core.extensions import NotificationKind


def notification_kinds() -> list[NotificationKind]:
    return [
        NotificationKind(
            code="polls.feedback_started", title="Новый опрос по предложениям", module="Опросы",
            default_channels=("portal",), order=84,
            external_text="Новый опрос по предложениям",
        ),
    ]
