"""Виды уведомлений встреч (PLAN-016, T-16017; SPEC-016, FR-934…936)."""
from apps.core.extensions import NotificationKind

INVITATION = "calendar.invitation"
CHANGED = "calendar.changed"
CANCELLED = "calendar.cancelled"
PUBLIC_BOOKING = "calendar.public_booking"
MODULE = "Календарь"


def event_ref(event_id: int) -> str:
    return f"calendar.event:{event_id}"


def _event_id(object_ref: str):
    try:
        return int((object_ref or "").split(":")[-1])
    except ValueError:
        return None


def _participant_relevant(user_id: int, object_ref: str) -> bool:
    from apps.calendar.models import Event, EventParticipant
    from apps.core.models import User

    event_id = _event_id(object_ref)
    if event_id is None or not Event.objects.filter(pk=event_id).exists():
        return False
    user = User.objects.filter(pk=user_id).first()
    if user is None or user.state == "dismissed":
        return False
    return EventParticipant.objects.filter(event_id=event_id, user_id=user_id).exists()


def _active_relevant(user_id: int, object_ref: str) -> bool:
    from apps.calendar.models import Event

    event_id = _event_id(object_ref)
    return (event_id is not None and _participant_relevant(user_id, object_ref)
            and Event.objects.filter(pk=event_id, state="active").exists())


def _cancelled_relevant(user_id: int, object_ref: str) -> bool:
    # Событие уже отменено: проверяем существование и участие, а не активность.
    return _participant_relevant(user_id, object_ref)


def notification_kinds() -> list:
    return [
        NotificationKind(code=INVITATION, title="Приглашение на встречу", module=MODULE, order=260,
                         external_text="Вас пригласили на встречу", default_channels=("portal", "email"),
                         still_relevant=_active_relevant),
        NotificationKind(code=CHANGED, title="Встреча изменена", module=MODULE, order=261,
                         external_text="Встреча изменена", default_channels=("portal", "email"),
                         still_relevant=_active_relevant),
        NotificationKind(code=CANCELLED, title="Встреча отменена", module=MODULE, order=262,
                         external_text="Встреча отменена", default_channels=("portal", "email"),
                         still_relevant=_cancelled_relevant),
        NotificationKind(code=PUBLIC_BOOKING, title="Запись по публичной ссылке", module=MODULE, order=263,
                         external_text="Новая запись по публичной ссылке", default_channels=("portal", "email")),
    ]
