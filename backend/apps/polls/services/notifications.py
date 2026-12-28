"""Уведомления о старте опроса по предложениям (SPEC-047 FR-1323…1325, NFR-914…915)."""
from django.apps import apps

TEXT = "Новый опрос по предложениям"


def feedback_poll_started(poll, actor) -> list[int]:
    """Портальные уведомления авторам связанных обращений и держателям `feedback.manage` (кроме автора опроса)."""
    if not apps.is_installed("apps.notify"):
        return []
    from apps.core.extensions import Draft
    from apps.core.services import permissions
    from apps.notify.services import dispatch
    from apps.polls.models import PollOption

    authors = set(
        PollOption.objects.filter(question__poll_id=poll.pk, feedback_item__isnull=False)
        .values_list("feedback_item__author_id", flat=True)
    )
    if not authors:
        return []
    recipients = set(authors)
    recipients.update(user.pk for user in permissions.users_with("feedback.manage"))
    recipients.discard(actor.pk)
    drafts = [
        Draft(user_id=user_id, text=TEXT, url=f"/polls/{poll.pk}/", object_ref=f"polls.poll:{poll.pk}")
        for user_id in sorted(recipients)
    ]
    if not drafts:
        return []
    return dispatch.create("polls.feedback_started", drafts)
