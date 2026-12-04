"""Виды уведомлений отсутствий (SPEC-025, FR-1050, NFR-796)."""
from django.contrib.auth import get_user_model

from apps.core.extensions import Draft, NotificationKind

EVENTS = {
    "requested": "org.absence_requested",
    "created": "org.absence_created",
    "decided": "org.absence_decided",
    "changed": "org.absence_changed",
    "cancelled": "org.absence_cancelled",
}


def _parts(object_ref):
    try:
        _prefix, pk, version, suffix = object_ref.split(":")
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
    if suffix == "cancelled":
        from apps.org.services import approvers

        user = get_user_model().objects.filter(pk=user_id).first()
        if user_id in (row.user_id, row.author_id, row.approver_id):
            return True
        if user is not None and any(person.pk == user_id for person in
                                    approvers.eligible_approvers(row.user, author=row.author)):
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


def _build(suffix):
    def build(event_name, data):
        pk = data.get("absence_id")
        ref = data.get("object_ref") or f"org.absence:{pk}:{data.get('version', 0)}:{suffix}"
        text = "Заявка на отсутствие" if suffix in ("requested", "created") else "Решение по заявке"
        return [Draft(user_id=user_id, text=text, url=f"/absences/{pk}/", object_ref=ref)
                for user_id in data.get("recipients", [])]
    return build


def notification_kinds() -> list[NotificationKind]:
    return [
        NotificationKind(code=f"org.absence_{suffix}", title=title, module="Отсутствия",
                         events=(event,), order=280 + index, still_relevant=_still_relevant,
                         available=_available, build=_build(suffix), once=True,
                         external_text=_external_text_by_suffix(suffix), external_text_of=_external_text, default_channels=("portal",))
        for index, (suffix, event, title) in enumerate((
            ("requested", EVENTS["requested"], "Заявка на отсутствие"),
            ("created", EVENTS["created"], "Отсутствие создано"),
            ("decided", EVENTS["decided"], "Решение по отсутствию"),
            ("changed", EVENTS["changed"], "Отсутствие изменено"),
            ("cancelled", EVENTS["cancelled"], "Отсутствие отменено"),
        ))
    ]


def _external_text_by_suffix(suffix):
    return {"requested": "Заявка на отсутствие", "created": "Заявка на отсутствие",
            "decided": "Решение по заявке", "changed": "Заявка изменена",
            "cancelled": "Заявка отменена"}.get(suffix, "Отсутствие")
