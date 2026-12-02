"""T-24001…T-24003: поля источника и служебные записи (SPEC-024, FR-1027/1034/1035).

Проверяется модель задачи, признак служебного комментария ленты и системная запись чата.
Службы и рендеры среза проверяются в test_task_source_service/views.
"""
from unittest import mock

import pytest
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.utils import timezone

from tests import support
from tests import support_feed as fd
from tests import support_messenger as ms

pytestmark = pytest.mark.django_db


def _people():
    actor = support.make_employee(full_name="Автор Задачи")
    assignee = support.make_employee(full_name="Исполнитель Задачи")
    return actor, assignee


def _task(*, source_type: str = "", source_id=None):
    Task = support.model("tasks.Task")
    actor, assignee = _people()
    return Task.objects.create(title="Задача", author=actor, assignee=assignee,
                               source_type=source_type, source_id=source_id)


def test_pair_both_or_none():
    """Пара источника заполняется вместе или оба поля пусты; NULL не проходит через CHECK."""
    task = _task()
    assert task.source_type == "" and task.source_id is None

    with pytest.raises(IntegrityError), transaction.atomic():
        _task(source_type="feed.post")
    with pytest.raises(IntegrityError), transaction.atomic():
        _task(source_id=5)
    with pytest.raises(IntegrityError), transaction.atomic():
        _task(source_type="feed.post", source_id=0)

    valid = _task(source_type="feed.post", source_id=12)
    assert valid.source_type == "feed.post" and valid.source_id == 12


def test_type_whitelist():
    for source_type in ("feed.post", "feed.comment", "im.message"):
        assert _task(source_type=source_type, source_id=1).source_type == source_type
    with pytest.raises(IntegrityError), transaction.atomic():
        _task(source_type="feed.unknown", source_id=1)


def test_default_empty_source():
    Task = support.model("tasks.Task")
    field = Task._meta.get_field("source_type")
    assert field.default == "" and field.blank
    assert Task._meta.get_field("source_id").null


def test_no_default_permissions():
    for label in ("tasks.Task", "feed.FeedComment"):
        assert support.model(label)._meta.default_permissions == ()


def test_service_comment_not_editable():
    from apps.feed.services import comments, visibility

    author = support.make_employee(full_name="Автор Ленты")
    post = fd.make_post(author)
    comment = comments.add_service(post, author, "Создана задача №1 — /tasks/1/")
    assert comments.list_for(post)[0].service is True
    assert visibility.can_edit_comment(author, comments.enrich(comment)) is False
    assert visibility.can_delete_comment(author, post, comments.enrich(comment)) is False
    with pytest.raises(PermissionDenied):
        comments.edit(author, comment.pk, "Новый текст")
    with pytest.raises(PermissionDenied):
        comments.delete(author, comment.pk)


def test_service_comment_not_counted_in_mentions(monkeypatch):
    from apps.feed.services import comments, mentions

    author = support.make_employee(full_name="Автор Ленты")
    post = fd.make_post(author)
    sync = mock.Mock()
    monkeypatch.setattr(mentions, "sync", sync)
    dispatch = mock.Mock()
    monkeypatch.setattr("apps.notify.services.dispatch.create", dispatch)
    comments.add_service(post, author, "Создана задача №2 — /tasks/2/")
    sync.assert_not_called()
    dispatch.assert_not_called()


def test_service_flag_in_feed_page_and_live_context():
    from apps.feed.services import comments, live, page

    author = support.make_employee(full_name="Автор Ленты")
    post = fd.make_post(author)
    comment = comments.add_service(post, author, "Создана задача №3 — /tasks/3/")
    card = page._card_data([post], author)[post.pk]
    assert [item.service for item in card.comments] == [True]
    data = live._comment_render_data(comment.pk)
    assert data["comment"].service is True


def test_system_message_without_author():
    from apps.messenger.services import messages

    first = ms.make_user(full_name="Первый Читатель")
    second = ms.make_user(full_name="Второй Читатель")
    chat = ms.personal(first, second)
    message = messages.send_system(chat, "Создана задача №4 — /tasks/4/")
    assert message.is_system is True
    assert message.author_id is None
    assert message.text.startswith("Создана задача №4")
    chat.refresh_from_db()
    assert chat.last_message_at is not None


def test_messenger_system_message_not_in_unread():
    from apps.messenger.services import messages, unread

    first = ms.make_user(full_name="Первый Читатель")
    second = ms.make_user(full_name="Второй Читатель")
    chat = ms.personal(first, second)
    unread.invalidate(None)
    messages.send_system(chat, "Создана задача №5 — /tasks/5/")
    unread.invalidate(None)
    assert unread.counts(second.user) == {}
    assert unread.total(second.user) == 0
