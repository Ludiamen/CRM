"""Виды уведомлений отсутствий и отчётов (SPEC-025/026)."""
from datetime import date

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
    kinds = [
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
    kinds.extend(_report_kinds())
    return kinds


def _external_text_by_suffix(suffix):
    return {"requested": "Заявка на отсутствие", "created": "Заявка на отсутствие",
            "decided": "Решение по заявке", "changed": "Заявка изменена",
            "cancelled": "Заявка отменена"}.get(suffix, "Отсутствие")


# --- рабочие отчёты (SPEC-026, FR-1068) ------------------------------------------------------

REPORT_MODULE = "Рабочие отчёты"


def _report_parts(object_ref):
    parts = (object_ref or "").split(":")
    try:
        if parts[0] == "org.report" and len(parts) == 4 and parts[2] in ("submitted", "confirmed"):
            pk, version = int(parts[1]), int(parts[3])
            if pk <= 0 or version < 1:
                return None
            return ("report", pk, parts[2], version)
        if parts[0] == "org.report_due" and len(parts) == 3:
            user_id = int(parts[1])
            week = date.fromisoformat(parts[2])
            if user_id <= 0 or week.weekday() != 0:
                return None
            return ("due", user_id, week)
    except (ValueError, TypeError):
        return None
    return None


def _report_still_relevant(user_id, object_ref):
    from apps.core.models import User
    from apps.org.models import WorkReport, WorkReportRecipient
    from apps.org.services import reports

    parsed = _report_parts(object_ref)
    if parsed is None:
        return False
    user = User.objects.filter(pk=user_id).first()
    if user is None or getattr(user, "state", None) != "active":
        return False
    if parsed[0] == "due":
        _tag, ref_user_id, week = parsed
        if ref_user_id != user.pk:
            return False
        return reports.is_due(user, week)
    _tag, pk, suffix, version = parsed
    row = WorkReport.objects.filter(pk=pk).first()
    if row is None or row.text_cleared_at is not None or row.version != version:
        return False
    if suffix == "submitted":
        if row.author_id == user.pk:
            return True
        if WorkReportRecipient.objects.filter(report=row, user=user).exists():
            return True
        return reports.can_view(user, row)
    if suffix == "confirmed":
        return (row.author_id == user.pk and row.state == WorkReport.State.CONFIRMED
                and reports.can_view(user, row))
    return False


def _has_manage(user_id):
    from apps.core.models import User
    from apps.core.services import permissions

    user = User.objects.filter(pk=user_id).first()
    return user is not None and permissions.has_permission(user, "org.manage")


def _report_external_text(object_ref):
    if (object_ref or "").startswith("org.report_due:"):
        return "Нужно сдать рабочий отчёт"
    return "Рабочий отчёт подтверждён" if ":confirmed:" in (object_ref or "") else "Рабочий отчёт"


def _report_build(event_name, data):
    if event_name == "org.report_due":
        week = data.get("week_start")
        uid = data.get("user_id")
        return [Draft(user_id=uid, text="Нужно сдать рабочий отчёт",
                      url=f"/reports/new/?week={week}", object_ref=f"org.report_due:{uid}:{week}")]
    pk = data.get("report_id")
    version = data.get("version", 0)
    if event_name == "org.report_confirmed":
        return [Draft(user_id=data.get("author_id"), text="Рабочий отчёт подтверждён",
                      url=f"/reports/{pk}/", object_ref=f"org.report:{pk}:confirmed:{version}")]
    return [Draft(user_id=user_id, text="Рабочий отчёт", url=f"/reports/{pk}/",
                  object_ref=f"org.report:{pk}:submitted:{version}")
            for user_id in data.get("recipient_ids", [])]


def _report_kinds():
    return [
        NotificationKind(code="org.report_submitted", title="Рабочий отчёт сдан",
                         module=REPORT_MODULE, events=(), order=285,
                         still_relevant=_report_still_relevant, available=_available,
                         build=_report_build, once=True,
                         external_text="Рабочий отчёт", external_text_of=_report_external_text,
                         default_channels=("portal", "email")),
        NotificationKind(code="org.report_confirmed", title="Рабочий отчёт подтверждён",
                         module=REPORT_MODULE, events=(), order=286,
                         still_relevant=_report_still_relevant, available=_available,
                         build=_report_build, once=True,
                         external_text="Рабочий отчёт подтверждён", external_text_of=_report_external_text,
                         default_channels=("portal", "email")),
        NotificationKind(code="org.report_due", title="Нужно сдать рабочий отчёт",
                         module=REPORT_MODULE, events=(), order=287,
                         still_relevant=_report_still_relevant, available=_available,
                         build=_report_build, once=True,
                         external_text="Нужно сдать рабочий отчёт", external_text_of=_report_external_text,
                         default_channels=("portal",)),
    ]
