"""Срез 026, этап 6: автосообщения о приёме и увольнении (SPEC-026, FR-1072…FR-1077)."""
import uuid
from datetime import datetime

import pytest
from django.utils import timezone

from apps.core import events
from apps.org.models import AnnouncementLog, AnnouncementSettings
from apps.announcements import services as announcements
from apps.org.services import people
from tests import support

pytestmark = pytest.mark.django_db

MOSCOW = timezone.get_default_timezone()


def _general_chat():
    from apps.messenger.models import Chat

    chat = Chat.objects.filter(kind=Chat.Kind.GENERAL).first()
    if chat is None:
        chat = Chat.objects.create(kind=Chat.Kind.GENERAL, title="Общий чат", created_at=timezone.now())
    return chat


def _publish(event, user, actor=None, transition=None):
    events.publish(event, user_id=user.pk, actor_id=(actor or user).pk,
                   transition_id=str(transition or uuid.uuid4()))


def test_activation_event_announces_chat_and_feed(django_capture_on_commit_callbacks):
    from apps.feed.models import Post
    from apps.messenger.models import Message

    _general_chat()
    user = support.make_employee(full_name="Новый Сотрудник")
    transition = uuid.uuid4()
    with django_capture_on_commit_callbacks(execute=True):
        _publish("core.user_activated", user, transition=transition)
    assert Message.objects.filter(text__contains="Новый Сотрудник", is_system=True).exists()
    post = Post.objects.get(service=True)
    assert "Новый Сотрудник" in post.text and post.to_all is True
    assert AnnouncementLog.objects.filter(transition_id=transition, status="posted").count() == 2


def test_dismissal_announces_chat_only(django_capture_on_commit_callbacks):
    from apps.feed.models import Post
    from apps.messenger.models import Message

    _general_chat()
    admin = support.make_admin()
    user = support.make_employee(full_name="Уволенный Сотрудник")
    transition = uuid.uuid4()
    with django_capture_on_commit_callbacks(execute=True):
        people.dismiss(user, actor=admin)
    assert Message.objects.filter(text__contains="Уволенный Сотрудник", is_system=True).exists()
    assert not Post.objects.filter(service=True, text__contains="Уволенный Сотрудник").exists()


def test_disabled_settings_and_chat(django_capture_on_commit_callbacks):
    from apps.messenger.models import Message

    _general_chat()
    AnnouncementSettings.objects.filter(pk=1).update(chat_on_hire=False, feed_on_hire=False, chat_on_dismiss=False)
    user = support.make_employee(full_name="Тихий Сотрудник")
    transition = uuid.uuid4()
    with django_capture_on_commit_callbacks(execute=True):
        _publish("core.user_activated", user, transition=transition)
    assert not Message.objects.filter(text__contains="Тихий Сотрудник").exists()
    assert AnnouncementLog.objects.filter(transition_id=transition, status="skipped").count() == 2


def test_same_transition_after_message_removal_no_duplicate(django_capture_on_commit_callbacks):
    from apps.feed.models import Post
    from apps.messenger.models import Message

    _general_chat()
    user = support.make_employee(full_name="Повторный Сотрудник")
    transition = uuid.uuid4()
    with django_capture_on_commit_callbacks(execute=True):
        _publish("core.user_activated", user, transition=transition)
    Message.objects.filter(text__contains="Повторный Сотрудник").delete()
    Post.objects.filter(service=True).delete()
    with django_capture_on_commit_callbacks(execute=True):
        _publish("core.user_activated", user, transition=transition)
    assert not Message.objects.filter(text__contains="Повторный Сотрудник").exists()
    assert not Post.objects.filter(service=True, text__contains="Повторный Сотрудник").exists()


def test_partial_failure_chat_survives_feed_failed(monkeypatch, django_capture_on_commit_callbacks):
    from apps.messenger.models import Message

    _general_chat()
    user = support.make_employee(full_name="Частичный Сбой")
    transition = uuid.uuid4()
    original = announcements._send

    def flaky(channel, *args, **kwargs):
        if channel == "feed":
            raise RuntimeError("feed down")
        return original(channel, *args, **kwargs)

    monkeypatch.setattr(announcements, "_send", flaky)
    with django_capture_on_commit_callbacks(execute=True):
        _publish("core.user_activated", user, transition=transition)
    assert Message.objects.filter(text__contains="Частичный Сбой").exists()
    assert AnnouncementLog.objects.get(transition_id=transition, channel="chat").status == "posted"
    assert AnnouncementLog.objects.get(transition_id=transition, channel="feed").status == "failed"


def test_settings_service_and_page():
    from apps.core.models import AuditEvent

    admin = support.make_admin()
    announcements.save_settings(admin, chat_on_hire=False, feed_on_hire=True, chat_on_dismiss=False)
    row = AnnouncementSettings.objects.get(pk=1)
    assert (row.chat_on_hire, row.feed_on_hire, row.chat_on_dismiss) == (False, True, False)
    assert AuditEvent.objects.filter(action="announcements.settings_changed").exists()
    client = support.make_client()
    support.login(client, admin)
    assert client.get("/settings/announcements/").status_code == 200
    response = client.post("/settings/announcements/", {"feed_on_hire": "on"})
    assert response.status_code == 200
    row.refresh_from_db()
    assert row.chat_on_hire is False and row.feed_on_hire is True and row.chat_on_dismiss is False

def test_activation_publishes_transition_id_once(monkeypatch, django_capture_on_commit_callbacks):
    from apps.core.services import accounts
    from apps.org.services.errors import OrgError

    _general_chat()
    user = support.make_employee(state="invited", full_name="Активируемый")
    monkeypatch.setattr(accounts.second_factor, "has_second_factor", lambda _user: True)
    monkeypatch.setattr(accounts.backup_codes, "device_of", lambda _user: object())
    captured = []

    def handler(**data):
        captured.append(data)

    events.subscribe("core.user_activated", handler)
    try:
        with django_capture_on_commit_callbacks(execute=True):
            accounts.complete_activation(user)
    finally:
        events.unsubscribe("core.user_activated", handler)
    assert len(captured) == 1 and captured[0]["transition_id"]
    with pytest.raises(accounts.AccountError):
        accounts.complete_activation(user)


def test_missing_apps_skip_channels(monkeypatch):
    from django.apps import apps as django_apps

    AnnouncementSettings.objects.filter(pk=1).update(chat_on_hire=True, feed_on_hire=True)
    monkeypatch.setattr(django_apps, "is_installed", lambda name: False)
    assert announcements._skip_reason("chat", "hire") == "messenger_missing"
    assert announcements._skip_reason("feed", "hire") == "feed_missing"

