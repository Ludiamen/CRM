"""Мост доменных событий отчётов в уведомления (SPEC-026, FR-1068)."""
from django.utils import timezone


def _draft(user_id, text, url, object_ref):
    from apps.core.extensions import Draft

    return Draft(user_id=user_id, text=text, url=url, object_ref=object_ref)


def on_submitted(*, report_id, author_id=None, version=0, recipient_ids=(), **_):
    from apps.notify.services import dispatch

    drafts = [_draft(user_id, "Рабочий отчёт", f"/reports/{report_id}/",
                     f"org.report:{report_id}:submitted:{version}") for user_id in recipient_ids]
    dispatch.create_once("org.report_submitted", drafts)


def on_confirmed(*, report_id, author_id, version=0, rating=None, **_):
    from apps.notify.services import dispatch

    dispatch.create_once("org.report_confirmed", [_draft(
        author_id, "Рабочий отчёт подтверждён", f"/reports/{report_id}/",
        f"org.report:{report_id}:confirmed:{version}")])


def on_due(*, user_id, week_start, object_ref=None, **_):
    from apps.notify.services import dispatch

    dispatch.create_once("org.report_due", [_draft(
        user_id, "Нужно сдать рабочий отчёт", f"/reports/new/?week={week_start}",
        object_ref or f"org.report_due:{user_id}:{week_start}")])
