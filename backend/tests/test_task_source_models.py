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


def test_add_service_atomic_on_vector_failure(monkeypatch):
    from apps.feed.services import comments, search

    author = support.make_employee(full_name="Автор Ленты")
    post = fd.make_post(author)
    monkeypatch.setattr(search, "vectors", mock.Mock(side_effect=RuntimeError("сбой")))
    with pytest.raises(RuntimeError):
        comments.add_service(post, author, "Создана задача №6 — /tasks/6/")
    assert comments.list_for(post) == []


def test_add_service_publishes_live_after_commit(django_capture_on_commit_callbacks, monkeypatch):
    from apps.feed.services import comments, live

    author = support.make_employee(full_name="Автор Ленты")
    post = fd.make_post(author)
    published = []
    monkeypatch.setattr(live, "enqueue_publish", lambda *a, **k: published.append((a, k)))
    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        comments.add_service(post, author, "Создана задача №7 — /tasks/7/")
    assert published == [], "live-публикация не должна идти до фиксации транзакции"
    assert callbacks, "после записи должен быть отложенный callback"
    for callback in callbacks:
        callback()
    assert published and published[0][0][0] == post.pk


def test_send_system_invalidates_unread_cache(django_capture_on_commit_callbacks, monkeypatch):
    from apps.messenger.services import messages, unread

    first = ms.make_user(full_name="Первый Читатель")
    second = ms.make_user(full_name="Второй Читатель")
    chat = ms.personal(first, second)
    unread.invalidate(None)
    assert unread.counts(second.user) == {}
    calls = []
    real_invalidate = unread.invalidate
    monkeypatch.setattr(unread, "invalidate", lambda *a, **k: (calls.append((a, k)), real_invalidate(*a, **k))[1])
    with django_capture_on_commit_callbacks(execute=True):
        messages.send_system(chat, "Создана задача №8 — /tasks/8/")
    assert calls, "сброс кэша непрочитанного не вызван"
    assert unread.counts(second.user) == {}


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


def test_hidden_service_comment_delete_returns_404():
    from apps.feed.services import comments

    author = support.make_employee(full_name="Автор Ленты")
    stranger = support.make_employee(full_name="Посторонний")
    post = fd.make_post(author, to=[author])
    comment = comments.add_service(post, author, "Создана задача №9 — /tasks/9/")
    client = support.logged_in(stranger)
    response = client.post(f"/feed/comments/{comment.pk}/delete/")
    assert response.status_code == 404


def test_author_cannot_delete_service_comment_by_url():
    from apps.feed.services import comments

    author = support.make_employee(full_name="Автор Ленты")
    post = fd.make_post(author)
    comment = comments.add_service(post, author, "Создана задача №10 — /tasks/10/")
    client = support.logged_in(author)
    assert client.post(f"/feed/comments/{comment.pk}/delete/").status_code == 403


def test_direct_get_edit_service_comment_forbidden():
    from apps.feed.services import comments

    author = support.make_employee(full_name="Автор Ленты")
    post = fd.make_post(author)
    comment = comments.add_service(post, author, "Создана задача №11 — /tasks/11/")
    client = support.logged_in(author)
    assert client.get(f"/feed/comments/{comment.pk}/edit/").status_code == 403
