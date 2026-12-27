"""Комментарии к обращениям обратной связи (SPEC-046)."""
from django.apps import apps
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from apps.core.services import audit
from apps.feedback.models import FeedbackComment
from apps.feedback.services.errors import FeedbackError

MAX_TEXT = 2000


def _clean_text(value) -> str:
    text = str(value or "").strip()
    if not text:
        raise FeedbackError("comment_empty", "text", "Напишите комментарий.")
    if len(text) > MAX_TEXT:
        raise FeedbackError("comment_too_long", "text", f"Предел: {MAX_TEXT} знаков.")
    return text


def _notify_comment(comment) -> None:
    if not apps.is_installed("apps.notify"):
        return
    from apps.core.extensions import Draft
    from apps.core.services import permissions
    from apps.notify.services import dispatch

    item = comment.item
    recipients = set()
    if item.author_id != comment.author_id:
        recipients.add(item.author_id)
    for user in permissions.users_with("feedback.manage"):
        if user.pk != comment.author_id:
            recipients.add(user.pk)
    drafts = [Draft(user_id=user_id, text="Новый комментарий к обращению",
                    url=f"/feedback/{item.pk}/", object_ref=f"feedback.item:{item.pk}")
              for user_id in sorted(recipients)]
    if drafts:
        dispatch.create("feedback.comment", drafts)


def add(user, item, text) -> FeedbackComment:
    body = _clean_text(text)
    with transaction.atomic():
        comment = FeedbackComment.objects.create(item=item, author=user, text=body, created_at=timezone.now())
        audit.record("feedback.comment_added", actor=user, object_type="feedback.comment",
                     object_id=comment.pk, after={"item": item.pk})
    _notify_comment(comment)
    return comment


def edit(user, comment, text) -> FeedbackComment:
    if comment.deleted_at is not None or comment.author_id != user.pk:
        raise PermissionDenied
    body = _clean_text(text)
    with transaction.atomic():
        comment.text = body
        comment.edited_at = timezone.now()
        comment.save(update_fields=["text", "edited_at"])
        audit.record("feedback.comment_edited", actor=user, object_type="feedback.comment",
                     object_id=comment.pk, after={"item": comment.item_id})
    return comment


def remove(user, comment) -> FeedbackComment:
    from apps.core.services import permissions

    if comment.deleted_at is not None:
        raise PermissionDenied
    if user.pk != comment.author_id and not permissions.has_permission(user, "feedback.manage"):
        raise PermissionDenied
    moderator = user.pk != comment.author_id
    with transaction.atomic():
        comment.deleted_at = timezone.now()
        comment.save(update_fields=["deleted_at"])
        audit.record("feedback.comment_deleted", actor=user, object_type="feedback.comment",
                     object_id=comment.pk, after={"item": comment.item_id, "by_moderator": moderator})
    return comment
