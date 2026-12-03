"""T-24010/T-24011: провайдеры ленты и чата, отметки о задаче (SPEC-024, FR-1034/FR-1035, NFR-787)."""
import logging
from unittest import mock

import pytest

from tests import support
from tests import support_feed as fd
from tests import support_messenger as ms

pytestmark = pytest.mark.django_db


def _author(name="Автор Ленты"):
    return support.make_employee(full_name=name)


def _create_from(actor, source_type: str, source_id: int, **fields):
    from apps.tasks.services import sources

    fields.setdefault("assignee", actor)
    return sources.create(actor, source_type, source_id, **fields)


def _marks(post):
    from apps.feed.services import comments

    return [c for c in comments.list_for(post) if getattr(c, "service", False)]


def test_feed_comment_marked_once_per_task(django_capture_on_commit_callbacks):
    author = _author()
    post = fd.make_post(author)
    with django_capture_on_commit_callbacks(execute=True):
        task = _create_from(author, "feed.post", post.pk)
    marks = _marks(post)
    assert len(marks) == 1
    assert f"№{task.pk}" in marks[0].text
    assert "Слово коллеги" not in marks[0].text


def test_feed_mark_skips_deleted_post(monkeypatch):
    from apps.feed.services import task_source

    author = _author()
    post = fd.make_post(author)
    post_id = post.pk
    before = support.model("feed.FeedComment").objects.count()
    add_service = mock.Mock()
    monkeypatch.setattr(task_source.comments, "add_service", add_service)
    post.delete()
    task_source.mark(source_type="feed.post", source_id=post_id, task_id=1, author_id=author.pk)
    add_service.assert_not_called()
    assert support.model("feed.FeedComment").objects.count() == before


def test_feed_mark_skips_deleted_comment(monkeypatch):
    from apps.feed.services import comments, task_source

    author = _author()
    post = fd.make_post(author)
    comment = fd.comment(post, author)
    add_service = mock.Mock()
    monkeypatch.setattr(task_source.comments, "add_service", add_service)
    comments.delete(author, comment.pk)
    before = support.model("feed.FeedComment").objects.count()
    task_source.mark(source_type="feed.comment", source_id=comment.pk, task_id=1, author_id=author.pk)
    add_service.assert_not_called()
    assert support.model("feed.FeedComment").objects.count() == before


def test_chat_system_message_created(django_capture_on_commit_callbacks):
    first = ms.make_user(full_name="Первый Читатель")
    second = ms.make_user(full_name="Второй Читатель")
    chat = ms.personal(first, second)
    message = ms.post(chat, first)
    with django_capture_on_commit_callbacks(execute=True):
        task = _create_from(first.user, "im.message", message.pk)
    Message = support.model("messenger.Message")
    system = Message.objects.filter(chat=chat, is_system=True).get()
    assert system.author_id is None
    assert f"№{task.pk}" in system.text and "/tasks/" in system.text


def test_chat_mark_skips_deleted_chat(monkeypatch):
    from apps.messenger.services import chats, task_source

    first = ms.make_user(full_name="Первый Читатель")
    second = ms.make_user(full_name="Второй Читатель")
    chat = ms.personal(first, second)
    message = ms.post(chat, first)
    send_system = mock.Mock()
    monkeypatch.setattr(task_source.messages, "send_system", send_system)
    chats.delete(chat, first.user)
    before = support.model("messenger.Message").objects.count()
    task_source.mark(source_type="im.message", source_id=message.pk, task_id=1, author_id=first.user.pk)
    send_system.assert_not_called()
    assert support.model("messenger.Message").objects.count() == before
    assert not support.model("messenger.Chat").objects.filter(pk=chat.pk).exists()


def test_chat_mark_skips_deleted_message(monkeypatch):
    from apps.messenger.services import messages, task_source

    first = ms.make_user(full_name="Первый Читатель")
    second = ms.make_user(full_name="Второй Читатель")
    chat = ms.personal(first, second)
    message = ms.post(chat, first)
    before = support.model("messenger.Message").objects.count()
    send_system = mock.Mock()
    monkeypatch.setattr(task_source.messages, "send_system", send_system)
    messages.delete(message, first.user)
    task_source.mark(source_type="im.message", source_id=message.pk, task_id=1, author_id=first.user.pk)
    send_system.assert_not_called()
    assert support.model("messenger.Message").objects.count() == before
    assert not support.model("messenger.Message").objects.filter(chat=chat, is_system=True).exists()


