"""Автосообщения о приёме и увольнении (SPEC-026, FR-1073…FR-1077)."""
import logging

from django.apps import apps
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.core import events
from apps.core.services import audit, permissions
from apps.org.models import AnnouncementLog, AnnouncementSettings

logger = logging.getLogger(__name__)


def settings_row() -> AnnouncementSettings:
    return AnnouncementSettings.objects.get(pk=1)


def save_settings(actor, *, chat_on_hire: bool, feed_on_hire: bool, chat_on_dismiss: bool) -> AnnouncementSettings:
    with transaction.atomic():
        row = AnnouncementSettings.objects.select_for_update().get(pk=1)
        before = {"chat_on_hire": row.chat_on_hire, "feed_on_hire": row.feed_on_hire,
                  "chat_on_dismiss": row.chat_on_dismiss}
        row.chat_on_hire, row.feed_on_hire, row.chat_on_dismiss = bool(chat_on_hire), bool(feed_on_hire), bool(chat_on_dismiss)
        row.updated_by = actor
        row.updated_at = timezone.now()
        row.save(update_fields=["chat_on_hire", "feed_on_hire", "chat_on_dismiss", "updated_by", "updated_at"])
        after = {"chat_on_hire": row.chat_on_hire, "feed_on_hire": row.feed_on_hire,
                 "chat_on_dismiss": row.chat_on_dismiss}
        audit.record("announcements.settings_changed", actor=actor, object_type="announcement_settings",
                     object_id=row.pk, before=before, after=after)
    return row


def _message(user, event) -> str:
    return f"{user.full_name} " + ("принят(а) на работу" if event == "hire" else "уволен(а)")


def _skip_reason(channel, event) -> str | None:
    settings = settings_row()
    if event == "hire":
        enabled = settings.chat_on_hire if channel == "chat" else settings.feed_on_hire
    else:
        enabled = settings.chat_on_dismiss if channel == "chat" else False
    if not enabled:
        return "disabled"
    if channel == "chat":
        if not apps.is_installed("apps.messenger"):
            return "messenger_missing"
        from apps.messenger.services import chats, messenger_settings

        if not messenger_settings.get().general_chat_enabled or chats.general() is None:
            return "chat_disabled"
    elif not apps.is_installed("apps.feed"):
        return "feed_missing"
    return None


def _send(channel, user, event, actor):
    from django.contrib.auth import get_user_model

    text = _message(user, event)
    author = actor if actor is not None and getattr(actor, "state", None) in ("active", "blocked") else user
    if channel == "chat":
        from apps.messenger.services import chats, messages

        messages.send_system(chats.general(), text)
        return
    from apps.feed.services import posts

    posts.publish_service(author, text)


def _deliver(transition_id, channel, user, event, actor=None):
    with transaction.atomic():
        try:
            with transaction.atomic():
                AnnouncementLog.objects.get_or_create(
                    transition_id=transition_id, channel=channel,
                    defaults={"event": event, "user": user, "status": AnnouncementLog.Status.PENDING})
        except IntegrityError:
            pass
        log = AnnouncementLog.objects.select_for_update().get(transition_id=transition_id, channel=channel)
        if log.status in (AnnouncementLog.Status.POSTED, AnnouncementLog.Status.SKIPPED):
            return log
        reason = _skip_reason(channel, event)
        if reason is not None:
            log.status = AnnouncementLog.Status.SKIPPED
            log.save(update_fields=["status"])
            return log
        try:
            with transaction.atomic():
                _send(channel, user, event, actor)
                log.status = AnnouncementLog.Status.POSTED
                log.save(update_fields=["status"])
        except Exception:
            logger.exception("Автосообщение %s/%s для пользователя %s не отправлено",
                             transition_id, channel, user.pk)
            log.refresh_from_db()
            log.status = AnnouncementLog.Status.FAILED
            log.save(update_fields=["status"])
    return log


def on_activated(*, user_id, actor_id=None, transition_id=None, **_):
    from django.contrib.auth import get_user_model

    if transition_id is None:
        return
    user = get_user_model().objects.filter(pk=user_id).first()
    if user is None:
        return
    actor = get_user_model().objects.filter(pk=actor_id).first() if actor_id else None
    for channel in ("chat", "feed"):
        _deliver(transition_id, channel, user, "hire", actor)


def on_dismissed(*, user_id, actor_id=None, transition_id=None, **_):
    from django.contrib.auth import get_user_model

    if transition_id is None:
        return
    user = get_user_model().objects.filter(pk=user_id).first()
    if user is None:
        return
    actor = get_user_model().objects.filter(pk=actor_id).first() if actor_id else None
    _deliver(transition_id, "chat", user, "dismiss", actor)