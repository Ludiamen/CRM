"""Виды уведомлений групп (срез 021; SPEC-021, FR-992)."""
from apps.core.extensions import NotificationKind

MODULE = "Группы"
INVITED = "groups.invited"
REQUESTED = "groups.requested"
DECIDED = "groups.decided"
REMOVED = "groups.removed"


def _available(user) -> bool:
    from apps.core.services import permissions

    return permissions.has_permission(user, "groups.use")


def notification_kinds() -> list:
    return [
        NotificationKind(code=INVITED, title="Приглашение в группу", module=MODULE, order=270,
                         external_text="Вас пригласили в группу", channels=("portal",), available=_available),
        NotificationKind(code=REQUESTED, title="Заявка на вступление", module=MODULE, order=271,
                         external_text="Новая заявка на вступление в группу", channels=("portal",),
                         available=_available),
        NotificationKind(code=DECIDED, title="Решение по заявке", module=MODULE, order=272,
                         external_text="Принято решение по заявке в группу", channels=("portal",),
                         available=_available),
        NotificationKind(code=REMOVED, title="Исключение из группы", module=MODULE, order=273,
                         external_text="Вас исключили из группы", channels=("portal",), available=_available),
    ]