def test_chat_mark_skips_author_without_access():
    from apps.messenger.services import task_source

    first = ms.make_user(full_name="Первый Читатель")
    second = ms.make_user(full_name="Второй Читатель")
    chat = ms.personal(first, second)
    message = ms.post(chat, first)
    support.model("messenger.ChatMember").objects.filter(chat=chat, user=first.user).delete()
    before = support.model("messenger.Message").objects.count()
    task_source.mark(source_type="im.message", source_id=message.pk, task_id=1, author_id=first.user.pk)
    assert support.model("messenger.Message").objects.count() == before
    assert not support.model("messenger.Message").objects.filter(chat=chat, is_system=True).exists()


def test_mark_failure_keeps_task_and_logs_task_id(django_capture_on_commit_callbacks, monkeypatch, caplog):
    from apps.messenger.services import messages

    first = ms.make_user(full_name="Первый Читатель")
    second = ms.make_user(full_name="Второй Читатель")
    chat = ms.personal(first, second)
    message = ms.post(chat, first)

    def _boom(*args, **kwargs):
        raise RuntimeError("сбой отметки")

    monkeypatch.setattr(messages, "send_system", _boom)
    caplog.set_level(logging.ERROR)
    with django_capture_on_commit_callbacks(execute=True):
        task = _create_from(first.user, "im.message", message.pk)
    assert support.model("tasks.Task").objects.filter(pk=task.pk).exists()
    assert str(task.pk) in caplog.text
    assert "Отметка о задаче из чата не создана" in caplog.text
    assert not support.model("messenger.Message").objects.filter(chat=chat, is_system=True).exists()


def test_mark_text_has_link_not_title(django_capture_on_commit_callbacks):
    author = _author()
    post = fd.make_post(author, text="Секретный текст записи")
    with django_capture_on_commit_callbacks(execute=True):
        _create_from(author, "feed.post", post.pk, title="Секретное название")
    mark = _marks(post)[0]
    assert "/tasks/" in mark.text
    assert "Секретн" not in mark.text


def test_assigned_notification_has_one_link(django_capture_on_commit_callbacks):
    from tests import support_org

    unit = support_org.make_unit("Отдел уведомлений")
    author = support.make_with_permissions("tasks.use", "tasks.assign", full_name="Руководитель")
    support_org.make_member(author, unit, mark="head")
    assignee = support.make_employee(full_name="Исполнитель")
    support_org.make_member(assignee, unit)
    post = fd.make_post(author, to=[author, assignee])
    with django_capture_on_commit_callbacks(execute=True):
        task = _create_from(author, "feed.post", post.pk, assignee=assignee)
    Notification = support.model("notify.Notification")
    rows = list(Notification.objects.filter(user=assignee).values_list("url", flat=True))
    assert rows and all(url == f"/tasks/{task.pk}/" for url in rows)


def test_task_delete_keeps_mark(django_capture_on_commit_callbacks):
    from apps.tasks.services import tasks as task_service

    author = _author()
    post = fd.make_post(author)
    with django_capture_on_commit_callbacks(execute=True):
        task = _create_from(author, "feed.post", post.pk)
    task_service.soft_delete(author, task)
    assert len(_marks(post)) == 1


def test_source_edit_does_not_change_copy(django_capture_on_commit_callbacks):
    from apps.feed.services import posts

    author = _author()
    post = fd.make_post(author, text="Первый текст")
    with django_capture_on_commit_callbacks(execute=True):
        task = _create_from(author, "feed.post", post.pk)
    posts.edit(author, post.pk, {"text": "Второй текст", "to": [f"p{author.pk}"]})
    task.refresh_from_db()
    assert "Первый текст" in task.description and "Второй текст" not in task.description
