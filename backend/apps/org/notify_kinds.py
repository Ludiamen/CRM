"""Виды уведомлений отсутствий (SPEC-025, FR-1050, NFR-796)."""
from apps.core.extensions import NotificationKind


def _parts(object_ref):
    try:
        prefix, pk, version, suffix = object_ref.split(":")
        return int(pk), int(version), suffix
    except (ValueError, AttributeError):
        return None


def _still_relevant(user_id, object_ref):
    from apps.org.models import Absence

    parts = _parts(object_ref)
    if parts is None:
        return False
    pk, version, suffix = parts
    row = Absence.objects.filter(pk=pk).first()
    if row is None:
        return False
    if suffix == "cancelled" and user_id in (row.user_id, row.author_id, row.approver_id):
        return True
    if suffix != "cancelled" and row.version != version:
        return False
    from django.contrib.auth import get_user_model

    from apps.org.services import absence_visibility

    user = get_user_model().objects.filter(pk=user_id).first()
    return user is not None and pk in absence_visibility.visible_ids(user)


def _external_text(object_ref):
    suffix = (_parts(object_ref) or (None, None, ""))[2]
    return {"requested": "Заявка на отсутствие", "created": "Заявка на отсутствие",
            "decided": "Решение по заявке", "changed": "Заявка изменена",
            "cancelled": "Заявка отменена"}.get(suffix, "Отсутствие")


def _available(user):
    return getattr(user, "state", "") in ("active", "blocked")


def notification_kinds() -> list[NotificationKind]:
    return [
        NotificationKind(code="org.absence_requested", title="Заявка на отсутствие", module="Отсутствия",
                         events=(), order=280, still_relevant=_still_relevant, available=_available, external_text="Заявка на отсутствие",
                         external_text_of=_external_text, default_channels=("portal",)),
        NotificationKind(code="org.absence_created", title="Отсутствие создано", module="Отсутствия",
                         events=(), order=281, still_relevant=_still_relevant, available=_available, external_text="Заявка на отсутствие",
                         external_text_of=_external_text, default_channels=("portal",)),
        NotificationKind(code="org.absence_decided", title="Решение по отсутствию", module="Отсутствия",
                         events=(), order=282, still_relevant=_still_relevant, available=_available, external_text="Решение по заявке",
                         external_text_of=_external_text, default_channels=("portal",)),
        NotificationKind(code="org.absence_changed", title="Отсутствие изменено", module="Отсутствия",
                         events=(), order=283, still_relevant=_still_relevant, available=_available, external_text="Заявка изменена",
                         external_text_of=_external_text, default_channels=("portal",)),
        NotificationKind(code="org.absence_cancelled", title="Отсутствие отменено", module="Отсутствия",
                         events=(), order=284, still_relevant=_still_relevant, available=_available, external_text="Заявка отменена",
                         external_text_of=_external_text, default_channels=("portal",)),
    ]
