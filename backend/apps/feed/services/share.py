"""«Поделиться записью ленты» с новыми получателями (SPEC-028, FR-1113…FR-1116).

Пересылка расширяет аудиторию исходной записи: добавляет строки `Recipient`
«Кому» и уведомляет только тех, кто не видел запись до неё. Копии записи,
смены автора и повторных уведомлений нет; текст в журнал не пишется.
"""
from django.apps import apps
from django.db import transaction

from apps.core.extensions import Draft
from apps.feed.models import Recipient
from apps.feed.services import recipients, visibility
from apps.feed.services.errors import FeedError
from apps.feed.services.posts import _notify_text, _recipient_targets


def share(post, actor, values) -> set[int]:
    """Добавить получателей; возвращает номера сотрудников, впервые увидевших запись."""
    values = [value for value in (values or ()) if value]
    if not values:
        raise FeedError("share_empty", "to")
    if post.to_all or "all" in values:
        raise FeedError("share_all", "to")
    if not visibility.can_see(getattr(actor, "pk", None), post.pk):
        raise FeedError("not_visible", "post")
    saved = _recipient_targets(post)
    saved_values = [f"u{unit_id}" for unit_id in saved.unit_ids] + [f"p{user_id}" for user_id in saved.user_ids]
    values = list(dict.fromkeys(values + saved_values))
    targets = recipients.parse(actor, values, saved=saved)
    new_units = set(targets.unit_ids) - set(saved.unit_ids)
    new_users = set(targets.user_ids) - set(saved.user_ids)
    if not new_units and not new_users:
        return set()
    before = visibility.audience(post)
    with transaction.atomic():
        rows = [Recipient(post=post, kind=Recipient.Kind.UNIT, unit_id=unit_id, via=Recipient.Via.TO,
                          published_at=post.published_at) for unit_id in sorted(new_units)]
        rows += [Recipient(post=post, kind=Recipient.Kind.USER, user_id=user_id, via=Recipient.Via.TO,
                           published_at=post.published_at) for user_id in sorted(new_users)]
        Recipient.objects.bulk_create(rows, ignore_conflicts=True)
        after = visibility.audience(post)
        new_people = after - before
        if new_people and apps.is_installed("apps.notify"):
            from apps.notify.services import dispatch
            from apps.feed.services import unread

            dispatch.create("feed.for_you", [
                Draft(user_id=user_id, text=_notify_text("feed.for_you", post),
                      url=f"/feed/{post.pk}/", object_ref=f"feed.post:{post.pk}")
                for user_id in sorted(new_people)
            ])
            transaction.on_commit(lambda: unread.invalidate_counts(new_people))
        from apps.core.services import audit

        audit.record("feed.shared", actor=actor, object_type="feed.post", object_id=post.pk,
                     after={"units": sorted(new_units), "users": sorted(new_users)})
    return new_people